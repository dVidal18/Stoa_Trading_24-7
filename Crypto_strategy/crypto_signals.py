"""
crypto_signals.py — Filtros y señal de entrada EXCLUSIVOS para crypto.

Responsabilidades:
  1. Filtro de volatilidad ATR (crypto-native)
  2. Filtro de extensión (no perseguir precio)
  3. Filtro de liquidez (volumen)
  4. Evaluación del setup de pullback
  5. Confirmación de entrada
  6. Función principal: evaluate_entry_signal()

Cada función retorna (passes: bool, reason: str) para trazabilidad completa.

REGLA: Solo llamar desde crypto_strategy.py.
"""

from __future__ import annotations

import logging

from crypto_config import (
    CONFIRM_BODY_ATR_MIN,
    CONFIRM_MACD_HIST_MIN,
    CONFIRM_RSI_TURNING,
    CRYPTO_ATR_RATIO_MAX,
    CRYPTO_ATR_RATIO_MIN,
    CRYPTO_MAX_EXTENSION_ATR,
    CRYPTO_MIN_VOL_RATIO,
    PULLBACK_MAX_BELOW_EMA50,
    PULLBACK_RSI_MAX,
    PULLBACK_RSI_MIN,
)

logger = logging.getLogger("crypto.signals")


# ── Resultado de señal ─────────────────────────────────────────────────────────

class SignalResult:
    """Resultado completo de la evaluación de señal."""

    def __init__(self, passes: bool, reason: str, details: dict | None = None):
        self.passes  = passes
        self.reason  = reason
        self.details = details or {}

    def __bool__(self) -> bool:
        return self.passes

    def __repr__(self) -> str:
        status = "PASS" if self.passes else "FAIL"
        return f"SignalResult({status}, '{self.reason}')"


# ── Filtro 1: Volatilidad ATR ──────────────────────────────────────────────────

def filter_volatility(data: dict) -> SignalResult:
    """
    Valida que la volatilidad esté en rango operativo crypto-native.

    atr_ratio = ATR / close
    Rango válido: [CRYPTO_ATR_RATIO_MIN, CRYPTO_ATR_RATIO_MAX]
    """
    atr_ratio = data.get("atr_ratio", 0.0)
    symbol    = data.get("symbol", "?")

    if atr_ratio < CRYPTO_ATR_RATIO_MIN:
        reason = (
            f"atr_ratio_too_low "
            f"(ratio={atr_ratio:.4f} min={CRYPTO_ATR_RATIO_MIN})"
        )
        logger.info(f"[{symbol}] volatility FAIL: {reason}")
        return SignalResult(False, reason, {"atr_ratio": atr_ratio})

    if atr_ratio > CRYPTO_ATR_RATIO_MAX:
        reason = (
            f"atr_ratio_too_high "
            f"(ratio={atr_ratio:.4f} max={CRYPTO_ATR_RATIO_MAX})"
        )
        logger.info(f"[{symbol}] volatility FAIL: {reason}")
        return SignalResult(False, reason, {"atr_ratio": atr_ratio})

    logger.debug(f"[{symbol}] volatility PASS (ratio={atr_ratio:.4f})")
    return SignalResult(True, "volatility_ok", {"atr_ratio": atr_ratio})


# ── Filtro 2: Extensión de precio ──────────────────────────────────────────────

def filter_extension(data: dict) -> SignalResult:
    """
    Bloquea entrada si el precio está demasiado lejos de EMA20.

    distancia_atr = (close - EMA20) / ATR
    Si > CRYPTO_MAX_EXTENSION_ATR → precio extendido, no entrar.
    """
    price  = data.get("price",  0.0)
    ema20  = data.get("ema20",  price)
    atr    = data.get("atr",    1.0)
    symbol = data.get("symbol", "?")

    if atr <= 0:
        return SignalResult(False, "atr_zero_extension_check")

    dist_atr = (price - ema20) / atr

    if dist_atr > CRYPTO_MAX_EXTENSION_ATR:
        reason = (
            f"price_too_extended "
            f"(dist={dist_atr:.2f} ATR, max={CRYPTO_MAX_EXTENSION_ATR})"
        )
        logger.info(f"[{symbol}] extension FAIL: {reason}")
        return SignalResult(False, reason, {"dist_atr": dist_atr})

    # Precio por debajo de EMA20 también es info útil (pullback profundo)
    logger.debug(f"[{symbol}] extension PASS (dist_ema20={dist_atr:.2f} ATR)")
    return SignalResult(True, "extension_ok", {"dist_atr": dist_atr})


