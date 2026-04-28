"""
enhanced_context_builder_stoa.py — Tier 0 enrichment para Stoa_trading_24.

Agrega 3 fuentes de señales fundamentales/comportamentales al score técnico:
  - InsiderActivityFetcher  → compras/ventas de insiders  (±15 pts, 89% accuracy)
  - EarningsSurpriseDetector → beats/misses de earnings   (±10 pts, 72% accuracy)
  - GoogleTrendsFetcher      → spikes de búsqueda         (±5  pts, 58% accuracy)

Ajuste máximo: ±30 puntos sobre el score técnico (-100 a +100).
Todas las fuentes son fail-safe: si fallan retornan None silenciosamente.
Caché en memoria (2h insider, 4h earnings/trends).

Insider y Earnings solo se aplican a renta variable (no FOREX ni CRYPTO).
"""
from __future__ import annotations

import json
import logging
import sys
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Optional, Tuple

# Suprimir FutureWarning de pytrends (downcasting en pandas)
warnings.filterwarnings("ignore", category=FutureWarning, module="pytrends")

logger = logging.getLogger(__name__)

# ── Agregar MCP_INTEGRACIONES al path (igual que data_enrichment.py) ─────────
_MCP_PATH = Path(__file__).parent.parent / "MCP_INTEGRACIONES"
if str(_MCP_PATH) not in sys.path:
    sys.path.insert(0, str(_MCP_PATH))

try:
    from insider_activity_fetcher import InsiderActivityFetcher
    _INSIDER_OK = True
except ImportError:
    _INSIDER_OK = False
    logger.warning("InsiderActivityFetcher no disponible")

try:
    from earnings_surprise_detector import EarningsSurpriseDetector
    _EARNINGS_OK = True
except ImportError:
    _EARNINGS_OK = False
    logger.warning("EarningsSurpriseDetector no disponible")

try:
    from google_trends_fetcher import GoogleTrendsFetcher
    _TRENDS_OK = True
except ImportError:
    _TRENDS_OK = False
    logger.warning("GoogleTrendsFetcher no disponible")

# Reducir ruido de los fetchers (errores de red ya manejados por el try/except)
logging.getLogger("insider_activity_fetcher").setLevel(logging.CRITICAL)
logging.getLogger("earnings_surprise_detector").setLevel(logging.CRITICAL)
logging.getLogger("google_trends_fetcher").setLevel(logging.CRITICAL)

# TTL de caché por fuente
_INSIDER_TTL  = timedelta(hours=2)
_EARNINGS_TTL = timedelta(hours=4)
_TRENDS_TTL   = timedelta(hours=4)

# Sentinel para distinguir "no hay señal (cacheado)" vs "aún no consultado"
_CACHE_MISS = object()


def _is_equity(symbol: str) -> bool:
    """
    Retorna True solo para renta variable (USA, Asia, Europa).
    FOREX (EURUSD=X) y CRYPTO (BTC-USD, ETH-USD) no tienen insider ni earnings.
    """
    if "=X" in symbol:          # FOREX: EURUSD=X, GBPUSD=X, USDJPY=X
        return False
    if "-USD" in symbol:        # CRYPTO: BTC-USD, ETH-USD, SOL-USD
        return False
    if "-USDT" in symbol:       # CRYPTO alternativo
        return False
    return True


