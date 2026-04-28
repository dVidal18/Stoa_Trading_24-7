"""
config.py — Configuración central del agente de trading global STOA
"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

# ── Credenciales ───────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY  = os.getenv("ANTHROPIC_API_KEY", "")
ALPACA_API_KEY     = os.getenv("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY  = os.getenv("ALPACA_SECRET_KEY", "")
ALPACA_PAPER       = os.getenv("ALPACA_PAPER", "true").lower() == "true"

# Cuenta 2 (espejo — opcional)
ALPACA_API_KEY_2   = os.getenv("ALPACA_API_KEY_2", "")
ALPACA_SECRET_KEY_2 = os.getenv("ALPACA_SECRET_KEY_2", "")

IBKR_HOST          = os.getenv("IBKR_HOST", "127.0.0.1")
IBKR_PORT          = int(os.getenv("IBKR_PORT", "7497"))
IBKR_CLIENT_ID     = int(os.getenv("IBKR_CLIENT_ID", "1"))

# ── MCP Integraciones (opcional — mejoran análisis) ────────────────────────────
GITHUB_TOKEN        = os.getenv("GITHUB_TOKEN", "")
REDDIT_CLIENT_ID    = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
FINNHUB_API_KEY     = os.getenv("FINNHUB_API_KEY", "")  # Noticias financieras + análisis

# ── Modo de operación del agente ───────────────────────────────────────────────
TRADING_MODE = os.getenv("TRADING_MODE", "exploration")  # "exploration" | "normal"

EXPLORATION_CONFIG = {
    "threshold_multiplier":     0.75,    # multiplica el adaptive_threshold
    "min_threshold_crypto":     30,      # bajado de 35 → 30 (crypto necesita más señales)
    "min_threshold_equity":     35,      # bajado de 40 → 35 (más setups pasan el piso)
    "score_bands": {
        "A": {"min_score": 80, "size_multiplier": 1.0},
        "B": {"min_score": 60, "size_multiplier": 0.5},
        "C": {"min_score": 45, "size_multiplier": 0.25},
    },
    "max_positions_per_market": 4,       # vs RISK_RULES["max_open_positions"] = 3
    "log_all_near_misses":      True,
}

# ── Modo de estrategia ─────────────────────────────────────────────────────────
STRATEGY_MODE = os.getenv("STRATEGY_MODE", "SWING")   # "SWING" | "QUICK"
STRATEGY_PARAMS = {
    # take_profit_pct / stop_loss_pct: fallback % si ATR no disponible
    # atr_tp_mult / atr_sl_mult: multiplicadores ATR para TP/SL dinámico
    "SWING": {
        "take_profit_pct": 0.10, "stop_loss_pct": 0.05,
        "atr_tp_mult": 3.0, "atr_sl_mult": 1.5,
        "trailing_stop_activation_pct": 0.05, "trailing_stop_distance_pct": 0.03,
        "trailing_activation": 0.05, "trailing_distance": 0.03,
    },
    "QUICK": {
        "take_profit_pct": 0.04, "stop_loss_pct": 0.02,
        "atr_tp_mult": 2.0, "atr_sl_mult": 1.5,
        "trailing_stop_activation_pct": 0.02, "trailing_stop_distance_pct": 0.015,
        "trailing_activation": 0.02, "trailing_distance": 0.015,
    },
}

# ── Time stop por modo de estrategia (horas) ───────────────────────────────────
MAX_TRADE_DURATION = {
    "SWING":        48,   # trades tendenciales: máx 48h sin resolver
    "QUICK":        12,   # trades momentum: máx 12h sin resolver
    "SWING_crypto": 96,   # crypto en régimen EXPANSION: más tiempo para capturar movimiento
    "SWING_equity": 48,   # equity en régimen EXPANSION: igual al SWING base
}

# ── Scale-out por niveles (venta parcial escalonada) ───────────────────────────
SCALE_OUT_LEVELS = {
    "SWING": [
        {"pnl_pct": 0.03, "close_pct": 0.25},   # +3% → cerrar 25% de la posición
        {"pnl_pct": 0.05, "close_pct": 0.25},   # +5% → cerrar 25% más
        {"pnl_pct": 0.08, "close_pct": 0.25},   # +8% → cerrar 25% más (queda 25% para trailing)
    ],
    "QUICK": [
        {"pnl_pct": 0.02, "close_pct": 0.50},   # +2% → cerrar 50% (queda 50% para trailing)
    ],
}
SCALE_OUT_ENABLED = True

# ── Modelo IA ──────────────────────────────────────────────────────────────────
AI_MODEL           = "claude-haiku-4-5-20251001"   # Estándar (rápido, barato)
AI_MODEL_PREMIUM   = "claude-sonnet-4-6"            # Premium: crypto y alta convicción
AI_MAX_TOKENS      = 600  # Aumentado de 300 para evitar truncamiento de respuestas
AI_MIN_CONFIDENCE  = 0.60          # Confianza mínima para ejecutar una orden

# ── Signal Scoring Thresholds ──────────────────────────────────────────────────
SIGNAL_SCORE_LONG_THRESHOLD  =  80   # fallback cuando no hay régimen detectado (REGIME_THRESHOLDS tiene prioridad)
SIGNAL_SCORE_SHORT_THRESHOLD = -80   # score <= -80 → SHORT signal (sin posición = skip) — Sistema long-only

# Thresholds dinámicos por régimen de mercado (EMA50/EMA200 + MACD)
REGIME_THRESHOLDS = {
    "STRONG_BULL": 75,   # tendencia alcista fuerte — umbral más bajo (señales más confiables)
    "BULL":        78,   # tendencia alcista — umbral moderado
    "NEUTRAL":     83,   # mercado lateral — umbral estricto
    "BEAR":        72,   # tendencia bajista — umbral bajo (buscar rebounds)
    "STRONG_BEAR": 70,   # tendencia bajista fuerte — umbral mínimo
}

# ── Capital inicial por mercado (USD) ──────────────────────────────────────────
INITIAL_CAPITAL = {
    "usa":     140_000,   # Cash real en Alpaca Paper (actualizado 2026-03-13)
    "asia":    500_000,   # IBKR Paper — mitad del $1M total disponible (actualizado 2026-03-13)
    "europe":  500_000,   # IBKR Paper — mitad del $1M total disponible (actualizado 2026-03-13)
    "crypto":   58_000,   # Valor posiciones crypto en Alpaca Paper (actualizado 2026-03-13)
    "forex":    50_000,   # Sesiones Londres + Nueva York (activo cuando alguna está abierta)
}

# ── Reglas de riesgo ───────────────────────────────────────────────────────────
RISK_RULES = {
    "max_position_pct":              0.20,   # Máx 20% del capital por posición
    "max_open_positions":            3,      # Máx 3 posiciones abiertas por mercado
    "max_order_usd":                 20_000, # Máx $20,000 por orden
    "risk_per_trade_pct":            0.01,   # Riesgo por trade: 1% del capital
    "min_reward_risk_ratio":         2.0,    # R:R mínimo 2:1
    "stop_loss_pct":                 0.05,   # FALLBACK — usar STRATEGY_PARAMS[mode] en código nuevo
    "take_profit_pct":               0.10,   # FALLBACK — usar STRATEGY_PARAMS[mode] en código nuevo
    "trailing_stop_activation_pct":  0.05,   # FALLBACK — usar STRATEGY_PARAMS[mode]
    "trailing_stop_distance_pct":    0.03,   # FALLBACK — usar STRATEGY_PARAMS[mode]
    "max_trades_per_day":            10,     # Máx 10 trades/día por mercado
    "adx_trend_threshold":           20,     # ADX >= 20 → tendencia presente (neutral)
    "adx_strong_threshold":          25,     # ADX >= 25 → tendencia fuerte (boost +10)
    "daily_drawdown_limit":          0.03,   # Default: -3% (usa, europe, asia, forex)
    # Circuit breaker por mercado — crypto tiene mayor volatilidad estructural
    "daily_drawdown_limit_by_market": {
        "usa":    0.03,   # -3%
        "europe": 0.03,   # -3%
        "asia":   0.04,   # -4% (menor liquidez intradía)
        "forex":  0.03,   # -3%
        "crypto": 0.12,   # -12% — crypto puede moverse ±10% en un día normal
    },
    "safety_buffer_min":             30,     # No operar 30 min antes del cierre
    # Sizing dinámico por nivel de confianza (% del capital disponible — fallback)
    "size_high_confidence":          0.20,   # confianza >= 0.85 → 20%
    "size_mid_confidence":           0.15,   # confianza >= 0.75 → 15%
    "size_low_confidence":           0.10,   # confianza >= 0.65 → 10%
}

# ── Watchlists por mercado ─────────────────────────────────────────────────────
WATCHLISTS = {
    "usa": [
        # Tech (megacap)
        "AAPL", "NVDA", "MSFT", "TSLA", "AMZN", "GOOGL", "META",
        # Tech (mid-large)
        "AMD", "INTC", "NFLX", "CRM", "UBER",
        # Financials
        "JPM", "GS", "BAC", "V", "MA", "BRK-B",
        # Energy
        "XOM", "CVX",
        # Healthcare
        "JNJ", "PFE",
        # Consumer
        "WMT", "KO", "DIS",
        # ETFs índices USA
        "SPY",   # S&P 500
        "QQQ",   # Nasdaq 100
        "DIA",   # Dow Jones
        # ETFs globales
        "ACWI",  # MSCI All Country World
        "VT",    # Vanguard Total World
        "EEM",   # MSCI Emerging Markets
        "EFA",   # MSCI EAFE (Europa + Asia desarrollada)
    ],
    "asia": [
        "7203.T",    # Toyota
        "9984.T",    # SoftBank
        "6758.T",    # Sony
        "9432.T",    # NTT (Nippon Telegraph)
        "9983.T",    # Fast Retailing (Uniqlo)
        "2330.TW",   # TSMC (Taiwan)
        "0700.HK",   # Tencent
        "1299.HK",   # AIA
        "1810.HK",   # Xiaomi
        "D05.SI",    # DBS Bank
        "005930.KS", # Samsung
    ],
    "europe": [
        "VOW3.DE",   # Volkswagen
        "SIE.DE",    # Siemens
        "SAP.DE",    # SAP
        "ASML.AS",   # ASML
        "HSBA.L",    # HSBC
        "BP.L",      # BP
        "MC.PA",     # LVMH
        "NESN.SW",   # Nestlé
        "NOVO-B.CO", # Novo Nordisk
        "SAN.MC",    # Santander
    ],
    "forex": [
        "EURUSD=X",  # Euro / US Dollar
        "GBPUSD=X",  # British Pound / US Dollar
        "USDJPY=X",  # US Dollar / Japanese Yen
        "AUDUSD=X",  # Australian Dollar / US Dollar
    ],
}

# ── Datos técnicos ─────────────────────────────────────────────────────────────
HISTORY_PERIOD         = "60d"     # 60 días — suficiente para EMA200 en 1h
INTRADAY_INTERVAL      = "1h"
ANALYSIS_INTERVAL_MIN  = 30        # Ciclo por mercado cada 30 min (jobs independientes)

# ── Régimen de volatilidad ─────────────────────────────────────────────────────
FOREX_SYMBOLS = {"EURUSD=X", "GBPUSD=X", "USDJPY=X", "AUDUSD=X"}

FOREX_SCORE_CONFIG = {
    "atr_pct_expansion":      0.004,   # ATR > 0.4% del precio → expansivo en forex
    "atr_pct_compression":    0.001,   # ATR < 0.1% del precio → comprimido en forex
    "bb_width_expansion":     0.005,   # BB width > 0.5% → volatilidad expandida
    "bb_width_compression":   0.002,   # BB width < 0.2% → volatilidad comprimida
    "vol_ratio_high":         1.2,     # vol_ratio >= 1.2 → sesión activa
    "vol_ratio_mid":          1.1,     # vol_ratio >= 1.1 → liquidez moderada
    "signal_score_threshold": 60,      # Threshold de entrada más bajo (sin volumen)
    "ignore_volume":          True,    # No penalizar vol_ratio bajo en forex
}

VOLATILITY_REGIME_CONFIG = {
    # ATR como % del precio — umbral de expansión/compresión
    "atr_pct_expansion":    0.025,   # ATR > 2.5% del precio → mercado expansivo
    "atr_pct_compression":  0.010,   # ATR < 1.0% del precio → mercado comprimido
    # Bollinger Band Width — ancho relativo de las bandas
    "bb_width_expansion":   0.040,   # BB width > 4% → volatilidad expandida
    "bb_width_compression": 0.020,   # BB width < 2% → volatilidad comprimida
}

# ── Archivos ───────────────────────────────────────────────────────────────────
LOG_FILE = str(BASE_DIR / "logs" / "trading_audit.jsonl")


def validate_config():
    """Verifica que las variables críticas estén definidas."""
    if not ANTHROPIC_API_KEY:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY faltante en .env"
        )

    alpaca_missing = not ALPACA_API_KEY or not ALPACA_SECRET_KEY
    if alpaca_missing:
        print("⚠️  Alpaca keys no configuradas — USA/Crypto en modo SIMULADO")
    if not ALPACA_PAPER:
        print("⚠️  ADVERTENCIA: ALPACA_PAPER=false — modo LIVE activo")

    broker = "SIMULADO" if alpaca_missing else ("PAPER" if ALPACA_PAPER else "LIVE")
    print(f"✅ Configuración validada | Modelo: {AI_MODEL} | Broker: {broker}")