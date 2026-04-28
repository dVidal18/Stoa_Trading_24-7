"""Market regime detection and scoring."""
from __future__ import annotations

import math
from config import SIGNAL_SCORE_LONG_THRESHOLD
from performance_tracker import performance_tracker


def _get_fundamental_inputs(symbol: str):
    """
    Extrae insider + earnings en una sola llamada a get_signal_dict().
    Retorna (insider_buys, insider_sells, actual_eps, expected_eps).
    """
    try:
        from data_enrichment import get_enricher as _get_enricher_fn
        _enricher = _get_enricher_fn()
    except Exception:
        _enricher = None

    if _enricher is None:
        return 0, 0, 1.0, 1.0
    try:
        signals  = _enricher.get_signal_dict(symbol)
        insider  = signals.get("insider_signal") or {}
        earnings = signals.get("earnings_signal") or {}
        insider_buys  = int(insider.get("buy_count",  0))
        insider_sells = int(insider.get("sell_count", 0))
        beat_pct      = float(earnings.get("beat_pct", 0))
        actual_eps    = 1.0 + beat_pct / 100.0
        return insider_buys, insider_sells, actual_eps, 1.0
    except Exception:
        return 0, 0, 1.0, 1.0


def _select_strategy_mode(
    market: str,
    symbol: str,
    data: dict,
    regime: str,
) -> str:
    """
    Elige SWING o QUICK para cada trade individual según régimen y mercado.

    QUICK — salidas rápidas:
      - Crypto / símbolos -USD: alta volatilidad 24/7
      - BEAR / STRONG_BEAR: entorno adverso, targets ajustados
      - NEUTRAL con vol alta y RSI bajista, o BB comprimido

    SWING — tendencia con paciencia:
      - STRONG_BULL / BULL en equities: capturar movimiento completo
      - NEUTRAL con vol alta y RSI alcista
    """
    # 1. Crypto siempre QUICK
    if market == "crypto" or symbol.endswith("-USD"):
        return "QUICK"

    # 2. STRONG_BULL/BULL en equities → SWING
    if regime in ("STRONG_BULL", "BULL"):
        return "SWING"

    # 3. BEAR/STRONG_BEAR → QUICK
    if regime in ("BEAR", "STRONG_BEAR"):
        return "QUICK"

    # 4. NEUTRAL → decidir por vol y BB
    vol_ratio = data.get("vol_ratio", 1.0)
    bb_width  = data.get("bb_width",  0.03)
    rsi       = data.get("rsi", 50)
    if vol_ratio >= 2.5 and rsi > 60:
        return "SWING"
    if vol_ratio >= 2.5 and rsi < 50:
        return "QUICK"
    if bb_width < 0.02:
        return "QUICK"
    return "SWING"


def _get_adaptive_score_threshold(market, base=None):
    """
    Feedback loop: si el rendimiento reciente se deteriora, eleva el threshold.

      Win rate < 40%  O  P&L promedio < -2%  →  threshold sube a 110
      Rendimiento saludable                  →  threshold base (por régimen)
    """
    if base is None:
        base = SIGNAL_SCORE_LONG_THRESHOLD
    history = performance_tracker._data.get(market, {}).get("history", [])[-10:]
    if len(history) < 5:
        return base   # datos insuficientes — umbral base

    wins     = sum(1 for t in history if t["pnl_pct"] > 0)
    win_rate = wins / len(history)
    avg_pnl  = sum(t["pnl_pct"] for t in history) / len(history)

    if win_rate < 0.40 or avg_pnl < -2.0:
        elevated = 110
        print(
            f"  ⚠️  [{market.upper()}] Rendimiento deteriorado "
            f"(WR {win_rate:.0%} | avg {avg_pnl:+.1f}%) "
            f"→ threshold elevado a {elevated}"
        )
        return elevated
    return base


def detect_symbol_regime(data: dict) -> str:
    """
    Detecta régimen de mercado para un símbolo específico.
    Usa EMA50 vs EMA200 + MACD histogram como proxy de slope.

    Retorna: STRONG_BULL / BULL / NEUTRAL / BEAR / STRONG_BEAR
    """
    ema50     = data.get("ema50",     0)
    ema200    = data.get("ema200",    0)
    macd_hist = data.get("macd_hist", 0)

    if not ema50 or not ema200:
        return "NEUTRAL"

    ema_ratio = (ema50 - ema200) / ema200

    if ema_ratio > 0.002 and macd_hist > 0:
        return "STRONG_BULL"
    elif ema_ratio > 0:
        return "BULL"
    elif ema_ratio < -0.002 and macd_hist < 0:
        return "STRONG_BEAR"
    elif ema_ratio < 0:
        return "BEAR"
    else:
        return "NEUTRAL"


def _get_available_qty(symbol: str, fallback_qty: float, market: str = "") -> float:
    """
    Consulta qty real disponible en el broker antes de ejecutar un SELL.
    Trunca (floor) a 4 decimales para evitar rechazos por dust/redondeo de fees.
    Retorna fallback_qty si el broker no está disponible o la consulta falla.
    """
    def _floor4(v: float) -> float:
        """Trunca hacia abajo a 4 decimales — nunca redondea hacia arriba."""
        return math.floor(v * 10_000) / 10_000

    if market in ("usa", "crypto"):
        from broker.alpaca_client import _get_alpaca
        alpaca, alpaca_ok, _, _ = _get_alpaca()
        if not alpaca_ok or alpaca is None:
            return fallback_qty
        candidates = [symbol.replace("-", ""), symbol.replace("-", "/")]
        for alpaca_sym in candidates:
            try:
                pos       = alpaca.get_open_position(alpaca_sym)
                available = float(pos.qty_available)
                return _floor4(available)
            except Exception:
                continue
        return _floor4(fallback_qty)

    elif market in ("asia", "europe"):
        from broker.ibkr_client import _get_ibkr
        ibkr, ibkr_available = _get_ibkr()
        if not ibkr_available or ibkr is None:
            return fallback_qty
        try:
            positions = ibkr.get_positions()
            clean_sym = symbol.split(".")[0] if "." in symbol else symbol
            for p in positions:
                sym = p.get("symbol", "")
                if sym == clean_sym or sym == symbol:
                    return _floor4(float(p.get("qty", fallback_qty)))
        except Exception:
            pass
        return fallback_qty

    return fallback_qty


__all__ = [
    "_get_fundamental_inputs",
    "_select_strategy_mode",
    "_get_adaptive_score_threshold",
    "detect_symbol_regime",
    "_get_available_qty",
]
