"""
audit_positions.py — Verificación de solo lectura de posiciones en broker.
Lee posiciones desde IBKR y Alpaca, compara contra tracker local.
NO ejecuta órdenes. Solo lectura.

Uso: python3 audit_positions.py
"""
import threading
import time
import sys
import os

# ── Config ──────────────────────────────────────────────────────────────────
SYMBOLS_TO_CHECK = {
    "SAN.MC":  {"market": "europe", "broker": "ibkr",   "ibkr_symbol": "SAN",    "ibkr_exchange": "BM"},
    "ASML.AS": {"market": "europe", "broker": "ibkr",   "ibkr_symbol": "ASML",   "ibkr_exchange": "AEB"},
    "1299.HK": {"market": "asia",   "broker": "ibkr",   "ibkr_symbol": "1299",   "ibkr_exchange": "SEHK"},
    "2330.TW": {"market": "asia",   "broker": "ibkr",   "ibkr_symbol": "2330",   "ibkr_exchange": "TSEM"},
    "ETH-USD": {"market": "crypto", "broker": "alpaca", "alpaca_symbol": "ETHUSD"},
}

TRACKER_OPEN = {
    "SAN.MC":  {"price": 10.532, "qty": 1898,         "entry_time": "2026-04-08T14:00:10Z"},
    "ASML.AS": {"price": 1228.60, "qty": 5.0,         "entry_time": "2026-04-10T07:10:59Z"},
    "1299.HK": {"price": 90.65,  "qty": 220,          "entry_time": "2026-04-08T02:11:13Z"},
    "2330.TW": {"price": 1950.0, "qty": 10,           "entry_time": "2026-04-09T00:11:00Z"},
    "ETH-USD": {"price": 2256.22, "qty": 0.000008916, "entry_time": "2026-04-08T23:10:32Z"},
}

PORTFOLIO_STATE_OPEN = {"ASML.AS", "2330.TW"}  # símbolos en portfolio_state.json

# ── Colores ANSI ─────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


# ── IBKR: obtener todas las posiciones ───────────────────────────────────────
def get_ibkr_positions(host="127.0.0.1", port=7497, client_id=99, timeout=12.0):
    """Conecta a IBKR TWS y obtiene posiciones. Client ID 99 = solo auditoría."""
    try:
        from ibapi.client import EClient
        from ibapi.wrapper import EWrapper
    except ImportError:
        return None, "ibapi no instalado"

    positions = []
    ready_event    = threading.Event()
    position_event = threading.Event()
    conflict_flag  = [False]

    class AuditWrapper(EWrapper, EClient):
        def __init__(self):
            EWrapper.__init__(self)
            EClient.__init__(self, self)

        def nextValidId(self, orderId):
            ready_event.set()

        def error(self, reqId, errorCode, errorString, advancedOrderReject=""):
            if errorCode == 326:
                conflict_flag[0] = True
            # Solo imprimir errores críticos
            if errorCode not in {1100,1101,1102,2100,2103,2104,2105,2106,2107,2108,2157,2158,504}:
                print(f"  IBKR [{errorCode}]: {errorString}")

        def position(self, account, contract, position, avgCost):
            if position != 0:
                positions.append({
                    "symbol":   contract.symbol,
                    "exchange": contract.exchange,
                    "currency": contract.currency,
                    "qty":      position,
                    "avg_cost": avgCost,
                })

        def positionEnd(self):
            position_event.set()

    app = AuditWrapper()
    try:
        app.connect(host, port, clientId=client_id)
        t = threading.Thread(target=app.run, daemon=True)
        t.start()

        if not ready_event.wait(timeout=8.0):
            app.disconnect()
            return None, "Timeout conectando a IBKR TWS (¿está TWS abierto?)"

        if conflict_flag[0]:
            app.disconnect()
            return None, f"Client ID {client_id} ya en uso — intenta con otro"

        app.reqPositions()
        position_event.wait(timeout=timeout)
        app.cancelPositions()
        time.sleep(0.5)
        app.disconnect()
        return positions, None

    except ConnectionRefusedError:
        return None, "Conexión rechazada — TWS/Gateway no está corriendo en 127.0.0.1:7497"
    except Exception as e:
        return None, str(e)


