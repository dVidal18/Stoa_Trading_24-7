"""
alpaca_data.py — Descarga datos históricos de Alpaca Markets API.

Características:
- API oficial (no scraping)
- 10+ años de datos históricos
- Gratuito con paper trading
- Múltiples timeframes: 1m, 5m, 15m, 1h, 1d
- Símbolos: US equities, crypto (si está habilitado en cuenta)
"""

import logging
from typing import Optional
from datetime import datetime, timedelta
import pandas as pd

logger = logging.getLogger(__name__)

try:
    from alpaca.data.historical import StockHistoricalDataClient, CryptoHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest, CryptoBarsRequest
    from alpaca.data.timeframe import TimeFrame
    _ALPACA_AVAILABLE = True
except ImportError:
    _ALPACA_AVAILABLE = False
    logger.warning("alpaca-py not installed. Install with: pip install alpaca-py")


def _get_timeframe(interval: str) -> Optional[TimeFrame]:
    """Convierte intervalo string a TimeFrame de Alpaca (v0.43.2)."""
    mapping = {
        "1m": TimeFrame.Minute,
        "5m": TimeFrame.Minute,      # Alpaca v0.43 solo soporta Minute, Hour, Day
        "15m": TimeFrame.Minute,     # Alpaca v0.43 solo soporta Minute, Hour, Day
        "1h": TimeFrame.Hour,
        "1d": TimeFrame.Day,
    }
    return mapping.get(interval, TimeFrame.Hour)


def download_stock_bars(
    symbol: str,
    period: str = "1y",
    interval: str = "1h",
    api_key: Optional[str] = None,
    secret_key: Optional[str] = None,
) -> Optional[pd.DataFrame]:
    """
    Descarga barras históricas de una acción desde Alpaca.

    Args:
        symbol: Símbolo (ej. "AAPL", "MSFT")
        period: Período (ej. "1y", "2y", "5y", "10y")
        interval: Intervalo (ej. "1m", "5m", "15m", "1h", "1d")
        api_key: API key (si None, usa variable de entorno)
        secret_key: Secret key (si None, usa variable de entorno)

    Returns:
        DataFrame con OHLCV o None si falla
    """

    if not _ALPACA_AVAILABLE:
        logger.warning("alpaca-py not available")
        return None

    if not api_key or not secret_key:
        from config import ALPACA_API_KEY, ALPACA_SECRET_KEY
        api_key = ALPACA_API_KEY
        secret_key = ALPACA_SECRET_KEY

    if not api_key or not secret_key:
        logger.error("Alpaca credentials not configured in .env")
        return None

    try:
        logger.info(f"Downloading {symbol} from Alpaca [{period}, {interval}]")

        client = StockHistoricalDataClient(api_key, secret_key)

        # Calcular fechas
        period_to_days = {
            "1m": 1, "3m": 90, "6m": 180,
            "1y": 365, "2y": 730, "5y": 1825, "10y": 3650
        }
        days = period_to_days.get(period, 365)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Request
        timeframe = _get_timeframe(interval)
        if not timeframe:
            logger.error(f"Invalid interval: {interval}")
            return None

        request = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=timeframe,
            start=start_date,
            end=end_date,
        )

        bars = client.get_stock_bars(request)

        if not bars:
            logger.warning(f"Empty response from Alpaca for {symbol}")
            return None

        # BarSet en alpaca-py v0.43 es accesible como diccionario o como DataFrame
        try:
            bar_data = bars[symbol]
            if not bar_data:
                logger.warning(f"No bars for {symbol}")
                return None

            # Convertir lista de Bar objects a DataFrame
            df = pd.DataFrame({
                "Open": [bar.open for bar in bar_data],
                "High": [bar.high for bar in bar_data],
                "Low": [bar.low for bar in bar_data],
                "Close": [bar.close for bar in bar_data],
                "Volume": [bar.volume for bar in bar_data],
            }, index=pd.DatetimeIndex([bar.timestamp for bar in bar_data], name="Date"))
        except (KeyError, TypeError):
            # Fallback: usar .df que retorna DataFrame directamente
            df = bars.df
            if symbol not in df.columns.get_level_values(1):
                logger.warning(f"Symbol {symbol} not in DataFrame columns")
                return None
            # Filtrar solo el símbolo
            df = df[symbol]

        logger.info(f"✅ {symbol}: Downloaded {len(df)} bars from Alpaca")
        return df

    except Exception as e:
        logger.error(f"Error downloading {symbol} from Alpaca: {type(e).__name__}: {str(e)[:200]}")
        return None


