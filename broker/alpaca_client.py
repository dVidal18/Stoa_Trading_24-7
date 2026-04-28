"""Alpaca broker client — lazy initialization."""
from __future__ import annotations

from config import (
    ALPACA_API_KEY,
    ALPACA_API_KEY_2,
    ALPACA_PAPER,
    ALPACA_SECRET_KEY,
    ALPACA_SECRET_KEY_2,
)

# ── Alpaca — imports solamente (conexión lazy en _get_alpaca()) ─────────────────
try:
    from alpaca.trading.client import TradingClient as _AlpacaTradingClient
    from alpaca.trading.enums import OrderSide, TimeInForce
    from alpaca.trading.requests import MarketOrderRequest
    _alpaca_installed = True
except ImportError:
    _alpaca_installed = False
    OrderSide = TimeInForce = MarketOrderRequest = None  # type: ignore

_alpaca_client    = None
_alpaca_ok        = False
_alpaca2_client   = None
_alpaca2_ok       = False
_alpaca_init_done = False


def _get_alpaca():
    """Inicializa Alpaca de forma lazy. Retorna (client, ok, client2, ok2).

    La primera llamada abre la conexión HTTP con Alpaca.
    Las siguientes devuelven el resultado cacheado al instante.
    Seguro de importar: no hay conexiones de red al cargar el módulo.
    """
    global _alpaca_client, _alpaca_ok, _alpaca2_client, _alpaca2_ok, _alpaca_init_done
    if _alpaca_init_done:
        return _alpaca_client, _alpaca_ok, _alpaca2_client, _alpaca2_ok
    _alpaca_init_done = True

    if not _alpaca_installed:
        print("⚠️  alpaca-py no instalado — USA/Crypto en modo simulado.")
        return None, False, None, False

    try:
        _alpaca_client = _AlpacaTradingClient(
            ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=ALPACA_PAPER
        )
        _alpaca_ok = True
    except Exception as e:
        print(f"⚠️  Alpaca no disponible: {e} — USA/Crypto en modo simulado.")
        _alpaca_ok     = False
        _alpaca_client = None

    try:
        if ALPACA_API_KEY_2 and ALPACA_SECRET_KEY_2:
            _alpaca2_client = _AlpacaTradingClient(
                ALPACA_API_KEY_2, ALPACA_SECRET_KEY_2, paper=ALPACA_PAPER
            )
            _alpaca2_ok = True
            print("✅ Alpaca Cuenta 2 conectada — órdenes espejadas")
        else:
            _alpaca2_client = None
            _alpaca2_ok     = False
    except Exception as e:
        print(f"⚠️  Alpaca Cuenta 2 no disponible: {e}")
        _alpaca2_client = None
        _alpaca2_ok     = False

    return _alpaca_client, _alpaca_ok, _alpaca2_client, _alpaca2_ok


def _sync_portfolio_from_alpaca():
    """Sincroniza el estado del portafolio USA/Crypto con la cuenta real de Alpaca.

    Usa market_value (precio actual) en lugar de cost_basis para que el circuit
    breaker detecte drawdown real, no solo posiciones al precio de compra.
    """
    from portfolio.state import portfolios

    alpaca, alpaca_ok, _, _ = _get_alpaca()
    if not alpaca_ok or alpaca is None:
        return
    try:
        account   = alpaca.get_account()
        positions = alpaca.get_all_positions()
        real_cash = float(account.cash)

        # Resetear símbolos y valores antes de repoblar desde el broker
        portfolios["usa"]["cash"]           = real_cash
        portfolios["usa"]["open_symbols"]   = set()
        portfolios["usa"]["open_positions"]  = 0
        portfolios["usa"]["positions_value"] = 0.0

        for pos in positions:
            raw_sym      = pos.symbol
            # Usar market_value real (incluye P&L no realizado) para CB correcto
            market_value = abs(float(pos.market_value))
            sym          = raw_sym
            portfolios["usa"]["open_symbols"].add(sym)
            portfolios["usa"]["open_positions"]  = len(portfolios["usa"]["open_symbols"])
            portfolios["usa"]["positions_value"] += market_value

        print(f"✅ Portafolio sincronizado desde Alpaca | Cash: ${real_cash:,.0f} | "
              f"Posiciones: {len(positions)}")
    except Exception as e:
        print(f"⚠️  No se pudo sincronizar desde Alpaca: {e}")


__all__ = ["_get_alpaca", "_sync_portfolio_from_alpaca"]