# ── Alpaca: obtener posición específica ──────────────────────────────────────
def get_alpaca_positions():
    """Obtiene todas las posiciones abiertas en Alpaca Paper."""
    try:
        from alpaca.trading.client import TradingClient
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
        api_key = os.getenv("ALPACA_API_KEY", "")
        secret  = os.getenv("ALPACA_SECRET_KEY", "")
        if not api_key or not secret:
            return None, "ALPACA_API_KEY / ALPACA_SECRET_KEY no configuradas en .env"
        client = TradingClient(api_key, secret, paper=True)
        positions = client.get_all_positions()
        return [
            {
                "symbol":      p.symbol,
                "qty":         float(p.qty),
                "avg_cost":    float(p.avg_entry_price),
                "market_value": float(p.market_value),
                "unrealized_pl": float(p.unrealized_pl),
            }
            for p in positions
        ], None
    except Exception as e:
        return None, str(e)


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    print(f"\n{BOLD}{'='*65}{RESET}")
    print(f"{BOLD}  STOA AUDIT — Verificación de Posiciones (Solo Lectura){RESET}")
    print(f"  Fecha: 2026-04-10  |  Broker: IBKR Paper + Alpaca Paper")
    print(f"{'='*65}{RESET}\n")

    # 1. Conectar brokers
    print("📡 Conectando a IBKR (client_id=99, puerto 7497)...")
    ibkr_positions, ibkr_error = get_ibkr_positions()

    print("📡 Conectando a Alpaca Paper...")
    alpaca_positions, alpaca_error = get_alpaca_positions()

    # Indexar por símbolo para búsqueda rápida
    ibkr_by_sym = {}
    if ibkr_positions:
        for p in ibkr_positions:
            ibkr_by_sym[p["symbol"]] = p

    alpaca_by_sym = {}
    if alpaca_positions:
        for p in alpaca_positions:
            alpaca_by_sym[p["symbol"]] = p

    print()
    print(f"{BOLD}{'─'*65}{RESET}")
    print(f"{BOLD}  TABLA DE VERIFICACIÓN{RESET}")
    print(f"{'─'*65}{RESET}")
    print(f"{'Símbolo':<12} {'Tracker':<10} {'PortfolioState':<16} {'Broker':<26} {'Estado'}")
    print(f"{'─'*65}{RESET}")

    results = {}

    for sym, cfg in SYMBOLS_TO_CHECK.items():
        tracker_info  = TRACKER_OPEN.get(sym)
        in_portfolio  = sym in PORTFOLIO_STATE_OPEN

        if cfg["broker"] == "ibkr":
            if ibkr_error:
                broker_status = f"⚠️  {ibkr_error[:35]}"
                broker_open   = None
                broker_detail = {}
            else:
                ibkr_sym = cfg["ibkr_symbol"]
                pos = ibkr_by_sym.get(ibkr_sym)
                if pos and abs(pos["qty"]) > 0:
                    broker_open   = True
                    broker_detail = pos
                    broker_status = f"✅ qty={pos['qty']} cost={pos['avg_cost']:.2f}"
                else:
                    broker_open   = False
                    broker_detail = {}
                    broker_status = "❌ Sin posición"

        else:  # alpaca
            if alpaca_error:
                broker_status = f"⚠️  {alpaca_error[:35]}"
                broker_open   = None
                broker_detail = {}
            else:
                alpaca_sym = cfg.get("alpaca_symbol", sym.replace("-",""))
                pos = alpaca_by_sym.get(alpaca_sym)
                if pos and abs(pos["qty"]) > 0.0001:
                    broker_open   = True
                    broker_detail = pos
                    broker_status = f"✅ qty={pos['qty']:.4f} pnl=${pos['unrealized_pl']:.2f}"
                else:
                    broker_open   = False
                    broker_detail = {}
                    broker_status = "❌ Sin posición"

        tracker_str  = "ABIERTA" if tracker_info else "cerrada"
        portfolio_str = "ABIERTA" if in_portfolio else "cerrada"

        if broker_open is True and in_portfolio:
            estado = f"{GREEN}OK — Sincronizado{RESET}"
        elif broker_open is True and not in_portfolio:
            estado = f"{YELLOW}⚠️  Broker open / portfolio cerrado{RESET}"
        elif broker_open is False and in_portfolio:
            estado = f"{RED}❌ Broker cerrado / portfolio open{RESET}"
        elif broker_open is False and not in_portfolio:
            # Tracker dice open, pero broker+portfolio dicen no
            estado = f"{YELLOW}⚠️  Solo en tracker — mover a closed{RESET}"
        else:
            estado = f"{YELLOW}⚠️  Conexión fallida — sin verificar{RESET}"

        print(f"{sym:<12} {tracker_str:<10} {portfolio_str:<16} {broker_status:<26}  {estado}")
        results[sym] = {
            "broker_open": broker_open,
            "in_portfolio": in_portfolio,
            "tracker_entry": tracker_info,
            "broker_detail": broker_detail,
        }

    print(f"{'─'*65}{RESET}\n")

    # ── Recomendaciones por símbolo ───────────────────────────────────────────
    print(f"{BOLD}  ACCIONES RECOMENDADAS{RESET}")
    print(f"{'─'*65}{RESET}")

    for sym, r in results.items():
        t = r["tracker_entry"]
        bd = r.get("broker_detail", {})
        print(f"\n  {BOLD}{sym}{RESET}")

        if r["broker_open"] is None:
            print(f"    ⚠️  No se pudo conectar al broker — revisar conexión")
            print(f"    → Acción: Debug manual. Verificar TWS/Alpaca antes de operar.")

        elif r["broker_open"] and r["in_portfolio"]:
            print(f"    ✅ Posición confirmada en broker y portfolio.")
            qty_broker = bd.get("qty", "?")
            qty_tracker = t["qty"] if t else "?"
            if str(qty_broker) != str(qty_tracker):
                print(f"    ⚠️  Qty divergente: broker={qty_broker} vs tracker={qty_tracker}")
                print(f"    → Actualizar qty en performance_history.json si difieren significativamente")
            else:
                print(f"    → Sin acción requerida.")

        elif r["broker_open"] and not r["in_portfolio"]:
            print(f"    ⚠️  Broker tiene la posición pero portfolio_state no la refleja.")
            print(f"    → Acción: Agregar {sym} a portfolio_state.json[open_symbols] y recalcular positions_value.")

        elif not r["broker_open"] and r["in_portfolio"]:
            print(f"    ❌ Broker YA CERRÓ la posición pero portfolio_state la marca como abierta.")
            print(f"    → Acción urgente: Cerrar {sym} en portfolio_state.json y en performance_tracker.")
            if t:
                print(f"    → Entry en tracker: price={t['price']}, qty={t['qty']}, time={t['entry_time']}")
            print(f"    → Buscar exit en trading_audit.jsonl: grep '{sym}' logs/trading_audit.jsonl | tail -5")

        elif not r["broker_open"] and not r["in_portfolio"]:
            print(f"    ⚠️  Broker cerrado, portfolio cerrado, pero performance_tracker tiene posición fantasma.")
            if t:
                print(f"    → Entry fantasma: price={t['price']}, qty={t['qty']}, time={t['entry_time']}")
                if t["qty"] < 0.001:
                    print(f"    → qty={t['qty']} es polvo residual (dust). Seguro eliminarlo del tracker.")
            print(f"    → Acción: Llamar performance_tracker.record_sell(market, '{sym}', exit_price)")
            print(f"    → O editar manualmente performance_history.json: mover de 'open' a 'history'.")

    print(f"\n{'─'*65}")

    # ── Comando usado para auditoría ─────────────────────────────────────────
    print(f"\n{BOLD}  COMANDO USADO PARA CONECTAR AL BROKER{RESET}")
    print(f"{'─'*65}")
    print(f"  IBKR:   app.connect('127.0.0.1', 7497, clientId=99)")
    print(f"          app.reqPositions()  # solo lectura, cancelPositions() al terminar")
    print(f"  Alpaca: TradingClient(api_key, secret, paper=True).get_all_positions()")
    print(f"{'─'*65}\n")


if __name__ == "__main__":
    main()