def download_crypto_bars(
    symbol: str,
    period: str = "1y",
    interval: str = "1h",
    api_key: Optional[str] = None,
    secret_key: Optional[str] = None,
) -> Optional[pd.DataFrame]:
    """
    Descarga barras históricas de crypto desde Alpaca.

    Args:
        symbol: Símbolo (ej. "BTC/USD", "ETH/USD")
        period: Período
        interval: Intervalo
        api_key: API key
        secret_key: Secret key

    Returns:
        DataFrame con OHLCV o None si falla
    """

    if not _ALPACA_AVAILABLE:
        logger.warning("alpaca-py not available")
        return None

    if not api_key or not secret_key:
        from config import ALPACA_API_KEY, ALPACA_SECRET_KEY
        api_key = ALPACA_API_KEY
        secret_key = ALPACA_SECRET_KEY

    if not api_key or not secret_key:
        logger.error("Alpaca credentials not configured")
        return None

    try:
        logger.info(f"Downloading {symbol} crypto from Alpaca [{period}, {interval}]")

        client = CryptoHistoricalDataClient(api_key, secret_key)

        # Calcular fechas
        period_to_days = {
            "1m": 1, "3m": 90, "6m": 180,
            "1y": 365, "2y": 730, "5y": 1825, "10y": 3650
        }
        days = period_to_days.get(period, 365)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Request
        timeframe = _get_timeframe(interval)
        if not timeframe:
            logger.error(f"Invalid interval: {interval}")
            return None

        request = CryptoBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=timeframe,
            start=start_date,
            end=end_date,
        )

        bars = client.get_crypto_bars(request)

        if not bars:
            logger.warning(f"Empty response from Alpaca for {symbol}")
            return None

        # BarSet en alpaca-py v0.43 es accesible como diccionario o como DataFrame
        try:
            bar_data = bars[symbol]
            if not bar_data:
                logger.warning(f"No bars for {symbol}")
                return None

            # Convertir lista de Bar objects a DataFrame
            df = pd.DataFrame({
                "Open": [bar.open for bar in bar_data],
                "High": [bar.high for bar in bar_data],
                "Low": [bar.low for bar in bar_data],
                "Close": [bar.close for bar in bar_data],
                "Volume": [bar.volume for bar in bar_data],
            }, index=pd.DatetimeIndex([bar.timestamp for bar in bar_data], name="Date"))
        except (KeyError, TypeError):
            # Fallback: usar .df que retorna DataFrame directamente
            df = bars.df
            if symbol not in df.columns.get_level_values(1):
                logger.warning(f"Symbol {symbol} not in DataFrame columns")
                return None
            # Filtrar solo el símbolo
            df = df[symbol]

        logger.info(f"✅ {symbol}: Downloaded {len(df)} bars from Alpaca (crypto)")
        return df

    except Exception as e:
        logger.error(f"Error downloading {symbol} from Alpaca: {type(e).__name__}: {str(e)[:200]}")
        return None


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)

    # Test
    symbols = sys.argv[1:] if len(sys.argv) > 1 else ["AAPL", "MSFT"]

    for sym in symbols:
        df = download_stock_bars(sym, period="1y", interval="1h")
        if df is not None:
            print(f"✅ {sym}: {len(df)} bars")
        else:
            print(f"❌ {sym}: Failed")
