"""IBKR broker client — lazy initialization with TWS."""
from __future__ import annotations

import threading
from config import IBKR_CLIENT_ID, IBKR_HOST, IBKR_PORT

# ── IBKR (opcional) ───────────────────────────────────────────────────────────
try:
    from ibapi.client import EClient
    from ibapi.common import OrderId
    from ibapi.contract import Contract
    from ibapi.order import Order
    from ibapi.wrapper import EWrapper

    class IBKRApp(EWrapper, EClient):
        """Cliente mínimo IBKR para enviar órdenes de mercado."""

        def __init__(self):
            EWrapper.__init__(self)
            EClient.__init__(self, self)
            self._order_lock:        threading.Lock  = threading.Lock()
            self._ready:             threading.Event = threading.Event()
            self.next_order_id:      int             = 0
            self._client_id_conflict: bool           = False
            self._positions_data:    list            = []
            self._positions_event:   threading.Event = threading.Event()
            self._account_summary:   dict            = {}
            self._account_event:     threading.Event = threading.Event()

        @property
        def connected(self) -> bool:
            return self._ready.is_set()

        def nextValidId(self, orderId: OrderId):
            with self._order_lock:
                self.next_order_id = orderId
            self._ready.set()

        def error(self, reqId, errorCode, errorString, advancedOrderReject=""):
            # Ignorar: informativos de conexión, market data farms y reconexiones
            SUPPRESS = {1100, 1101, 1102, 2100, 2103, 2104, 2105, 2106, 2107, 2108, 2157, 2158}
            if errorCode == 326:
                self._client_id_conflict = True
            if errorCode not in SUPPRESS:
                print(f"    ⚠️  IBKR error {errorCode}: {errorString}")
                # Loguear rechazos de orden en el audit log
                if errorCode in (201, 202, 203):
                    try:
                        from safety import audit_logger
                        audit_logger.error("ibkr", f"reqId={reqId}", f"{errorCode}: {errorString}")
                    except Exception:
                        pass

        # ── Callbacks para sync de posiciones ──────────────────────────────────

        def position(self, account, contract, position, avgCost):
            if position != 0:
                self._positions_data.append({
                    "symbol":   contract.symbol,
                    "exchange": contract.exchange,
                    "currency": contract.currency,
                    "qty":      position,
                    "avg_cost": avgCost,
                })

        def positionEnd(self):
            self._positions_event.set()

        def accountSummary(self, reqId, account, tag, value, currency):
            self._account_summary[tag] = value

        def accountSummaryEnd(self, reqId):
            self._account_event.set()

        def get_positions(self, timeout: float = 10.0) -> list:
            self._positions_data  = []
            self._positions_event = threading.Event()
            self.reqPositions()
            self._positions_event.wait(timeout=timeout)
            self.cancelPositions()
            return list(self._positions_data)

        def get_net_liquidation(self, timeout: float = 10.0) -> float:
            self._account_summary = {}
            self._account_event   = threading.Event()
            self.reqAccountSummary(9001, "All", "NetLiquidation")
            self._account_event.wait(timeout=timeout)
            self.cancelAccountSummary(9001)
            try:
                return float(self._account_summary.get("NetLiquidation", 0))
            except (TypeError, ValueError):
                return 0.0

        # ── Colocación de órdenes ───────────────────────────────────────────────

        def place_market_order(self, symbol: str, exchange: str, currency: str,
                               action: str, qty: int) -> str:
            contract            = Contract()
            contract.symbol     = symbol
            contract.secType    = "STK"
            contract.exchange   = exchange
            contract.currency   = currency

            order               = Order()
            order.action        = action
            order.orderType     = "MKT"
            order.totalQuantity = qty

            with self._order_lock:
                oid                = self.next_order_id
                self.next_order_id += 1
            self.placeOrder(oid, contract, order)
            return str(oid)

    def _connect_ibkr() -> "IBKRApp | None":
        for attempt in range(5):
            client_id = IBKR_CLIENT_ID + attempt
            app = IBKRApp()
            try:
                app.connect(IBKR_HOST, IBKR_PORT, clientId=client_id)
                t = threading.Thread(target=app.run, daemon=True)
                t.start()
                if app._ready.wait(timeout=5.0):
                    return app
                # Si el timeout se debió a client_id en uso, reintentar
                if app._client_id_conflict:
                    try:
                        app.disconnect()
                    except Exception:
                        pass
                    continue
            except Exception as e:
                print(f"⚠️  IBKR conexión fallida: {e}")
                break
        return None

    pass  # IBKRApp y _connect_ibkr() definidos arriba — conexión lazy en _get_ibkr()

except ImportError:
    pass  # ibapi no instalado — _connect_ibkr no existirá, detectado en _get_ibkr()

