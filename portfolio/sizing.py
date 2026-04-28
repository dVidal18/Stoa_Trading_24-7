"""Position sizing calculations — dimensionamiento de posiciones."""
from __future__ import annotations

from config import RISK_RULES, STRATEGY_PARAMS


def _dynamic_position_size(cash: float, confidence: float) -> float:
    """
    Retorna el monto máximo a invertir según la confianza del agente.

        >= 0.85 → 20% del capital (alta convicción)
        >= 0.75 → 15% del capital
        >= 0.65 → 10% del capital (mínimo ejecutable)

    Siempre acotado por RISK_RULES['max_order_usd'].
    """
    if confidence >= 0.85:
        pct = RISK_RULES["size_high_confidence"]
    elif confidence >= 0.75:
        pct = RISK_RULES["size_mid_confidence"]
    else:
        pct = RISK_RULES["size_low_confidence"]
    return min(cash * pct, RISK_RULES["max_order_usd"])


def _calculate_stop_loss(data, direction, mode: str = "SWING"):
    """
    Stop loss basado en swing high/low y atr_sl_mult×ATR (el más cercano al precio gana).

    El multiplicador ATR se lee de STRATEGY_PARAMS[mode]["atr_sl_mult"] (config.py).
      SWING: atr_sl_mult = 1.5
      QUICK: atr_sl_mult = 0.9
    Fallback a 2.0 si el modo no existe en STRATEGY_PARAMS.

    Long:  stop = max(swing_low,  price - atr_sl_mult×ATR)  → menor riesgo
    Short: stop = min(swing_high, price + atr_sl_mult×ATR)  → menor riesgo
    """
    price      = data.get("price", 0.0)
    atr        = data.get("atr",        0.0)
    swing_low  = data.get("swing_low",  price * 0.97)
    swing_high = data.get("swing_high", price * 1.03)
    atr_sl_mult = STRATEGY_PARAMS.get(mode, {}).get("atr_sl_mult", 2.0)

    if direction == "LONG":
        atr_stop = (price - atr_sl_mult * atr) if atr > 0 else price * 0.97
        return max(swing_low, atr_stop)   # más cercano = menor riesgo
    else:
        atr_stop = (price + atr_sl_mult * atr) if atr > 0 else price * 1.03
        return min(swing_high, atr_stop)


def _risk_based_position_size(capital, price, stop_loss, fractional=False):
    """
    Sizing basado en riesgo fijo del 1% del capital (RISK_RULES['risk_per_trade_pct']).

      qty = (capital × 1%) / |price − stop_loss|

    Acotado por max_order_usd y max_position_pct.
    Retorna 0 si el stop es inválido o el precio es 0.

    fractional=True: para crypto — retorna float (Alpaca soporta fracciones).
    fractional=False: para acciones/forex — retorna int (brokers de renta variable).
    """
    risk_amount   = capital * RISK_RULES["risk_per_trade_pct"]
    risk_per_unit = abs(price - stop_loss)
    if risk_per_unit <= 0 or price <= 0:
        return 0
    if fractional:
        qty            = round(risk_amount / risk_per_unit, 6)
        max_qty_by_usd = round(RISK_RULES["max_order_usd"] / price, 6)
        max_qty_by_pct = round((capital * RISK_RULES["max_position_pct"]) / price, 6)
        return max(0.0, min(qty, max_qty_by_usd, max_qty_by_pct))
    else:
        qty            = int(risk_amount / risk_per_unit)
        max_qty_by_usd = int(RISK_RULES["max_order_usd"] / price)
        max_qty_by_pct = int((capital * RISK_RULES["max_position_pct"]) / price)
        return max(0, min(qty, max_qty_by_usd, max_qty_by_pct))


__all__ = [
    "_dynamic_position_size",
    "_calculate_stop_loss",
    "_risk_based_position_size",
]
