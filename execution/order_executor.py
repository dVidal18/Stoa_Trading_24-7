"""Order execution — submit trades to brokers."""
from __future__ import annotations

import math
from datetime import datetime, timezone as _tz
from broker.alpaca_client import _get_alpaca, OrderSide, TimeInForce, MarketOrderRequest
from broker.ibkr_client import _get_ibkr, IBKR_CONTRACTS
from portfolio.state import portfolios, _save_portfolio_state
from safety import audit_logger

try:
    import telegram_client as tg
except Exception:
    tg = None

# Tiempo mínimo (segundos) entre SELL y BUY del mismo símbolo en el mismo ciclo.
# Previene re-entradas inmediatas tras take-profit/stop-loss en el mismo candle.
POST_SELL_COOLDOWN_SECS = 3600  # 1 hora


def execute_order(market: str, symbol: str, action: str, qty, price: float):
    """Envía la orden al broker o la simula si no está disponible."""
    pf = portfolios[market]

    # ── PROTECCIÓN 1: POST_SELL_COOLDOWN
    # Bloquea re-entrada inmediata en el mismo símbolo tras un SELL (mismo ciclo).
    # Causa raíz del bug AAPL Apr-20: exit_manager ejecuta SELL y en el mismo ciclo
    # run_cycle re-evalúa el símbolo (ya fuera de open_symbols) y dispara BUY.
    if action == "BUY":
        _last_sell = pf.get("last_sell_time", {}).get(symbol)
        if _last_sell:
            try:
                _elapsed_sell = (
                    datetime.now(_tz.utc) -
                    datetime.fromisoformat(_last_sell.replace("Z", "+00:00"))
                ).total_seconds()
                if _elapsed_sell < POST_SELL_COOLDOWN_SECS:
                    audit_logger.log("ORDER_BLOCKED", symbol,
                        f"POST_SELL_COOLDOWN: re-entrada en {symbol} bloqueada "
                        f"({_elapsed_sell:.0f}s < {POST_SELL_COOLDOWN_SECS}s tras SELL)")
                    return
            except Exception:
                pass

    # Registrar tiempo de SELL para activar cooldown en el ciclo siguiente
    if action == "SELL":
        pf.setdefault("last_sell_time", {})[symbol] = datetime.now(_tz.utc).isoformat()
        _save_portfolio_state()

    # ── PROTECCIÓN 2: DUPLICATE_GUARD
    if action == "BUY":
        if symbol in pf.get("open_symbols", []):
            audit_logger.log("ORDER_BLOCKED", symbol,
                f"DUPLICATE_GUARD: {symbol} ya en open_symbols de {market}")
            return

        # ── PROTECCIÓN 2b: BROKER_GUARD (Alpaca)
        if market in ("usa", "crypto"):
            try:
                _al, _ok, _, _ = _get_alpaca()
                if _ok and _al is not None:
                    _CMAP = {"BTC-USD": "BTCUSD", "ETH-USD": "ETHUSD",
                             "SOL-USD": "SOLUSD"}
                    _asym = _CMAP.get(symbol, symbol.replace("-", ""))
                    _pos  = _al.get_open_position(_asym)
                    if _pos:
                        audit_logger.log("ORDER_BLOCKED", symbol,
                            f"BROKER_GUARD: posición existe en Alpaca qty={_pos.qty}")
                        if symbol not in pf["open_symbols"]:
                            pf["open_symbols"].add(symbol)
                        return
            except Exception:
                pass

        # ── PROTECCIÓN 3: COOLDOWN (mínimo 1h entre compras)
        _last = pf.get("last_buy_time", {}).get(symbol)
        if _last:
            try:
                _elapsed = (datetime.now(_tz.utc) -
                            datetime.fromisoformat(
                                _last.replace("Z", "+00:00"))
                            ).total_seconds()
                if _elapsed < 3600:
                    audit_logger.log("ORDER_BLOCKED", symbol,
                        f"COOLDOWN: última compra hace {_elapsed:.0f}s < 3600s")
                    return
            except Exception:
                pass

        pf.setdefault("last_buy_time", {})[symbol] = \
            datetime.now(_tz.utc).isoformat()
        _save_portfolio_state()

    alpaca, alpaca_ok, alpaca2, alpaca2_ok = _get_alpaca()
    ibkr, ibkr_available = _get_ibkr()

    if market in ("usa", "crypto") and alpaca_ok:
        try:
            side = OrderSide.BUY if action == "BUY" else OrderSide.SELL
            tif  = TimeInForce.GTC if market == "crypto" else TimeInForce.DAY

            sell_qty = qty
            if action == "SELL" and alpaca is not None:
                for _sym_fmt in [symbol.replace("-", ""), symbol.replace("-", "/")]:
                    try:
                        pos = alpaca.get_open_position(_sym_fmt)
                        available = math.floor(float(pos.qty_available) * 10_000) / 10_000
                        if available < sell_qty:
                            print(
                                f"    ⚠️  Ajustando qty SELL {symbol}: "
                                f"{sell_qty} → {available:.6f} (disponible en Alpaca)"
                            )
                            sell_qty = available
                        break
                    except Exception:
                        continue

            req  = MarketOrderRequest(
                symbol=symbol.replace("-", ""),
                qty=sell_qty,
                side=side,
                time_in_force=tif,
            )
            order = alpaca.submit_order(req)
            order2_id = ""
            if alpaca2_ok and alpaca2 is not None:
                try:
                    order2    = alpaca2.submit_order(req)
                    order2_id = f"|c2:{order2.id}"
                    print(f"    ✅ EJECUTADO Alpaca C2 [{market.upper()}] {action} {qty}x {symbol}")
                except Exception as e2:
                    print(f"    ⚠️  Cuenta 2 falló (C1 OK): {e2}")
            audit_logger.order_executed(market, symbol, action, qty, price,
                                        str(order.id) + order2_id)
            print(f"    ✅ EJECUTADO Alpaca C1 [{market.upper()}] {action} {qty}x {symbol}")
        except Exception as e:
            audit_logger.error(market, symbol, str(e))
            print(f"    ❌ Error Alpaca: {e}")

    elif market in ("asia", "europe") and ibkr_available and ibkr is not None:
        try:
            exch, curr = IBKR_CONTRACTS.get(symbol, ("SMART", "USD"))
            clean_sym = symbol.split(".")[0] if "." in symbol else symbol
            oid = ibkr.place_market_order(clean_sym, exch, curr, action, qty)
            audit_logger.order_executed(market, symbol, action, qty, price, f"IBKR-{oid}")
            print(f"    ✅ EJECUTADO IBKR [{market.upper()}] {action} {qty}x {symbol} (order {oid})")
        except Exception as e:
            audit_logger.error(market, symbol, str(e))
            print(f"    ❌ Error IBKR: {e}")

    else:
        audit_logger.order_executed(market, symbol, action, qty, price, "SIMULATED")
        print(f"    🔄 SIMULADO [{market.upper()}] {action} {qty}x {symbol} @ ${price:.2f}")


__all__ = ["execute_order"]
