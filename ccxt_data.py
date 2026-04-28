"""
ccxt_data.py — Descarga datos de crypto desde múltiples exchanges vía CCXT.

Características:
- Acceso a 100+ exchanges (Binance, Bybit, Kraken, etc.)
- Datos históricos completos y confiables
- Sin limitaciones de API para datos históricos
- Gratuito
- Timeframes: 1m, 5m, 15m, 1h, 4h, 1d, 1w, 1M
"""

import logging
from typing import Optional, List
import pandas as pd

logger = logging.getLogger(__name__)

try:
    import ccxt
    _CCXT_AVAILABLE = True
except ImportError:
    _CCXT_AVAILABLE = False
    logger.warning("ccxt not installed. Install with: pip install ccxt")


def download_crypto_bars(
    symbol: str,
    timeframe: str = "1d",
    limit: int = 1000,
    exchange_name: str = "binance",
) -> Optional[pd.DataFrame]:
    """
    Descarga barras históricas de crypto desde un exchange CCXT.

    Args:
        symbol: Símbolo (ej. "BTC/USDT", "ETH/USDT", "SOL/USDT")
        timeframe: Timeframe (ej. "1m", "5m", "15m", "1h", "4h", "1d", "1w", "1M")
        limit: Número máximo de velas (típicamente 1000)
        exchange_name: Nombre del exchange (ej. "binance", "bybit", "kraken", "coinbase")

    Returns:
        DataFrame con OHLCV o None si falla
    """

    if not _CCXT_AVAILABLE:
        logger.warning("ccxt not available")
        return None

    try:
        logger.info(f"Downloading {symbol} from {exchange_name} [{timeframe}]")

        # Crear instancia del exchange
        exchange_class = getattr(ccxt, exchange_name)
        exchange = exchange_class()

        # Validar que el exchange soporta el símbolo
        if not exchange.has["fetchOHLCV"]:
            logger.error(f"{exchange_name} does not support fetchOHLCV")
            return None

        # Descargar datos
        ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)

        if not ohlcv:
            logger.warning(f"No data returned for {symbol} from {exchange_name}")
            return None

        # Convertir a DataFrame
        df = pd.DataFrame(
            ohlcv,
            columns=["timestamp", "Open", "High", "Low", "Close", "Volume"]
        )

        # Convertir timestamp de milisegundos a datetime
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        df.set_index("timestamp", inplace=True)
        df.index.name = "Date"

        logger.info(f"✅ {symbol}: Downloaded {len(df)} bars from {exchange_name}")
        return df

    except Exception as e:
        logger.error(f"Error downloading {symbol} from {exchange_name}: {type(e).__name__}: {str(e)[:200]}")
        return None


def get_available_exchanges() -> List[str]:
    """Retorna lista de exchanges disponibles en CCXT."""
    if not _CCXT_AVAILABLE:
        return []
    return ccxt.exchanges


def test_exchange_symbol(symbol: str, exchange_name: str = "binance") -> bool:
    """Verifica si un símbolo existe en un exchange."""
    if not _CCXT_AVAILABLE:
        return False

    try:
        exchange_class = getattr(ccxt, exchange_name)
        exchange = exchange_class()
        exchange.load_markets()
        return symbol in exchange.symbols
    except Exception as e:
        logger.warning(f"Error testing {symbol} on {exchange_name}: {e}")
        return False


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)

    # Test
    symbols = sys.argv[1:] if len(sys.argv) > 1 else ["BTC/USDT", "ETH/USDT", "SOL/USDT"]

    for sym in symbols:
        df = download_crypto_bars(sym, timeframe="1d", limit=500)
        if df is not None:
            print(f"✅ {sym}: {len(df)} candles")
        else:
            print(f"❌ {sym}: Failed")
