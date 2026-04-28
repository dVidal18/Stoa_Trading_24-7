"""
crypto_data.py — Fetching de datos e indicadores EXCLUSIVOS para crypto.

Responsabilidades:
  - Descargar barras 1H para símbolos del CRYPTO_UNIVERSE
  - Calcular indicadores propios: EMA20, EMA50, EMA200, RSI, MACD, ATR, ADX
  - Detectar swing_low del pullback
  - Calcular atr_ratio (crypto-native)
  - No depende de fetch_data() de main_scheduler.py

REGLA: Este módulo solo se importa desde crypto_strategy.py.
       Nunca llamarlo desde run_cycle() ni lógica de equities.
"""

from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

try:
    import yfinance as yf
    _YF_AVAILABLE = True
except ImportError:
    _YF_AVAILABLE = False

try:
    import ta
    _TA_AVAILABLE = True
except ImportError:
    _TA_AVAILABLE = False

from crypto_config import (
    CRYPTO_DATA_INTERVAL,
    CRYPTO_HISTORY_PERIOD,
)

logger = logging.getLogger("crypto.data")


# ── Tipos ──────────────────────────────────────────────────────────────────────

CryptoData = dict  # tipo semántico — diccionario de indicadores


# ── Fetching principal ─────────────────────────────────────────────────────────

def fetch_crypto_data(symbol: str) -> Optional[CryptoData]:
    """
    Descarga historial 1H para el símbolo y calcula todos los indicadores
    necesarios para la estrategia Crypto Trend Pullback v1.

    Retorna None si los datos son insuficientes o hay error.

    Indicadores calculados:
      price, ema20, ema50, ema200, rsi, rsi_prev2,
      macd_hist, macd_hist_prev, atr, atr_ratio,
      adx, volume, vol_ratio, swing_low,
      candle_body, close_prev
    """
    if not _TA_AVAILABLE:
        logger.error("Librería 'ta' no disponible — pip install ta")
        return None

    if not _YF_AVAILABLE:
        logger.error("Librería 'yfinance' no disponible — pip install yfinance")
        return None

    try:
        hist = yf.Ticker(symbol).history(
            period=CRYPTO_HISTORY_PERIOD,
            interval=CRYPTO_DATA_INTERVAL,
        )
    except Exception as e:
        logger.warning(f"[{symbol}] Error descargando datos: {e}")
        return None

    if hist is None or hist.empty or len(hist) < 50:
        logger.warning(f"[{symbol}] Datos insuficientes: {len(hist) if hist is not None else 0} barras")
        return None

    # Normalizar columnas multi-level (yfinance >= 0.2.x)
    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    close  = hist["Close"]
    high   = hist["High"]
    low    = hist["Low"]
    volume = hist["Volume"]

    price = float(close.iloc[-1])
    if price <= 0:
        return None

    # ── EMAs ──────────────────────────────────────────────────────────────────
    ema20_s  = ta.trend.EMAIndicator(close=close, window=20).ema_indicator()
    ema50_s  = ta.trend.EMAIndicator(close=close, window=50).ema_indicator()
    ema200_s = ta.trend.EMAIndicator(close=close, window=200).ema_indicator()

    ema20  = _safe_float(ema20_s.iloc[-1],  price)
    ema50  = _safe_float(ema50_s.iloc[-1],  price)
    ema200 = _safe_float(ema200_s.iloc[-1], price)

    # ── RSI(14) — actual y 2 barras atrás para detectar giro ─────────────────
    rsi_series = ta.momentum.RSIIndicator(close=close, window=14).rsi()
    rsi        = _safe_float(rsi_series.iloc[-1],  50.0)
    rsi_prev2  = _safe_float(rsi_series.iloc[-3],  50.0) if len(rsi_series) >= 3 else rsi

    # ── MACD histograma — actual y barra anterior ─────────────────────────────
    macd_obj      = ta.trend.MACD(close=close, window_slow=26, window_fast=12, window_sign=9)
    macd_hist     = _safe_float(macd_obj.macd_diff().iloc[-1], 0.0)
    macd_hist_prev = _safe_float(macd_obj.macd_diff().iloc[-2], 0.0) if len(close) >= 2 else 0.0

    # ── ATR(14) y atr_ratio ────────────────────────────────────────────────────
    atr_series = ta.volatility.AverageTrueRange(
        high=high, low=low, close=close, window=14
    ).average_true_range()
    atr       = _safe_float(atr_series.iloc[-1], price * 0.02)
    atr_ratio = atr / price if price > 0 else 0.0

    # ── ADX(14) ────────────────────────────────────────────────────────────────
    adx_ind = ta.trend.ADXIndicator(high=high, low=low, close=close, window=14)
    adx     = _safe_float(adx_ind.adx().iloc[-1], 20.0)

    # ── Volumen relativo (vol actual vs media 20 barras) ──────────────────────
    vol_current = float(volume.iloc[-1]) if not pd.isna(volume.iloc[-1]) else 0.0
    vol_mean20  = float(volume.tail(20).mean())
    vol_ratio   = (vol_current / vol_mean20) if vol_mean20 > 0 else 1.0

    # ── Vela de confirmación ──────────────────────────────────────────────────
    open_price  = float(hist["Open"].iloc[-1])
    close_prev  = float(close.iloc[-2]) if len(close) >= 2 else price
    candle_body = abs(price - open_price)  # cuerpo real de la última vela

    # ── Swing low del pullback (mínimo de las últimas 5-10 barras) ─────────────
    # Buscar el swing low reciente para calcular stop loss
    swing_low = _detect_swing_low(low, lookback=10)

    return {
        "symbol":         symbol,
        "price":          price,
        "open":           open_price,
        "close_prev":     close_prev,
        "candle_body":    candle_body,
        "ema20":          ema20,
        "ema50":          ema50,
        "ema200":         ema200,
        "rsi":            rsi,
        "rsi_prev2":      rsi_prev2,
        "macd_hist":      macd_hist,
        "macd_hist_prev": macd_hist_prev,
        "atr":            atr,
        "atr_ratio":      atr_ratio,
        "adx":            adx,
        "volume":         vol_current,
        "vol_ratio":      vol_ratio,
        "swing_low":      swing_low,
    }


