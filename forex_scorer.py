"""
forex_scorer.py — Scoring especializado para pares de divisas.

Completamente independiente del scoring de equities.
Componentes basados en mean-reversion, volatilidad, sesión y momentum.
Total: ±100 puntos.
"""

from datetime import datetime, timezone
from config import FOREX_SCORE_CONFIG
from yfinance_wrapper import download_with_retries

# ── Caché D1 (TTL 1h por símbolo) ────────────────────────────────────────────
_D1_CACHE: dict = {}    # {symbol: {adx_d, trend_d_bull, cached_at}}
_D1_CACHE_TTL = 3600    # segundos


def _neutral(threshold: int, regime: str) -> dict:
    return {
        "total":     0,
        "regime":    regime,
        "threshold": threshold,
        "passes":    False,
        "direction": "NEUTRAL",
        "session":   "",
        "breakdown": {},
    }


def _get_d1_context(symbol: str):
    """Obtiene ADX(14) diario y tendencia EMA20/50 con caché TTL de 1h."""
    now_ts = datetime.now(timezone.utc).timestamp()
    cached = _D1_CACHE.get(symbol)
    if cached and (now_ts - cached["cached_at"]) < _D1_CACHE_TTL:
        return cached["adx_d"], cached["trend_d_bull"]

    adx_d        = 20.0
    trend_d_bull = True
    try:
        import ta as _ta
        hist_d = download_with_retries(symbol, period="60d", interval="1d", min_rows=14)
        if hist_d is not None and len(hist_d) >= 14:
            adx_d = float(
                _ta.trend.ADXIndicator(
                    hist_d["High"], hist_d["Low"],
                    hist_d["Close"], window=14
                ).adx().iloc[-1]
            )
            ema50_d      = float(hist_d["Close"].ewm(span=50).mean().iloc[-1])
            ema20_d      = float(hist_d["Close"].ewm(span=20).mean().iloc[-1])
            trend_d_bull = ema20_d > ema50_d
    except Exception:
        pass

    _D1_CACHE[symbol] = {
        "adx_d":        adx_d,
        "trend_d_bull": trend_d_bull,
        "cached_at":    now_ts,
    }
    return adx_d, trend_d_bull


def _get_session(now_utc: datetime) -> str:
    """Clasifica la sesión forex según hora UTC."""
    h = now_utc.hour + now_utc.minute / 60.0
    if 13.0 <= h < 17.0:
        return "london_ny_overlap"
    if 8.0 <= h < 10.0:
        return "london_open"
    if 13.0 <= h < 15.0:
        return "ny_open"
    if 0.0 <= h < 8.0:
        return "asia"
    return "other"


