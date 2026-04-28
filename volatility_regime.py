"""
volatility_regime.py — Clasificador de régimen de volatilidad para STOA Trading.

Detecta si un activo está en expansión, rango normal o compresión de volatilidad
usando los datos que ya retorna fetch_data() en main_scheduler.py.
No requiere datos adicionales ni llamadas a APIs externas.

──────────────────────────────────────────────────────────────────────────────
USO:
    from volatility_regime import classify_volatility_regime

    data = fetch_data("BTC-USD")   # dict de main_scheduler.py
    regime = classify_volatility_regime(data)

    print(regime["regime"])                 # "EXPANSION"
    print(regime["recommended_hold_hours"]) # 96
    print(regime["trailing_multiplier"])    # 2.0
    print(regime["sl_multiplier"])          # 2.0
    print(regime["allow_reentry"])          # True
    print(regime["adx_required"])           # 20

──────────────────────────────────────────────────────────────────────────────
EJEMPLOS DE SALIDA:

    BTC-USD en breakout fuerte (ATR 3%, BB wide, volumen 2.5x):
    → {"regime": "EXPANSION", "expansion_score": 1.0, "atr_pct": 0.030,
       "recommended_hold_hours": 96, "trailing_multiplier": 2.0,
       "sl_multiplier": 2.0, "allow_reentry": True, "adx_required": 20}

    SPY en sesión tranquila (ATR 0.8%, BB estrecho, volumen 1.2x):
    → {"regime": "COMPRESSION", "expansion_score": 0.15, "atr_pct": 0.008,
       "recommended_hold_hours": 24, "trailing_multiplier": 1.0,
       "sl_multiplier": 1.0, "allow_reentry": False, "adx_required": 30}

    AAPL en día normal (ATR 1.5%, BB normal, volumen 1.6x):
    → {"regime": "NORMAL", "expansion_score": 0.45, "atr_pct": 0.015,
       "recommended_hold_hours": 48, "trailing_multiplier": 1.5,
       "sl_multiplier": 1.5, "allow_reentry": False, "adx_required": 25}

──────────────────────────────────────────────────────────────────────────────
INTEGRACIÓN CON STRATEGY_PARAMS (config.py):

    Los multiplicadores de trailing/SL pueden combinarse con STRATEGY_PARAMS:

        sp = STRATEGY_PARAMS[trade_mode]
        regime = classify_volatility_regime(data)

        effective_sl_mult = sp["atr_sl_mult"] * regime["sl_multiplier"]
        effective_trailing = sp["trailing_stop_distance_pct"] * regime["trailing_multiplier"]

    Esto da stops más amplios en EXPANSION (activo moviéndose fuerte) y
    stops más estrechos en COMPRESSION (poco movimiento esperado).
──────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from config import FOREX_SCORE_CONFIG, FOREX_SYMBOLS, VOLATILITY_REGIME_CONFIG, RISK_RULES


def classify_volatility_regime(data: dict, symbol: str = "") -> dict:
    """
    Clasifica el régimen de volatilidad de un activo.

    Args:
        data: Dict retornado por fetch_data() en main_scheduler.py.
              Campos requeridos: atr, price, bb_width, vol_ratio.
              Si alguno falta, se usa un valor neutral y se continúa.

    Returns:
        Dict con las claves:
            regime                 "EXPANSION" | "NORMAL" | "COMPRESSION"
            expansion_score        float 0.0–1.0 (suma ponderada de los 3 componentes)
            atr_pct                float (ATR como fracción del precio, ej. 0.025)
            recommended_hold_hours int   (96 / 48 / 24)
            trailing_multiplier    float (2.0 / 1.5 / 1.0)
            sl_multiplier          float (2.0 / 1.5 / 1.0)
            allow_reentry          bool  (True solo en EXPANSION)
            adx_required           int   (20 / 25 / 30)
    """
    is_forex = symbol in FOREX_SYMBOLS
    cfg = VOLATILITY_REGIME_CONFIG

    # Umbrales calibrados por tipo de activo
    atr_exp  = FOREX_SCORE_CONFIG["atr_pct_expansion"]    if is_forex else cfg["atr_pct_expansion"]
    atr_comp = FOREX_SCORE_CONFIG["atr_pct_compression"]  if is_forex else cfg["atr_pct_compression"]
    bb_exp   = FOREX_SCORE_CONFIG["bb_width_expansion"]   if is_forex else cfg["bb_width_expansion"]
    bb_comp  = FOREX_SCORE_CONFIG["bb_width_compression"] if is_forex else cfg["bb_width_compression"]

    price     = float(data.get("price",     1.0))   # evitar div/0
    atr       = float(data.get("atr",       0.0))
    bb_width  = float(data.get("bb_width",  0.0))
    vol_ratio = float(data.get("vol_ratio", 1.0))

    # Prevenir división por cero
    atr_pct = (atr / price) if price > 0 else 0.0

    # ── Componente 1: ATR como % del precio (peso 0.4) ─────────────────────────
    if atr_pct > atr_exp:
        atr_component = 0.4
    elif atr_pct > atr_comp:
        atr_component = 0.2
    else:
        atr_component = 0.0

    # ── Componente 2: Bollinger Band Width (peso 0.3) ──────────────────────────
    if bb_width > bb_exp:
        bb_component = 0.3
    elif bb_width > bb_comp:
        bb_component = 0.15
    else:
        bb_component = 0.0

    # ── Componente 3: Volume ratio (peso 0.3) ──────────────────────────────────
    if vol_ratio >= 2.0:
        vol_component = 0.3
    elif vol_ratio >= 1.5:
        vol_component = 0.15
    else:
        vol_component = 0.0

    expansion_score = atr_component + bb_component + vol_component

    # ── Override ADX: mercado lateral fuerza COMPRESSION si score es ambiguo ──
    adx             = float(data.get("adx", 20.0))
    adx_threshold   = float(RISK_RULES.get("adx_trend_threshold", 20))
    adx_lateral     = adx < adx_threshold   # True → sin tendencia

    # Clasificación
    if expansion_score >= 0.6:
        regime = "EXPANSION"
        recommended_hold_hours = 96
        trailing_multiplier    = 2.0
        sl_multiplier          = 2.0
        allow_reentry          = True
        adx_required           = 20
    elif expansion_score >= 0.3:
        regime = "NORMAL"
        recommended_hold_hours = 48
        trailing_multiplier    = 1.5
        sl_multiplier          = 1.5
        allow_reentry          = False
        adx_required           = 25
    else:
        regime = "COMPRESSION"
        recommended_hold_hours = 24
        trailing_multiplier    = 1.0
        sl_multiplier          = 1.0
        allow_reentry          = False
        adx_required           = 30

    # ADX override: si el mercado es lateral y el score no es claramente EXPANSION,
    # forzar COMPRESSION para evitar entrar en rangos sin tendencia
    if adx_lateral and expansion_score < 0.5 and regime != "COMPRESSION":
        regime                 = "COMPRESSION"
        recommended_hold_hours = 24
        trailing_multiplier    = 1.0
        sl_multiplier          = 1.0
        allow_reentry          = False
        adx_required           = 30

    return {
        "regime":                 regime,
        "expansion_score":        round(expansion_score, 4),
        "atr_pct":                round(atr_pct, 6),
        "recommended_hold_hours": recommended_hold_hours,
        "trailing_multiplier":    trailing_multiplier,
        "sl_multiplier":          sl_multiplier,
        "allow_reentry":          allow_reentry,
        "adx_required":           adx_required,
    }
