"""
scoring.py — Scoring cuantitativo de señales técnicas.

Módulo compartido entre main_scheduler.py y backtester.py.
Única fuente de verdad para calculate_signal_score().

Componente              Rango     Fuente
─────────────────────── ──────── ────────────────────────────
Trend alignment         -20/+20  EMA50 vs EMA200
Momentum                -20/+20  RSI(14)
Volatility condition    -15/+15  vol_ratio
Breakout confirmation   -25/+25  precio vs rango 20 períodos
Volume confirmation     -10/+10  vol_ratio direccional
Market clarity          -10/+10  MACD histograma
ADX strength            -20/+10  ADX(14)
"""

from config import (
    FOREX_SYMBOLS,
    FOREX_SCORE_CONFIG,
    RISK_RULES,
    SIGNAL_SCORE_LONG_THRESHOLD,
    SIGNAL_SCORE_SHORT_THRESHOLD,
)


def calculate_signal_score(data, symbol: str = "", regime: str = "NEUTRAL") -> dict:
    """
    Evalúa la calidad de la señal con 6 componentes independientes.

    Componente              Rango     Fuente
    ─────────────────────── ──────── ────────────────────────────
    Trend alignment         -20/+20  EMA50 vs EMA200
    Momentum                -20/+20  RSI(14)
    Volatility condition    -15/+15  vol_ratio
    Breakout confirmation   -25/+25  precio vs rango 20 períodos
    Volume confirmation     -10/+10  vol_ratio direccional
    Market clarity          -10/+10  MACD histograma

    Decisión:
      score >= +60 → LONG   (solo BUY si no hay posición)
      score <= -60 → SHORT  (skip si no hay posición — no short selling)
      entre -60/+60 → NEUTRAL → trade filtrado
    """
    score = 0
    breakdown = {}
    is_forex = symbol in FOREX_SYMBOLS

    # 1. Trend alignment: EMA50 vs EMA200
    ema50  = data.get("ema50",  None)
    ema200 = data.get("ema200", None)
    if ema50 is not None and ema200 is not None and ema200 > 0:
        ratio = (ema50 - ema200) / ema200
        if ratio > 0.002:
            trend_score = 20
        elif ratio < -0.002:
            if regime in ("BEAR", "STRONG_BEAR"):
                trend_score = -10  # reducido de -20
            else:
                trend_score = -20
        else:
            # Zona de cruce: gradual ±20
            trend_score = int(ratio / 0.002 * 20)
    else:
        trend_score = 0
    breakdown["trend"] = trend_score
    score += trend_score

    # 2. Momentum: RSI(14)
    rsi = data.get("rsi", 50.0)
    if rsi > 55:
        mom_score = min(20, int((rsi - 55) / 15 * 20))
    elif rsi < 45:
        mom_score = max(-20, int((rsi - 45) / 15 * 20))
    else:
        mom_score = 0
    breakdown["momentum"] = mom_score
    score += mom_score

    # 3. Volatility condition: vol_ratio
    vol_ratio = data.get("vol_ratio", 1.0)
    if is_forex:
        if vol_ratio >= FOREX_SCORE_CONFIG["vol_ratio_high"]:
            vol_score = 15
        elif vol_ratio >= FOREX_SCORE_CONFIG["vol_ratio_mid"]:
            vol_score = 8
        else:
            vol_score = 0   # No penalizar en forex — liquidez siempre presente
    else:
        if vol_ratio >= 2.0:
            vol_score = 15    # expansión → entorno ideal para breakouts
        elif vol_ratio >= 1.3:
            vol_score = 8
        elif vol_ratio >= 0.7:
            vol_score = 0     # normal
        else:
            vol_score = -15   # compresión extrema → evitar
    breakdown["volatility"] = vol_score
    score += vol_score

    # 4. Breakout confirmation: precio vs rango de 20 períodos
    price   = data.get("price", 0.0)
    high_20 = data.get("high_20", price)
    low_20  = data.get("low_20",  price)
    if high_20 > low_20 and price > 0:
        if price >= high_20 * 0.999:
            breakout_score = 25    # rompiendo máximo del rango
        elif price <= low_20 * 1.001:
            breakout_score = -25   # rompiendo mínimo del rango
        else:
            pct_in_range   = (price - low_20) / (high_20 - low_20)
            breakout_score = int((pct_in_range - 0.5) * 20)   # -10 a +10
    else:
        breakout_score = 0
    breakdown["breakout"] = breakout_score
    score += breakout_score

    # 5. Volume confirmation: direccional según tendencia (ignorar en forex)
    if is_forex:
        vol_conf = 0   # Volumen no es representativo en forex (mercado OTC)
    elif vol_ratio >= 1.5:
        vol_conf = 10 if trend_score >= 0 else -10
    elif vol_ratio >= 1.0:
        vol_conf = 0
    else:
        vol_conf = -10
    breakdown["volume"] = vol_conf
    score += vol_conf

    # 6. Market clarity: dirección del MACD histograma
    macd_hist = data.get("macd_hist", 0.0)
    if macd_hist > 0:
        clarity_score = 10
    elif macd_hist < 0:
        clarity_score = -10
    else:
        clarity_score = 0
    breakdown["clarity"] = clarity_score
    score += clarity_score

    # 7. ADX(14) — fuerza de tendencia (penaliza mercados laterales)
    adx = data.get("adx", 20.0)
    adx_strong  = RISK_RULES.get("adx_strong_threshold", 25)
    adx_neutral = RISK_RULES.get("adx_trend_threshold",  20)

    if adx >= adx_strong:
        adx_score = 10    # tendencia fuerte — boost
    elif adx >= adx_neutral:
        adx_score = 0     # tendencia presente — neutral
    else:
        adx_score = -10   # mercado lateral — penalización moderada (era -20, demasiado agresivo)

    breakdown["adx"] = adx_score
    score += adx_score

    # Dirección final
    if score >= SIGNAL_SCORE_LONG_THRESHOLD:
        direction = "LONG"
    elif score <= SIGNAL_SCORE_SHORT_THRESHOLD:
        direction = "SHORT"
    else:
        direction = "NEUTRAL"

    return {"total": score, "breakdown": breakdown, "direction": direction}
