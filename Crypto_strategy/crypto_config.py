"""
crypto_config.py — Configuración EXCLUSIVA de la estrategia Crypto Trend Pullback v1.

REGLA ABSOLUTA: Este archivo solo aplica a market == "crypto".
Nunca importar ni reutilizar estos valores en equities, forex, asia o europe.

Estrategia: Crypto Trend Pullback v1
Dirección:  LONG ONLY
Timeframe:  1H (tendencia + setup)
Modo:       Paper trading primero
"""

# ── Universo de activos ────────────────────────────────────────────────────────
# Solo pares líquidos. Formato yfinance (sufijo -USD).
CRYPTO_UNIVERSE = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "BNB-USD",
    "XRP-USD",
    "LINK-USD",
    "AVAX-USD",
    "ADA-USD",
]

# BTC es el activo guía — no se le aplica btc_filter a sí mismo
BTC_SYMBOL = "BTC-USD"

# ── Timeframe de datos ─────────────────────────────────────────────────────────
# Un solo timeframe 1H. Se agrega 4H en v2.
CRYPTO_HISTORY_PERIOD   = "60d"   # 60 días de historial
CRYPTO_DATA_INTERVAL    = "1h"    # barras de 1 hora

# ── Régimen de mercado (evaluado en 1H) ───────────────────────────────────────
# BULLISH:       EMA50 > EMA200  AND  close > EMA50  AND  ADX >= 20
# BEARISH:       EMA50 < EMA200  AND  close < EMA50  AND  ADX >= 20
# NEUTRAL/CHOP:  cualquier otro caso
REGIME_ADX_MIN          = 20     # ADX mínimo para considerar tendencia presente

# ── Filtro BTC (aplica a todas las altcoins) ──────────────────────────────────
# BTC se considera débil si:
#   close < EMA50  OR  EMA50 < EMA200
BTC_MIN_CLOSE_VS_EMA50  = 1.0    # close debe ser >= EMA50 * este factor
BTC_EMA50_VS_EMA200_MIN = 1.0    # EMA50 debe ser >= EMA200 * este factor

# ── Filtro de volatilidad ATR ─────────────────────────────────────────────────
# atr_ratio = ATR(14) / close
# Crypto-native: 1.5% mínimo, 8% máximo (en barras 1H)
CRYPTO_ATR_RATIO_MIN    = 0.015  # por debajo: mercado dormido, no operar
CRYPTO_ATR_RATIO_MAX    = 0.08   # por encima: caos, no operar

# ── Filtro de extensión ───────────────────────────────────────────────────────
# Bloquear entrada si precio está demasiado lejos de EMA20
# distancia = (close - EMA20) / ATR  —  si > MAX_ATR_DIST, precio está extendido
CRYPTO_MAX_EXTENSION_ATR = 2.5   # máximo 2.5 ATR de distancia a EMA20

# ── Setup de pullback (1H) ────────────────────────────────────────────────────
# Pullback válido: precio entre EMA20 y EMA50, RSI en zona media
PULLBACK_RSI_MIN        = 40     # RSI no debe estar en sobreventa extrema
PULLBACK_RSI_MAX        = 62     # RSI no debe estar en sobrecompra

# Pullback profundo: si close < EMA50 * este factor, el pullback es demasiado
PULLBACK_MAX_BELOW_EMA50 = 0.985  # close no debe ir más de 1.5% bajo EMA50

# ── Confirmación de entrada ───────────────────────────────────────────────────
# Vela de confirmación alcista: close > open y cuerpo real suficiente
CONFIRM_BODY_ATR_MIN    = 0.25   # cuerpo mínimo = 0.25 × ATR

# MACD histograma debe ser >= 0 (momentum no negativo)
CONFIRM_MACD_HIST_MIN   = 0.0

# RSI debe estar girando: RSI actual > RSI de 2 barras atrás
CONFIRM_RSI_TURNING     = True

# ── Stop Loss ─────────────────────────────────────────────────────────────────
# Stop: swing_low del pullback con buffer ATR
# Fallback si no se detecta swing_low claro: 1.5 ATR bajo entrada
SL_ATR_BUFFER           = 0.3    # buffer adicional al swing_low (0.3 × ATR)
SL_FALLBACK_ATR_MULT    = 1.5    # fallback: entrada - 1.5 × ATR
SL_MAX_ATR_MULT         = 2.5    # nunca permitir stop > 2.5 ATR de distancia

# ── Take Profit y Exits ───────────────────────────────────────────────────────
# Exits parciales basados en R múltiplo
TP1_R                   = 1.0    # primer parcial en 1R — cerrar 40%
TP2_R                   = 2.0    # segundo parcial en 2R — cerrar 35%
# Resto (25%) se deja correr con trailing stop

TP1_CLOSE_PCT           = 0.40   # porcentaje a cerrar en TP1
TP2_CLOSE_PCT           = 0.35   # porcentaje a cerrar en TP2
# El 0.25 restante usa trailing

# Trailing stop: EMA20 actúa como trailing dinámico
# Si close < EMA20 × este factor → exit defensivo
TRAILING_EMA20_FACTOR   = 0.992  # 0.8% de tolerancia bajo EMA20

# Exit defensivo adicional: pérdida desde entrada
MAX_LOSS_FROM_ENTRY_PCT = 0.035  # si posición cae > 3.5% desde entrada → exit

# ── Gestión de riesgo ─────────────────────────────────────────────────────────
CRYPTO_RISK_PER_TRADE   = 0.005  # 0.5% del capital por trade (paper: conservador)
CRYPTO_MAX_RISK_TRADE   = 0.010  # máximo absoluto: 1.0%
CRYPTO_MAX_POSITIONS    = 3      # máximo 3 posiciones crypto simultáneas
CRYPTO_MAX_TOTAL_RISK   = 0.020  # riesgo agregado máximo: 2.0%

# ── Volumen mínimo (filtro de liquidez) ───────────────────────────────────────
# Volumen relativo: vol_actual / vol_media_20 barras
CRYPTO_MIN_VOL_RATIO    = 0.5    # volumen no debe estar colapsado (< 50% de media)

# ── Timing del ciclo ──────────────────────────────────────────────────────────
CRYPTO_CYCLE_INTERVAL_MIN = 60   # evaluar cada 60 minutos (alineado con barras 1H)
CRYPTO_EXIT_CHECK_MIN     = 15   # revisar exits cada 15 minutos

# ── Cooldown entre trades del mismo símbolo ───────────────────────────────────
CRYPTO_COOLDOWN_HOURS   = 4      # esperar 4h antes de re-entrar al mismo símbolo