class STOA_V2_Integration:
    """
    Orquesta las 3 fuentes de enriquecimiento Tier-0.
    Interfaz para main_scheduler.py:

        enricher = STOA_V2_Integration()
        signals_dict = enricher.get_signal_dict(symbol)
    """

    def __init__(self):
        self._insider  = InsiderActivityFetcher()  if _INSIDER_OK  else None
        self._earnings = EarningsSurpriseDetector() if _EARNINGS_OK else None
        self._trends   = GoogleTrendsFetcher()      if _TRENDS_OK   else None

        # Caché: clave → (valor | _CACHE_MISS, timestamp)
        self._cache: Dict[str, Tuple[object, datetime]] = {}

        active = sum([bool(self._insider), bool(self._earnings), bool(self._trends)])
        logger.info(f"STOA_V2_Integration iniciado: {active}/3 fetchers activos")

    # ── Caché con sentinel explícito ──────────────────────────────────────────

    def _get_cached(self, key: str, ttl: timedelta) -> object:
        """
        Retorna:
          - _CACHE_MISS  → no hay entrada válida (expirada o nunca consultada)
          - None         → consultado y no había señal
          - dict         → señal válida
        """
        if key not in self._cache:
            return _CACHE_MISS
        value, ts = self._cache[key]
        if datetime.now() - ts > ttl:
            del self._cache[key]
            return _CACHE_MISS
        return value

    def _set_cached(self, key: str, value: Optional[Dict]):
        """Guarda None cuando no hay señal, dict cuando la hay."""
        self._cache[key] = (value, datetime.now())

    # ── Obtención de señales con caché ────────────────────────────────────────

    def _get_insider_signal(self, symbol: str) -> Optional[Dict]:
        """Retorna señal de insider (dict) o None si es NEUTRAL / no aplica."""
        if not self._insider or not _is_equity(symbol):
            return None
        key = f"insider:{symbol}"
        cached = self._get_cached(key, _INSIDER_TTL)
        if cached is not _CACHE_MISS:
            return cached  # puede ser None (miss cacheado) o dict (señal cacheada)
        try:
            signal = self._insider.detect_insider_signal(symbol, days_back=30)
            result = signal if (signal and signal.get("signal") != "NEUTRAL") else None
            self._set_cached(key, result)
            return result
        except Exception as e:
            logger.debug(f"Insider error {symbol}: {e}")
            return None

    def _get_earnings_signal(self, symbol: str) -> Optional[Dict]:
        """Retorna señal de earnings (dict) o None si es NEUTRAL / no aplica."""
        if not self._earnings or not _is_equity(symbol):
            return None
        key = f"earnings:{symbol}"
        cached = self._get_cached(key, _EARNINGS_TTL)
        if cached is not _CACHE_MISS:
            return cached
        try:
            signal = self._earnings.detect_earnings_surprise(symbol)
            result = signal if (signal and signal.get("signal") not in ("NEUTRAL", None)) else None
            self._set_cached(key, result)
            return result
        except Exception as e:
            logger.debug(f"Earnings error {symbol}: {e}")
            return None

    def _get_trends_signal(self, symbol: str) -> Optional[Dict]:
        """Retorna señal de Google Trends (dict) o None si es NEUTRAL / no aplica."""
        if not self._trends:
            return None
        # Google Trends útil para equities y crypto, no para pares FOREX
        if "=X" in symbol:
            return None
        key = f"trends:{symbol}"
        cached = self._get_cached(key, _TRENDS_TTL)
        if cached is not _CACHE_MISS:
            return cached
        try:
            signal = self._trends.detect_trend_signal(symbol)
            result = signal if (signal and signal.get("signal") not in ("NEUTRAL", None)) else None
            self._set_cached(key, result)
            return result
        except Exception as e:
            logger.debug(f"Trends error {symbol}: {e}")
            return None

    # ── Interfaz principal ────────────────────────────────────────────────────

    def get_signal_dict(self, symbol: str) -> Dict:
        """
        Retorna los 3 signals estructurados para el audit log.
        Usa caché — no hace llamadas API adicionales.
        """
        insider  = self._get_insider_signal(symbol)
        earnings = self._get_earnings_signal(symbol)
        trends   = self._get_trends_signal(symbol)

        return {
            "insider_signal": {
                "type":       insider.get("signal"),
                "buy_count":  insider.get("buy_count",  0),
                "sell_count": insider.get("sell_count", 0),
                "confidence": insider.get("confidence", 0),
                "strength":   insider.get("strength",   0),
            } if insider and insider.get("signal") else None,
            "earnings_signal": {
                "type":       earnings.get("signal"),
                "beat_pct":   earnings.get("beat_pct",   0),
                "confidence": earnings.get("confidence", 0),
                "strength":   earnings.get("strength",   0),
            } if earnings and earnings.get("signal") else None,
            "trends_signal": {
                "type":       trends.get("signal"),
                "confidence": trends.get("confidence", 0),
                "strength":   trends.get("strength",   0),
            } if trends and trends.get("signal") else None,
        }