# ── Filtro 3: Liquidez / Volumen ───────────────────────────────────────────────

def filter_liquidity(data: dict) -> SignalResult:
    """
    Valida que el volumen no esté colapsado.

    vol_ratio = volumen_actual / media_20_barras
    Si < CRYPTO_MIN_VOL_RATIO → liquidez insuficiente.
    """
    vol_ratio = data.get("vol_ratio", 1.0)
    symbol    = data.get("symbol",    "?")

    if vol_ratio < CRYPTO_MIN_VOL_RATIO:
        reason = (
            f"volume_collapsed "
            f"(vol_ratio={vol_ratio:.2f} min={CRYPTO_MIN_VOL_RATIO})"
        )
        logger.info(f"[{symbol}] liquidity FAIL: {reason}")
        return SignalResult(False, reason, {"vol_ratio": vol_ratio})

    logger.debug(f"[{symbol}] liquidity PASS (vol_ratio={vol_ratio:.2f})")
    return SignalResult(True, "liquidity_ok", {"vol_ratio": vol_ratio})


# ── Evaluación del pullback ────────────────────────────────────────────────────

def evaluate_pullback(data: dict) -> SignalResult:
    """
    Evalúa si el precio está en zona de pullback válida.

    Condiciones:
      - precio entre EMA20 y EMA50 (o recuperando EMA20 desde abajo)
      - RSI en zona media [PULLBACK_RSI_MIN, PULLBACK_RSI_MAX]
      - pullback no demasiado profundo (no romper bajo EMA50 × factor)

    El pullback es el setup previo a la confirmación.
    """
    price  = data.get("price",  0.0)
    ema20  = data.get("ema20",  price)
    ema50  = data.get("ema50",  price)
    rsi    = data.get("rsi",    50.0)
    symbol = data.get("symbol", "?")

    # RSI fuera de zona media
    if rsi < PULLBACK_RSI_MIN:
        reason = f"rsi_too_low (rsi={rsi:.1f} min={PULLBACK_RSI_MIN})"
        logger.info(f"[{symbol}] pullback FAIL: {reason}")
        return SignalResult(False, reason, {"rsi": rsi})

    if rsi > PULLBACK_RSI_MAX:
        reason = f"rsi_too_high (rsi={rsi:.1f} max={PULLBACK_RSI_MAX})"
        logger.info(f"[{symbol}] pullback FAIL: {reason}")
        return SignalResult(False, reason, {"rsi": rsi})

    # Pullback demasiado profundo: precio rompe claramente bajo EMA50
    deep_threshold = ema50 * PULLBACK_MAX_BELOW_EMA50
    if price < deep_threshold:
        reason = (
            f"pullback_too_deep "
            f"(price={price:.4f} threshold={deep_threshold:.4f} "
            f"ema50={ema50:.4f})"
        )
        logger.info(f"[{symbol}] pullback FAIL: {reason}")
        return SignalResult(False, reason, {"price": price, "ema50": ema50})

    # Precio debe estar cerca del área EMA20-EMA50 (zona de pullback válida)
    # Aceptamos precio entre EMA20 y EMA50, o levemente por encima de EMA20
    # (recuperación en curso)
    in_pullback_zone = price <= ema20 * 1.02  # no más del 2% sobre EMA20 para pullback
    if not in_pullback_zone:
        reason = (
            f"price_above_pullback_zone "
            f"(price={price:.4f} ema20={ema20:.4f} ratio={price/ema20:.4f})"
        )
        logger.info(f"[{symbol}] pullback FAIL: {reason}")
        return SignalResult(False, reason)

    logger.debug(
        f"[{symbol}] pullback PASS "
        f"(price={price:.4f} ema20={ema20:.4f} ema50={ema50:.4f} rsi={rsi:.1f})"
    )
    return SignalResult(True, "pullback_valid", {"rsi": rsi, "price": price})


