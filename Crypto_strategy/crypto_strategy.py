"""
crypto_strategy.py — Orquestador EXCLUSIVO de la estrategia Crypto Trend Pullback v1.

Este módulo es el punto de entrada de todo el ciclo crypto.
NO depende de run_cycle() ni de ninguna lógica de equities.

Flujo por ciclo:
  1. Verificar que market == "crypto" (guard explícito)
  2. Fetch de datos para todos los símbolos (BTC primero)
  3. Log de contexto BTC
  4. Para cada símbolo:
     a. Detectar régimen → si no BULLISH, rechazar
     b. Filtro BTC (altcoins) → si falla, rechazar
     c. Evaluar señal de entrada → si falla, rechazar
     d. Validar riesgo de portafolio → si supera límites, rechazar
     e. Calcular sizing, SL, TP
     f. Ejecutar orden
  5. Evaluar exits de posiciones abiertas

Entry point para el scheduler:
  from crypto_strategy import run_crypto_cycle
  scheduler.add_job(run_crypto_cycle, "interval", minutes=CRYPTO_CYCLE_INTERVAL_MIN)
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Optional

from btc_context_filter import check_btc_context, get_btc_strength_summary
from crypto_config import (
    BTC_SYMBOL,
    CRYPTO_COOLDOWN_HOURS,
    CRYPTO_RISK_PER_TRADE,
    CRYPTO_UNIVERSE,
)

# Importado de forma lazy — requiere yfinance solo en producción, no en tests de guards
def _get_fetch_fn():
    from crypto_data import fetch_all_crypto_data  # noqa
    return fetch_all_crypto_data
from crypto_logger import (
    log_btc_context,
    log_cooldown,
    log_cycle_end,
    log_cycle_start,
    log_entry_confirmed,
    log_error,
    log_exit,
    log_exit_check,
    log_order_placed,
    log_rejected,
    log_regime,
)
from crypto_regime import detect_regime, is_eligible_for_long
from crypto_risk_manager import (
    calculate_position_size,
    calculate_stop_loss,
    calculate_take_profits,
    evaluate_exit,
    validate_portfolio_risk,
)
from crypto_signals import evaluate_entry_signal

logger = logging.getLogger("crypto.strategy")

# ── Lock para evitar ejecución concurrente ────────────────────────────────────
_cycle_lock = threading.Lock()

# ── Estado de portafolio crypto (en memoria, persistido externamente) ─────────
# Estructura:
# {
#   "open_symbols":   list[str],
#   "open_positions": int,
#   "cash":           float,
#   "positions_meta": {symbol: {entry, qty, stop, tp_levels, scale_out}},
#   "cooldowns":      {symbol: iso_timestamp_str},
# }
_portfolio: dict = {
    "open_symbols":   [],
    "open_positions": 0,
    "cash":           50_000.0,   # capital inicial paper — se sincroniza con Alpaca
    "positions_meta": {},
    "cooldowns":      {},
}


# ── Guard de mercado ──────────────────────────────────────────────────────────

def _assert_crypto_market(market: str):
    """
    Guard explícito: esta estrategia SOLO corre en market == "crypto".
    Lanza ValueError si se llama con otro mercado.
    """
    if market != "crypto":
        raise ValueError(
            f"[CRYPTO STRATEGY] Guard violado: market='{market}' — "
            f"esta estrategia es EXCLUSIVA para market='crypto'. "
            f"Nunca llamar desde equities, forex, asia, europe."
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _is_in_cooldown(symbol: str) -> tuple[bool, float]:
    """Retorna (en_cooldown, horas_transcurridas)."""
    last_str = _portfolio["cooldowns"].get(symbol)
    if not last_str:
        return False, 0.0
    try:
        last = datetime.fromisoformat(last_str.replace("Z", "+00:00"))
        elapsed_h = (datetime.now(timezone.utc) - last).total_seconds() / 3600
        return elapsed_h < CRYPTO_COOLDOWN_HOURS, elapsed_h
    except Exception:
        return False, 0.0


def _register_cooldown(symbol: str):
    _portfolio["cooldowns"][symbol] = datetime.now(timezone.utc).isoformat()


def _estimate_total_risk() -> float:
    """Estima el riesgo total actual de posiciones abiertas."""
    # En paper trading usamos riesgo fijo por posición como aproximación
    return _portfolio["open_positions"] * CRYPTO_RISK_PER_TRADE


def _sync_portfolio_from_broker():
    """
    Sincroniza el estado del portafolio desde Alpaca.
    Solo actualiza cash y posiciones conocidas.
    En caso de error, continúa con estado en memoria.
    """
    try:
        from main_scheduler import _get_alpaca  # type: ignore
        alpaca, alpaca_ok, _, _ = _get_alpaca()
        if not alpaca_ok or alpaca is None:
            return
        account = alpaca.get_account()
        _portfolio["cash"] = float(account.cash)
    except Exception as e:
        logger.warning(f"No se pudo sincronizar portfolio desde broker: {e}")


# ── Ejecución de órdenes ──────────────────────────────────────────────────────

def _execute_buy(symbol: str, qty: float, price: float, stop: float, tp_levels: dict):
    """
    Ejecuta BUY usando el sistema de órdenes de main_scheduler.
    Registra en portafolio y performance tracker.
    """
    try:
        from main_scheduler import execute_order, performance_tracker  # type: ignore
        execute_order("crypto", symbol, "BUY", qty, price)
        performance_tracker.record_buy(
            "crypto", symbol, price, qty,
            strategy_mode="CRYPTO_PULLBACK_V1",
            sl_price=stop,
            tp_price=tp_levels.get("tp1_price"),
        )
    except Exception as e:
        log_error(symbol, f"execute_buy falló: {e}")
        raise

    # Actualizar estado local
    _portfolio["open_symbols"].append(symbol)
    _portfolio["open_positions"] += 1
    _portfolio["positions_meta"][symbol] = {
        "entry":       price,
        "qty":         qty,
        "stop":        stop,
        "tp_levels":   tp_levels,
        "scale_out":   {"done": [], "qty_remaining": qty},
        "entry_time":  datetime.now(timezone.utc).isoformat(),
    }
    _register_cooldown(symbol)

    log_order_placed(symbol, "BUY", qty, price)
    log_entry_confirmed(
        symbol, price, stop,
        tp_levels["tp1_price"], tp_levels["tp2_price"], qty,
    )


def _execute_sell(symbol: str, qty: float, price: float, reason: str):
    """Ejecuta SELL y actualiza estado local."""
    try:
        from main_scheduler import execute_order, performance_tracker  # type: ignore
        execute_order("crypto", symbol, "SELL", qty, price)
        # Si cierre total, registrar sell
        meta = _portfolio["positions_meta"].get(symbol, {})
        remaining = meta.get("scale_out", {}).get("qty_remaining", qty)
        if abs(qty - remaining) < 0.001:   # cierre total
            performance_tracker.record_sell("crypto", symbol, price)
    except Exception as e:
        log_error(symbol, f"execute_sell falló: {e}")
        raise

    log_exit(symbol, reason, qty / _portfolio["positions_meta"].get(symbol, {}).get("qty", qty), price)

    # Actualizar estado local
    meta = _portfolio["positions_meta"].get(symbol)
    if meta:
        meta["scale_out"]["qty_remaining"] -= qty
        if meta["scale_out"]["qty_remaining"] <= 0.0001:
            _portfolio["open_symbols"] = [s for s in _portfolio["open_symbols"] if s != symbol]
            _portfolio["open_positions"] = max(0, _portfolio["open_positions"] - 1)
            _portfolio["positions_meta"].pop(symbol, None)
    log_order_placed(symbol, "SELL", qty, price)


# ── Gestión de exits ──────────────────────────────────────────────────────────

def _check_exits(data_cache: dict[str, Optional[dict]]):
    """
    Revisa posiciones abiertas y ejecuta exits si aplica.
    Se llama al inicio del ciclo antes de buscar nuevas entradas.
    """
    symbols_to_check = list(_portfolio["positions_meta"].keys())

    for symbol in symbols_to_check:
        meta = _portfolio["positions_meta"].get(symbol)
        if not meta:
            continue

        data = data_cache.get(symbol)
        if not data:
            log_error(symbol, "sin datos para evaluar exit")
            continue

        current_price = data.get("price", 0.0)
        if current_price <= 0:
            continue

        entry_price  = meta["entry"]
        stop_loss    = meta["stop"]
        tp_levels    = meta["tp_levels"]
        scale_out    = meta["scale_out"]
        pnl_pct      = (current_price - entry_price) / entry_price

        should_exit, reason, qty_pct = evaluate_exit(
            symbol, entry_price, current_price,
            stop_loss, tp_levels, data, scale_out,
        )

        log_exit_check(symbol, pnl_pct, reason)

        if should_exit and qty_pct > 0:
            qty_to_sell = scale_out["qty_remaining"] * qty_pct
            qty_to_sell = max(qty_to_sell, 0.0001)  # mínimo Alpaca

            if reason in ("tp1_reached",):
                scale_out["done"].append("tp1")
            elif reason in ("tp2_reached",):
                scale_out["done"].append("tp2")

            try:
                _execute_sell(symbol, qty_to_sell, current_price, reason)
            except Exception as e:
                log_error(symbol, f"exit falló: {e}")


# ── Ciclo principal ───────────────────────────────────────────────────────────

def run_crypto_cycle(market: str = "crypto"):
    """
    Ciclo completo de la estrategia Crypto Trend Pullback v1.

    Este es el único entry point. Se registra en APScheduler desde main_scheduler.py:

        from crypto_strategy import run_crypto_cycle
        scheduler.add_job(
            run_crypto_cycle, "interval",
            minutes=CRYPTO_CYCLE_INTERVAL_MIN,
            id="cycle_crypto_v1",
            max_instances=1, coalesce=True,
        )

    NO llamar desde run_cycle() ni desde ningún ciclo de equities.
    """
    # ── Guard: solo crypto ────────────────────────────────────────────────────
    _assert_crypto_market(market)

    # ── Lock: evitar ejecución concurrente ────────────────────────────────────
    if not _cycle_lock.acquire(blocking=False):
        logger.info("[CRYPTO] Ciclo ya en ejecución — omitido")
        return

    try:
        _run_cycle_inner()
    finally:
        _cycle_lock.release()


def _run_cycle_inner():
    """Lógica interna del ciclo — separada para poder testear sin lock."""

    # ── Paso 0: Circuit breaker ───────────────────────────────────────────────
    try:
        from safety import circuit_breakers  # type: ignore
        cb = circuit_breakers.get("crypto")
        if cb:
            total_value = _portfolio["cash"]
            ok, msg = cb.check(total_value)
            if not ok:
                logger.warning(f"[CRYPTO] Circuit breaker activo: {msg}")
                return
    except Exception:
        pass  # si safety no disponible, continuar

    # ── Paso 1: Fetch de datos (BTC siempre primero) ──────────────────────────
    log_cycle_start(len(CRYPTO_UNIVERSE))
    fetch_all_crypto_data = _get_fetch_fn()
    data_cache = fetch_all_crypto_data(CRYPTO_UNIVERSE)

    # ── Paso 2: Evaluar exits de posiciones abiertas ──────────────────────────
    _check_exits(data_cache)

    # ── Paso 3: Contexto BTC para altcoins ───────────────────────────────────
    btc_data    = data_cache.get(BTC_SYMBOL)
    btc_summary = get_btc_strength_summary(btc_data)
    btc_ok      = btc_data is not None and (
        btc_data.get("price", 0) >= btc_data.get("ema50", 0) and
        btc_data.get("ema50", 0) >= btc_data.get("ema200", 0)
    )
    log_btc_context(btc_ok, btc_summary)

    # ── Paso 4: Evaluar entradas ──────────────────────────────────────────────
    evaluated = 0
    entries   = 0
    skipped   = 0

    for symbol in CRYPTO_UNIVERSE:
        data = data_cache.get(symbol)

        # Sin datos → omitir
        if data is None:
            skipped += 1
            log_rejected(symbol, "no_data")
            continue

        # Posición ya abierta → gestionar con exits, no re-entrar
        if symbol in _portfolio["open_symbols"]:
            skipped += 1
            continue

        # Cooldown
        in_cool, elapsed_h = _is_in_cooldown(symbol)
        if in_cool:
            skipped += 1
            log_cooldown(symbol, elapsed_h, CRYPTO_COOLDOWN_HOURS)
            continue

        evaluated += 1

        # ── 4a. Régimen ───────────────────────────────────────────────────────
        regime = detect_regime(data)
        log_regime(symbol, regime)
        if not is_eligible_for_long(regime):
            log_rejected(symbol, f"regime={regime}")
            continue

        # ── 4b. Filtro BTC (altcoins) ─────────────────────────────────────────
        btc_passes, btc_reason = check_btc_context(symbol, btc_data)
        if not btc_passes:
            log_rejected(symbol, f"btc_filter_failed:{btc_reason}")
            continue

        # ── 4c. Señal de entrada ──────────────────────────────────────────────
        signal = evaluate_entry_signal(data)
        if not signal:
            log_rejected(symbol, signal.reason)
            continue

        # ── 4d. Validar riesgo de portafolio ──────────────────────────────────
        total_risk = _estimate_total_risk()
        risk_ok, risk_reason = validate_portfolio_risk(
            _portfolio["open_positions"],
            total_risk,
            CRYPTO_RISK_PER_TRADE,
        )
        if not risk_ok:
            log_rejected(symbol, f"portfolio_risk:{risk_reason}")
            continue

        # ── 4e. Calcular sizing y niveles ─────────────────────────────────────
        try:
            price     = data["price"]
            stop      = calculate_stop_loss(data)
            tp_levels = calculate_take_profits(price, stop)
            qty       = calculate_position_size(
                _portfolio["cash"], price, stop
            )
        except ValueError as e:
            log_rejected(symbol, f"sizing_error:{e}")
            continue

        if qty <= 0:
            log_rejected(symbol, "qty_zero")
            continue

        # ── 4f. Ejecutar orden ────────────────────────────────────────────────
        try:
            _execute_buy(symbol, qty, price, stop, tp_levels)
            entries += 1
        except Exception as e:
            log_error(symbol, f"buy_failed:{e}")

    # ── Paso 5: Fin de ciclo ──────────────────────────────────────────────────
    log_cycle_end(evaluated, entries, skipped)