def fetch_all_crypto_data(symbols: list[str]) -> dict[str, Optional[CryptoData]]:
    """
    Descarga datos para todos los símbolos del universo.
    BTC siempre se fetchea primero — es el activo guía.

    Retorna dict {symbol: data_or_None}.
    """
    results: dict[str, Optional[CryptoData]] = {}

    # BTC primero — garantiza que el filtro BTC siempre tiene datos frescos
    from crypto_config import BTC_SYMBOL
    btc_symbols  = [s for s in symbols if s == BTC_SYMBOL]
    alt_symbols  = [s for s in symbols if s != BTC_SYMBOL]

    for sym in btc_symbols + alt_symbols:
        results[sym] = fetch_crypto_data(sym)
        if results[sym] is None:
            logger.warning(f"[{sym}] Sin datos — omitido en este ciclo")

    return results


# ── Helpers ────────────────────────────────────────────────────────────────────

def _safe_float(val, default: float) -> float:
    """Convierte a float, retorna default si es NaN o None."""
    try:
        v = float(val)
        return v if not pd.isna(v) else default
    except (TypeError, ValueError):
        return default


def _detect_swing_low(low_series: pd.Series, lookback: int = 10) -> float:
    """
    Detecta el swing low del pullback reciente.

    Busca el mínimo local en las últimas `lookback` barras, excluyendo
    la barra actual (evita usar el low de la vela de entrada como stop).

    Si no hay swing claro, retorna el mínimo absoluto del período.
    """
    if len(low_series) < lookback + 1:
        return float(low_series.min())

    # Excluir última barra (vela actual)
    window = low_series.iloc[-(lookback + 1):-1]
    return float(window.min())