# ── Confirmación de entrada ────────────────────────────────────────────────────

def evaluate_confirmation(data: dict) -> SignalResult:
    """
    Valida la vela de confirmación alcista.

    Condiciones:
      1. Vela claramente alcista: close > open
      2. Cuerpo real >= CONFIRM_BODY_ATR_MIN × ATR
      3. MACD histograma >= CONFIRM_MACD_HIST_MIN (momentum no negativo)
      4. RSI girando al alza: RSI actual > RSI de 2 barras atrás
    """
    price       = data.get("price",          0.0)
    open_price  = data.get("open",           price)
    candle_body = data.get("candle_body",    0.0)
    atr         = data.get("atr",            1.0)
    macd_hist   = data.get("macd_hist",      0.0)
    rsi         = data.get("rsi",            50.0)
    rsi_prev2   = data.get("rsi_prev2",      rsi)
    symbol      = data.get("symbol",         "?")

    # 1. Vela alcista (close > open)
    if price <= open_price:
        reason = f"candle_not_bullish (close={price:.4f} open={open_price:.4f})"
        logger.info(f"[{symbol}] confirmation FAIL: {reason}")
        return SignalResult(False, reason)

    # 2. Cuerpo mínimo
    min_body = CONFIRM_BODY_ATR_MIN * atr
    if candle_body < min_body:
        reason = (
            f"candle_body_too_small "
            f"(body={candle_body:.4f} min={min_body:.4f})"
        )
        logger.info(f"[{symbol}] confirmation FAIL: {reason}")
        return SignalResult(False, reason)

    # 3. MACD no negativo
    if macd_hist < CONFIRM_MACD_HIST_MIN:
        reason = f"macd_negative (hist={macd_hist:.4f})"
        logger.info(f"[{symbol}] confirmation FAIL: {reason}")
        return SignalResult(False, reason)

    # 4. RSI girando al alza (si activado en config)
    if CONFIRM_RSI_TURNING and rsi <= rsi_prev2:
        reason = f"rsi_not_turning (rsi={rsi:.1f} rsi_prev2={rsi_prev2:.1f})"
        logger.info(f"[{symbol}] confirmation FAIL: {reason}")
        return SignalResult(False, reason)

    logger.debug(
        f"[{symbol}] confirmation PASS "
        f"(body={candle_body:.4f} macd={macd_hist:.4f} rsi={rsi:.1f})"
    )
    return SignalResult(
        True, "confirmation_valid",
        {"candle_body": candle_body, "macd_hist": macd_hist, "rsi": rsi},
    )


# ── Función principal ──────────────────────────────────────────────────────────

def evaluate_entry_signal(data: dict) -> SignalResult:
    """
    Evalúa todos los filtros de señal en orden.
    Retorna al primer fallo (fail-fast).

    Orden de evaluación:
      1. Volatilidad ATR
      2. Extensión de precio
      3. Liquidez / volumen
      4. Setup de pullback
      5. Confirmación de entrada

    Returns:
        SignalResult con passes=True solo si TODOS los filtros pasan.
    """
    symbol = data.get("symbol", "?")

    checks = [
        ("volatility",    filter_volatility),
        ("extension",     filter_extension),
        ("liquidity",     filter_liquidity),
        ("pullback",      evaluate_pullback),
        ("confirmation",  evaluate_confirmation),
    ]

    for name, fn in checks:
        result = fn(data)
        if not result:
            logger.info(f"[{symbol}] signal REJECTED at {name}: {result.reason}")
            return result

    logger.info(f"[{symbol}] signal CONFIRMED — all filters passed")
    return SignalResult(True, "entry_confirmed", data)
