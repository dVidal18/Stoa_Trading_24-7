"""
crypto_risk_manager.py — Gestión de riesgo EXCLUSIVA para crypto.

Responsabilidades:
  - Calcular stop loss (swing_low + buffer ATR)
  - Calcular take profit parciales (TP1 en 1R, TP2 en 2R)
  - Calcular tamaño de posición basado en riesgo %
  - Validar límites de riesgo agregado
  - Evaluar condiciones de exit (trailing, defensivo)

No comparte lógica de sizing con equities.

REGLA: Solo llamar desde crypto_strategy.py.
"""

from __future__ import annotations

import logging
import math
from typing import Optional

from crypto_config import (
    CRYPTO_MAX_POSITIONS,
    CRYPTO_MAX_RISK_TRADE,
    CRYPTO_MAX_TOTAL_RISK,
    CRYPTO_RISK_PER_TRADE,
    MAX_LOSS_FROM_ENTRY_PCT,
    SL_ATR_BUFFER,
    SL_FALLBACK_ATR_MULT,
    SL_MAX_ATR_MULT,
    TP1_CLOSE_PCT,
    TP1_R,
    TP2_CLOSE_PCT,
    TP2_R,
    TRAILING_EMA20_FACTOR,
)

logger = logging.getLogger("crypto.risk")


# ── Stop Loss ──────────────────────────────────────────────────────────────────

def calculate_stop_loss(data: dict) -> float:
    """
    Calcula el stop loss para una entrada LONG.

    Lógica:
      1. Intentar usar swing_low del pullback con buffer ATR
      2. Fallback: entrada - SL_FALLBACK_ATR_MULT × ATR
      3. Nunca permitir stop > SL_MAX_ATR_MULT × ATR de distancia

    Returns:
        precio de stop loss
    """
    price     = data.get("price",     0.0)
    atr       = data.get("atr",       price * 0.02)
    swing_low = data.get("swing_low", 0.0)

    if price <= 0:
        raise ValueError(f"precio inválido: {price}")

    # Opción 1: swing_low con buffer
    if swing_low > 0 and swing_low < price:
        sl_swing = swing_low - (SL_ATR_BUFFER * atr)
        dist_atr = (price - sl_swing) / atr if atr > 0 else 999

        # Validar que no sea demasiado amplio
        if dist_atr <= SL_MAX_ATR_MULT:
            logger.debug(
                f"SL via swing_low: {sl_swing:.6f} "
                f"(dist={dist_atr:.2f} ATR)"
            )
            return sl_swing

    # Opción 2 (fallback): ATR fijo
    sl_fallback = price - (SL_FALLBACK_ATR_MULT * atr)
    logger.debug(
        f"SL via fallback ATR: {sl_fallback:.6f} "
        f"(dist={SL_FALLBACK_ATR_MULT:.1f} ATR)"
    )
    return sl_fallback


# ── Take Profit ────────────────────────────────────────────────────────────────

def calculate_take_profits(entry: float, stop_loss: float) -> dict:
    """
    Calcula los niveles de take profit basados en R múltiplo.

    R = entry - stop_loss  (riesgo por unidad)
    TP1 = entry + TP1_R × R  (parcial 1 — 40% de la posición)
    TP2 = entry + TP2_R × R  (parcial 2 — 35% de la posición)
    Resto (25%) usa trailing stop por EMA20

    Returns:
        {
          "tp1_price":   float,
          "tp2_price":   float,
          "tp1_pct":     float,  # fracción a cerrar en TP1
          "tp2_pct":     float,  # fracción a cerrar en TP2
          "r_value":     float,  # valor de 1R en precio
        }
    """
    if entry <= 0 or stop_loss <= 0 or stop_loss >= entry:
        raise ValueError(
            f"Parámetros TP inválidos: entry={entry} sl={stop_loss}"
        )

    r_value  = entry - stop_loss
    tp1      = entry + (TP1_R * r_value)
    tp2      = entry + (TP2_R * r_value)

    logger.debug(
        f"TP calculados: entry={entry:.4f} sl={stop_loss:.4f} "
        f"R={r_value:.4f} TP1={tp1:.4f} TP2={tp2:.4f}"
    )

    return {
        "tp1_price": tp1,
        "tp2_price": tp2,
        "tp1_pct":   TP1_CLOSE_PCT,
        "tp2_pct":   TP2_CLOSE_PCT,
        "r_value":   r_value,
    }


# ── Tamaño de posición ─────────────────────────────────────────────────────────

def calculate_position_size(
    capital: float,
    entry: float,
    stop_loss: float,
    risk_pct: Optional[float] = None,
) -> float:
    """
    Calcula la cantidad de unidades a comprar usando riesgo fijo %.

    Fórmula:
      riesgo_usd  = capital × risk_pct
      riesgo_unit = entry - stop_loss
      qty         = riesgo_usd / riesgo_unit

    Args:
        capital:    capital disponible en USD
        entry:      precio de entrada estimado
        stop_loss:  precio de stop loss
        risk_pct:   fracción de capital a arriesgar (default: CRYPTO_RISK_PER_TRADE)

    Returns:
        cantidad de unidades (float — crypto soporta fraccionales)
    """
    if risk_pct is None:
        risk_pct = CRYPTO_RISK_PER_TRADE

    # Clamp al máximo permitido
    risk_pct = min(risk_pct, CRYPTO_MAX_RISK_TRADE)

    if capital <= 0 or entry <= 0 or stop_loss <= 0:
        raise ValueError(f"Parámetros inválidos: capital={capital} entry={entry} sl={stop_loss}")

    if stop_loss >= entry:
        raise ValueError(f"Stop loss ({stop_loss}) debe ser < entry ({entry})")

    risk_usd  = capital * risk_pct
    risk_unit = entry - stop_loss

    if risk_unit <= 0:
        raise ValueError(f"Riesgo por unidad inválido: {risk_unit}")

    qty = risk_usd / risk_unit

    # Truncar a 6 decimales (Alpaca acepta hasta 8 para crypto)
    qty = math.floor(qty * 1_000_000) / 1_000_000

    logger.debug(
        f"Sizing: capital={capital:.2f} risk_pct={risk_pct:.3f} "
        f"risk_usd={risk_usd:.2f} risk_unit={risk_unit:.4f} qty={qty:.6f}"
    )
    return qty