# ── IBKR_CONTRACTS — sin dependencia de ibapi, siempre disponible ──────────────
IBKR_CONTRACTS = {
    # Asia
    "7203.T":    ("TSE",   "JPY"),
    "9984.T":    ("TSE",   "JPY"),
    "6758.T":    ("TSE",   "JPY"),
    "0700.HK":   ("SEHK",  "HKD"),
    "1299.HK":   ("SEHK",  "HKD"),
    "D05.SI":    ("SGX",   "SGD"),
    "005930.KS": ("KSE",   "KRW"),
    # Europa
    "SIE.DE":    ("XETRA", "EUR"),
    "SAP.DE":    ("XETRA", "EUR"),
    "VOW3.DE":   ("XETRA", "EUR"),
    "ASML.AS":   ("AEB",   "EUR"),
    "BP.L":      ("LSE",   "GBP"),
    "HSBA.L":    ("LSE",   "GBP"),
    "SHEL.L":    ("LSE",   "GBP"),
}

_ibkr_client    = None
_ibkr_available = False
_ibkr_init_done = False


def _get_ibkr():
    """Inicializa IBKR de forma lazy. Retorna (client, available).

    La primera llamada intenta conectar a TWS (hasta 25 s de timeout).
    Las siguientes devuelven el resultado cacheado al instante.
    Seguro de importar: no hay conexiones de red al cargar el módulo.
    """
    global _ibkr_client, _ibkr_available, _ibkr_init_done
    if _ibkr_init_done:
        return _ibkr_client, _ibkr_available
    _ibkr_init_done = True
    try:
        _ibkr_client    = _connect_ibkr()   # NameError si ibapi no instalado
        _ibkr_available = _ibkr_client is not None
        if _ibkr_available:
            print("✅ IBKR conectado — Asia/Europa operarán en paper TWS")
        else:
            print("⚠️  IBKR sin conexión — Asia/Europa en modo simulado.")
    except NameError:
        print("⚠️  ibapi no instalado — Asia/Europa en modo simulado.")
    except Exception as e:
        print(f"⚠️  IBKR no disponible: {e} — Asia/Europa en modo simulado.")
    return _ibkr_client, _ibkr_available


def _sync_portfolio_from_ibkr():
    """Sincroniza posiciones de Asia/Europa desde IBKR TWS (paper).

    Evita re-comprar símbolos ya abiertos si el proceso se reinicia.
    Usa net liquidation para que el circuit breaker detecte drawdown real.

    Nota: Si IBKR tarda en responder (timeout), se salta la sincronización
    para evitar bloqueos al arrancar. Las posiciones se restauran desde archivo.
    """
    from portfolio.state import portfolios

    ibkr, ibkr_available = _get_ibkr()
    if not ibkr_available or ibkr is None:
        return

    try:
        # Resetear antes de repoblar
        for market in ("asia", "europe"):
            portfolios[market]["open_symbols"]   = set()
            portfolios[market]["open_positions"]  = 0
            portfolios[market]["positions_value"] = 0.0

        # Mapa inverso: (clean_symbol, exchange) → símbolo interno
        ibkr_reverse = {}
        for sym, (exch, curr) in IBKR_CONTRACTS.items():
            clean = sym.split(".")[0] if "." in sym else sym
            ibkr_reverse[(clean, exch)] = sym

        # Get positions with short timeout (5s) to avoid blocking startup
        positions = ibkr.get_positions(timeout=5.0)
        net_liq = 0.0

        if positions:
            for pos in positions:
                if pos["qty"] == 0:
                    continue
                clean = pos["symbol"]
                exch  = pos["exchange"]
                curr  = pos["currency"]
                # Determinar mercado por moneda
                if curr in ("HKD", "JPY", "SGD", "KRW"):
                    market = "asia"
                elif curr in ("EUR", "GBP"):
                    market = "europe"
                else:
                    continue

                # Reconstruir símbolo interno
                sym = ibkr_reverse.get((clean, exch)) or ibkr_reverse.get((clean, "SMART"))
                if sym is None:
                    # Fallback: buscar por clean symbol sin importar exchange
                    for (c, _), s in ibkr_reverse.items():
                        if c == clean:
                            sym = s
                            break
                if sym is None:
                    continue

                market_value = abs(pos["qty"] * pos["avg_cost"])
                portfolios[market]["open_symbols"].add(sym)
                portfolios[market]["open_positions"]  = len(portfolios[market]["open_symbols"])
                portfolios[market]["positions_value"] += market_value

            # Net liquidation de IBKR para ajustar cash de Asia/Europa
            net_liq = ibkr.get_net_liquidation(timeout=5.0)
            if net_liq > 0:
                total_positions = sum(portfolios[m]["positions_value"] for m in ("asia", "europe"))
                estimated_cash  = max(0.0, net_liq - total_positions)
                for market in ("asia", "europe"):
                    portfolios[market]["cash"] = estimated_cash / 2

        pos_count = sum(portfolios[m]["open_positions"] for m in ("asia", "europe"))
        status = f"NetLiq: ${net_liq:,.0f}" if net_liq > 0 else "(no data)"
        print(f"✅ Portafolio sincronizado desde IBKR | {status} | "
              f"Posiciones: {pos_count}")
    except Exception as e:
        print(f"⚠️  No se pudo sincronizar IBKR: {e}")


__all__ = ["_get_ibkr", "_sync_portfolio_from_ibkr", "IBKR_CONTRACTS"]
