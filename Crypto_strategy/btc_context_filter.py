"""
btc_context_filter.py — Filtro de contexto BTC para altcoins.

REGLA: Si el símbolo NO es BTC, aplicar este filtro antes de evaluar el setup.
       BTC se evalúa sin este filtro — es el activo guía.

BTC se considera en contexto ACEPTABLE si:
  - close >= EMA50  (precio sobre su propia media)
  - EMA50 >= EMA200 (estructura alcista de mediano plazo)

BTC se considera DÉBIL si cualquiera de esas condiciones falla.
Cuando BTC está débil, NO abrir LONGS en altcoins.
"""

from __future__ import annotations

import logging
from typing import Optional

from crypto_config import (
    BTC_SYMBOL,
    BTC_EMA50_VS_EMA200_MIN,
    BTC_MIN_CLOSE_VS_EMA50,
)

logger = logging.getLogger("crypto.btc_filter")


def check_btc_context(
    symbol: str,
    btc_data: Optional[dict],
) -> tuple[bool, str]:
    """
    Valida el contexto de BTC para decidir si una altcoin puede operar.

    Args:
        symbol:   símbolo que se está evaluando (ej: "ETH-USD")
        btc_data: datos de BTC desde fetch_crypto_data("BTC-USD")

    Returns:
        (passes: bool, reason: str)
          passes=True  → BTC contexto OK, puede continuar
          passes=False → BTC débil, bloquear altcoin
    """
    # BTC no necesita validarse a sí mismo
    if symbol == BTC_SYMBOL:
        return True, "btc_is_guide_asset"

    # Sin datos de BTC → fallo seguro (no asumir que está bien)
    if btc_data is None:
        logger.warning(f"[{symbol}] btc_filter: sin datos BTC — bloqueando por precaución")
        return False, "btc_data_unavailable"

    btc_price  = btc_data.get("price",  0.0)
    btc_ema50  = btc_data.get("ema50",  0.0)
    btc_ema200 = btc_data.get("ema200", 0.0)

    if btc_ema50 <= 0 or btc_ema200 <= 0 or btc_price <= 0:
        logger.warning(f"[{symbol}] btc_filter: indicadores BTC inválidos — bloqueando")
        return False, "btc_indicators_invalid"

    # Condición 1: precio BTC sobre su EMA50
    price_above_ema50 = btc_price >= (btc_ema50 * BTC_MIN_CLOSE_VS_EMA50)
    if not price_above_ema50:
        reason = (
            f"btc_price_below_ema50 "
            f"(btc={btc_price:.2f} ema50={btc_ema50:.2f})"
        )
        logger.info(f"[{symbol}] btc_filter FAILED: {reason}")
        return False, reason

    # Condición 2: EMA50 de BTC sobre EMA200 (estructura alcista)
    ema50_above_ema200 = btc_ema50 >= (btc_ema200 * BTC_EMA50_VS_EMA200_MIN)
    if not ema50_above_ema200:
        reason = (
            f"btc_ema50_below_ema200 "
            f"(ema50={btc_ema50:.2f} ema200={btc_ema200:.2f})"
        )
        logger.info(f"[{symbol}] btc_filter FAILED: {reason}")
        return False, reason

    logger.debug(
        f"[{symbol}] btc_filter PASS "
        f"(btc={btc_price:.2f} ema50={btc_ema50:.2f} ema200={btc_ema200:.2f})"
    )
    return True, "btc_context_ok"


def get_btc_strength_summary(btc_data: Optional[dict]) -> str:
    """
    Retorna un resumen legible del estado de BTC para logs.
    """
    if btc_data is None:
        return "BTC: no data"

    price  = btc_data.get("price",  0.0)
    ema50  = btc_data.get("ema50",  0.0)
    ema200 = btc_data.get("ema200", 0.0)

    above_ema50  = price >= ema50
    ema50_rising = ema50 >= ema200

    status = "STRONG" if (above_ema50 and ema50_rising) else "WEAK"
    return (
        f"BTC:{status} price={price:.0f} "
        f"ema50={ema50:.0f} ema200={ema200:.0f}"
    )