def score_forex(data: dict, symbol: str = "") -> dict:
    """
    Calcula el score forex para un par de divisas.

    Parámetros esperados en data:
        price, ema50, ema200, rsi, macd_hist, vol_ratio,
        bb_width, atr, high_20, low_20, adx

    Retorna:
        {
          "total":     int,
          "regime":    str,      # "range" | "breakout" | "mixed"
          "threshold": int,      # dinámico por régimen
          "passes":    bool,
          "breakdown": dict,
          "session":   str,
          "direction": str,      # "LONG" | "SHORT" | "NEUTRAL"
        }
    """
    price     = float(data.get("price",     1.0))
    ema50     = float(data.get("ema50",     price))
    ema200    = float(data.get("ema200",    price))
    rsi       = float(data.get("rsi",       50.0))
    macd_hist = float(data.get("macd_hist", 0.0))
    bb_width  = float(data.get("bb_width",  0.003))
    atr       = float(data.get("atr",       0.0))
    high_20   = float(data.get("high_20",   price))
    low_20    = float(data.get("low_20",    price))

    atr_pct              = atr / price if price > 0 else 0.0
    atr_expansion_thr    = FOREX_SCORE_CONFIG.get("atr_pct_expansion",   0.004)
    atr_compression_thr  = FOREX_SCORE_CONFIG.get("atr_pct_compression", 0.001)

    now_utc = datetime.now(timezone.utc)
    session = _get_session(now_utc)

    # ── 1. Mean Reversion (±30) ─────────────────────────────────────────────
    # RSI score (±20)
    if rsi < 30:
        rsi_score = +20
    elif rsi < 40:
        rsi_score = +10
    elif rsi > 70:
        rsi_score = -20
    elif rsi > 60:
        rsi_score = -10
    else:
        rsi_score = 0

    # BB reversion (±10)
    rng = high_20 - low_20
    if rng > 0:
        bb_pos = (price - low_20) / rng
        if bb_pos < 0.20:
            bb_score = +10
        elif bb_pos > 0.80:
            bb_score = -10
        else:
            bb_score = 0
    else:
        bb_pos   = 0.5
        bb_score = 0

    mean_reversion = rsi_score + bb_score

    # ── 2. Volatility Trigger (±15) ─────────────────────────────────────────
    if atr_pct > atr_expansion_thr:
        vol_score = +15
    elif atr_pct > atr_compression_thr:
        vol_score = +5
    else:
        vol_score = -10

    # ── 3. Breakout (±20) — solo válido en overlap Londres+NY ───────────────
    in_overlap = (session == "london_ny_overlap")
    if in_overlap:
        if high_20 > 0 and price >= high_20 * 0.999:
            breakout_score = +20
        elif low_20 > 0 and price <= low_20 * 1.001:
            breakout_score = -20
        else:
            breakout_score = 0
    else:
        breakout_score = 0

    # ── 4. Momentum (±15) ───────────────────────────────────────────────────
    if macd_hist > 0:
        momentum_score = +15 if macd_hist > 0.0001 else +8
    elif macd_hist < 0:
        momentum_score = -15 if macd_hist < -0.0001 else -8
    else:
        momentum_score = 0

    # ── 5. Session Boost (±20) ──────────────────────────────────────────────
    SESSION_BOOST = {
        "london_ny_overlap": +20,
        "london_open":       +10,
        "ny_open":           +10,
        "asia":              -5,
        "other":              0,
    }
    session_score = SESSION_BOOST.get(session, 0)

    # ── 6. Trend bonus (solo positivo, ±5) ──────────────────────────────────
    trend_bonus = +5 if ema50 > ema200 else 0

    # ── Total ────────────────────────────────────────────────────────────────
    total = mean_reversion + vol_score + breakout_score + momentum_score + session_score + trend_bonus

    # ── Régimen de mercado ───────────────────────────────────────────────────
    if bb_width < 0.002:
        regime = "range"
    elif atr_pct > 0.004:
        regime = "breakout"
    else:
        regime = "mixed"

    # ── Threshold dinámico ───────────────────────────────────────────────────
    THRESHOLDS = {"range": 40, "breakout": 55, "mixed": 45}
    threshold = THRESHOLDS[regime]

    # ── Dirección (preliminar) ───────────────────────────────────────────────
    if total >= threshold:
        direction = "LONG"
    elif total <= -threshold:
        direction = "SHORT"
    else:
        direction = "NEUTRAL"

    # ── Filtro macro D1 (ADX diario) ─────────────────────────────────────────
    if symbol:
        adx_d, trend_d_bull = _get_d1_context(symbol)
        if adx_d > 25:
            if direction == "LONG" and not trend_d_bull:
                return _neutral(threshold, regime)
            if direction == "SHORT" and trend_d_bull:
                return _neutral(threshold, regime)

    # ── Filtro de tendencia H1 (ADX horario) ─────────────────────────────────
    adx        = float(data.get("adx", 20.0))
    trend_bull = ema50 > ema200

    if adx > 40:
        # Tendencia muy fuerte — mean reversion demasiado arriesgado
        direction = "NEUTRAL"
        total     = 0
    elif adx > 30:
        # Tendencia moderada — solo operar en dirección de la tendencia
        if direction == "LONG" and not trend_bull:
            direction = "NEUTRAL"
            total     = 0
        elif direction == "SHORT" and trend_bull:
            direction = "NEUTRAL"
            total     = 0
        else:
            # En dirección de la tendencia: reducir score (mercado tendencial)
            total = int(total * 0.6)

    passes = (
        (direction == "LONG"  and total >= threshold) or
        (direction == "SHORT" and total <= -threshold)
    )

    return {
        "total":     total,
        "regime":    regime,
        "threshold": threshold,
        "passes":    passes,
        "direction": direction,
        "session":   session,
        "breakdown": {
            "mean_reversion": mean_reversion,
            "rsi":            rsi_score,
            "bb_reversion":   bb_score,
            "volatility":     vol_score,
            "breakout":       breakout_score,
            "momentum":       momentum_score,
            "session":        session_score,
            "trend_bonus":    trend_bonus,
        },
    }
