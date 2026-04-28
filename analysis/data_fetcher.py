"""Data fetching and technical indicators."""
from __future__ import annotations

import time as _time
import pandas as pd
from config import HISTORY_PERIOD, INTRADAY_INTERVAL
from portfolio.state import _vix_cache
from yfinance_wrapper import download_with_retries

# Lazy import de ta
ta = None


def fetch_data(symbol: str) -> dict | None:
    """
    Descarga historial con yfinance y calcula indicadores con la librería `ta`.
    Indicadores: RSI, Stochastic, MACD + histograma, EMA200, BB Width, ATR, Volumen.
    Retorna None si los datos son insuficientes.
    """
    global ta
    if ta is None:
        import ta as _ta
        ta = _ta
    try:
        hist = download_with_retries(symbol, period=HISTORY_PERIOD, interval=INTRADAY_INTERVAL, min_rows=30)
        if hist is None or hist.empty or len(hist) < 30:
            return None

        # yfinance >= 0.2.x puede retornar columnas multi-level — aplanar
        if isinstance(hist.columns, pd.MultiIndex):
            hist.columns = hist.columns.get_level_values(0)

        close  = hist["Close"]
        high   = hist["High"]
        low    = hist["Low"]
        volume = hist["Volume"]

        price = float(close.iloc[-1])

        # RSI(14)
        rsi_val = ta.momentum.RSIIndicator(close=close, window=14).rsi().iloc[-1]
        rsi = float(rsi_val) if not pd.isna(rsi_val) else 50.0

        # Stochastic(14, 3)
        stoch    = ta.momentum.StochasticOscillator(high=high, low=low, close=close,
                                                    window=14, smooth_window=3)
        stoch_k  = float(stoch.stoch().iloc[-1])       if not pd.isna(stoch.stoch().iloc[-1])   else 50.0
        stoch_d  = float(stoch.stoch_signal().iloc[-1]) if not pd.isna(stoch.stoch_signal().iloc[-1]) else 50.0

        # MACD (12/26/9)
        macd_obj  = ta.trend.MACD(close=close, window_slow=26, window_fast=12, window_sign=9)
        macd_val  = macd_obj.macd().iloc[-1]
        macd_hist_val = macd_obj.macd_diff().iloc[-1]
        macd      = float(macd_val)      if not pd.isna(macd_val)      else 0.0
        macd_hist = float(macd_hist_val) if not pd.isna(macd_hist_val) else 0.0

        # EMA 50 y EMA 200
        ema50_val  = ta.trend.EMAIndicator(close=close, window=50).ema_indicator().iloc[-1]
        ema200_val = ta.trend.EMAIndicator(close=close, window=200).ema_indicator().iloc[-1]
        ema50  = float(ema50_val)  if not pd.isna(ema50_val)  else price
        ema200 = float(ema200_val) if not pd.isna(ema200_val) else price

        # Rango 20 períodos (para detección de breakout)
        high_20 = float(close.tail(20).max())
        low_20  = float(close.tail(20).min())

        # Swing high/low reciente: máximo del high y mínimo del low en últimas 5 velas
        swing_high = float(high.tail(5).max()) if not high.tail(5).empty else price * 1.02
        swing_low  = float(low.tail(5).min())  if not low.tail(5).empty  else price * 0.98

        # Cambio porcentual de la última vela (open → close)
        open_last = float(hist["Open"].iloc[-1])
        price_change_1h = ((price - open_last) / open_last * 100
                           if open_last > 0 else 0.0)

        # Bollinger Bands width
        bb = ta.volatility.BollingerBands(close=close, window=20, window_dev=2)
        bb_width_val = bb.bollinger_wband().iloc[-1]
        bb_width = float(bb_width_val) if not pd.isna(bb_width_val) else 0.0

        # ATR(14)
        atr_val = ta.volatility.AverageTrueRange(high=high, low=low, close=close,
                                                  window=14).average_true_range().iloc[-1]
        atr = float(atr_val) if not pd.isna(atr_val) else 0.0

        # ADX(14) — fuerza de la tendencia (no dirección)
        adx_indicator = ta.trend.ADXIndicator(high=high, low=low, close=close, window=14)
        adx_val = adx_indicator.adx().iloc[-1]
        adx = float(adx_val) if not pd.isna(adx_val) else 20.0

        # Volumen ratio vs media 20 períodos
        vol_mean  = volume.tail(20).mean()
        last_vol  = volume.iloc[-1]
        vol_ratio = (float(last_vol / vol_mean)
                     if vol_mean > 0 and not pd.isna(last_vol)
                     else 1.0)

        return {
            "symbol":     symbol,
            "price":      price,
            "rsi":        rsi,
            "stoch_k":    stoch_k,
            "stoch_d":    stoch_d,
            "macd":       macd,
            "macd_hist":  macd_hist,
            "ema50":      ema50,
            "ema200":     ema200,
            "ema200_pct": ((price - ema200) / ema200 * 100) if ema200 else 0.0,
            "bb_width":   bb_width,
            "atr":        atr,
            "adx":        adx,
            "vol_ratio":  vol_ratio,
            "high_20":         high_20,
            "low_20":          low_20,
            "swing_high":      swing_high,
            "swing_low":       swing_low,
            "price_change_1h": price_change_1h,
        }

    except Exception as e:
        print(f"  ⚠️  fetch_data({symbol}): {e}")
        return None


def fetch_vix() -> float:
    """Descarga el VIX con caché de 1 hora. Fallback: 20.0 (neutral)."""
    now = _time.time()
    if now - _vix_cache["ts"] < 3600:
        return _vix_cache["value"]
    try:
        hist = download_with_retries("^VIX", period="2d", interval="1d", min_rows=1)
        if hist is not None and not hist.empty:
            val = round(float(hist["Close"].iloc[-1]), 2)
            _vix_cache["value"] = val
            _vix_cache["ts"] = now
            return val
    except Exception:
        pass
    _vix_cache["ts"] = now
    return _vix_cache["value"]


__all__ = ["fetch_data", "fetch_vix"]