# ── Validación de riesgo agregado ──────────────────────────────────────────────

def validate_portfolio_risk(
    open_positions: int,
    current_total_risk_pct: float,
    new_risk_pct: float,
) -> tuple[bool, str]:
    """
    Valida que abrir una nueva posición no supere los límites de riesgo.

    Args:
        open_positions:        número de posiciones crypto abiertas actualmente
        current_total_risk_pct: riesgo total actual (suma de posiciones abiertas)
        new_risk_pct:          riesgo de la nueva posición

    Returns:
        (puede_abrir: bool, razón: str)
    """
    if open_positions >= CRYPTO_MAX_POSITIONS:
        reason = (
            f"max_positions_reached "
            f"({open_positions}/{CRYPTO_MAX_POSITIONS})"
        )
        logger.info(f"Portfolio risk FAIL: {reason}")
        return False, reason

    projected_total = current_total_risk_pct + new_risk_pct
    if projected_total > CRYPTO_MAX_TOTAL_RISK:
        reason = (
            f"max_total_risk_exceeded "
            f"(current={current_total_risk_pct:.3f} "
            f"new={new_risk_pct:.3f} "
            f"total={projected_total:.3f} "
            f"max={CRYPTO_MAX_TOTAL_RISK:.3f})"
        )
        logger.info(f"Portfolio risk FAIL: {reason}")
        return False, reason

    return True, "risk_ok"


# ── Lógica de exit ─────────────────────────────────────────────────────────────

def evaluate_exit(
    symbol: str,
    entry_price: float,
    current_price: float,
    stop_loss: float,
    tp_levels: dict,
    data: dict,
    scale_out_state: dict,
) -> tuple[bool, str, float]:
    """
    Evalúa si una posición debe cerrarse (total o parcialmente).

    Prioridad de exits:
      1. Stop loss hit
      2. Pérdida máxima desde entrada
      3. TP1 — si no ejecutado, cerrar TP1_PCT
      4. TP2 — si no ejecutado, cerrar TP2_PCT
      5. Trailing stop por EMA20
      6. Exit defensivo BTC (se valida externamente)

    Args:
        symbol:           símbolo
        entry_price:      precio de entrada
        current_price:    precio actual
        stop_loss:        nivel de stop loss
        tp_levels:        dict de take profit (de calculate_take_profits)
        data:             datos actuales del símbolo
        scale_out_state:  dict con estado de parciales ejecutados

    Returns:
        (should_exit: bool, reason: str, qty_pct: float)
        qty_pct = 1.0 para cierre total, 0.0-1.0 para parcial
    """
    ema20 = data.get("ema20", current_price)

    pnl_pct = (current_price - entry_price) / entry_price if entry_price > 0 else 0.0

    # 1. Stop loss
    if current_price <= stop_loss:
        logger.info(
            f"[{symbol}] EXIT: stop_loss_hit "
            f"(price={current_price:.4f} sl={stop_loss:.4f})"
        )
        return True, "stop_loss_hit", 1.0

    # 2. Pérdida máxima desde entrada (circuit breaker adicional)
    if pnl_pct <= -MAX_LOSS_FROM_ENTRY_PCT:
        logger.info(
            f"[{symbol}] EXIT: max_loss_from_entry "
            f"(pnl={pnl_pct:.3f} max=-{MAX_LOSS_FROM_ENTRY_PCT})"
        )
        return True, "max_loss_from_entry", 1.0

    # 3. TP1 (40% parcial)
    tp1 = tp_levels.get("tp1_price", 0)
    if tp1 > 0 and current_price >= tp1 and "tp1" not in scale_out_state.get("done", []):
        logger.info(
            f"[{symbol}] EXIT partial TP1: "
            f"price={current_price:.4f} tp1={tp1:.4f}"
        )
        return True, "tp1_reached", TP1_CLOSE_PCT

    # 4. TP2 (35% parcial)
    tp2 = tp_levels.get("tp2_price", 0)
    tp1_done = "tp1" in scale_out_state.get("done", [])
    if tp2 > 0 and current_price >= tp2 and tp1_done and "tp2" not in scale_out_state.get("done", []):
        logger.info(
            f"[{symbol}] EXIT partial TP2: "
            f"price={current_price:.4f} tp2={tp2:.4f}"
        )
        return True, "tp2_reached", TP2_CLOSE_PCT

    # 5. Trailing stop por EMA20 (solo después de TP1 alcanzado)
    if tp1_done and ema20 > 0:
        trailing_level = ema20 * TRAILING_EMA20_FACTOR
        if current_price < trailing_level:
            logger.info(
                f"[{symbol}] EXIT: trailing_ema20 "
                f"(price={current_price:.4f} "
                f"ema20={ema20:.4f} "
                f"trailing={trailing_level:.4f})"
            )
            return True, "trailing_ema20_exit", 1.0

    return False, "hold", 0.0
