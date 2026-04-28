"""
crypto_regime.py — Detección de régimen de mercado EXCLUSIVA para crypto.

Reemplaza y desacopla la crypto_regime.py existente.
Esta versión no comparte lógica con equities.

Regímenes:
  BULLISH     — EMA50 > EMA200, close > EMA50, ADX >= 20 → operar LONG
  BEARISH     — EMA50 < EMA200, close < EMA50, ADX >= 20 → no operar
  NEUTRAL     — cualquier otro caso (chop/lateral)       → no operar

REGLA: Solo llamar desde crypto_strategy.py.
"""

from __future__ import annotations

import logging

from crypto_config import REGIME_ADX_MIN

logger = logging.getLogger("crypto.regime")

# Constantes de régimen — usar estas cadenas en todo el código
REGIME_BULLISH = "BULLISH"
REGIME_BEARISH = "BEARISH"
REGIME_NEUTRAL = "NEUTRAL"


def detect_regime(data: dict) -> str:
    """
    Detecta el régimen de mercado para un símbolo crypto en 1H.

    Reglas explícitas:
      BULLISH: EMA50 > EMA200  AND  close > EMA50  AND  ADX >= REGIME_ADX_MIN
      BEARISH: EMA50 < EMA200  AND  close < EMA50  AND  ADX >= REGIME_ADX_MIN
      NEUTRAL: todo lo demás

    Args:
        data: dict con claves price, ema50, ema200, adx (de crypto_data.py)

    Returns:
        "BULLISH" | "BEARISH" | "NEUTRAL"
    """
    price  = data.get("price",  0.0)
    ema50  = data.get("ema50",  0.0)
    ema200 = data.get("ema200", 0.0)
    adx    = data.get("adx",    0.0)

    if ema50 <= 0 or ema200 <= 0 or price <= 0:
        logger.debug(f"[{data.get('symbol', '?')}] regime=NEUTRAL (datos insuficientes)")
        return REGIME_NEUTRAL

    trend_up   = ema50 > ema200
    trend_down = ema50 < ema200
    above_ema50 = price >= ema50
    below_ema50 = price < ema50
    trending    = adx >= REGIME_ADX_MIN

    if trend_up and above_ema50 and trending:
        regime = REGIME_BULLISH
    elif trend_down and below_ema50 and trending:
        regime = REGIME_BEARISH
    else:
        regime = REGIME_NEUTRAL

    logger.debug(
        f"[{data.get('symbol', '?')}] regime={regime} "
        f"ema50={ema50:.4f} ema200={ema200:.4f} price={price:.4f} adx={adx:.1f}"
    )
    return regime


def is_eligible_for_long(regime: str) -> bool:
    """
    Retorna True solo si el régimen permite buscar LONG.
    Solo BULLISH es elegible.
    """
    return regime == REGIME_BULLISH
