"""Exit management — automatic stop loss, take profit, trailing stops."""
from __future__ import annotations

from datetime import datetime
from config import SCALE_OUT_ENABLED, SCALE_OUT_LEVELS, STRATEGY_PARAMS, MAX_TRADE_DURATION
from portfolio.state import (
    _exits_locks, _extended_positions, _trailing_active_positions,
    _scale_out_state, _save_portfolio_state
)
from performance_tracker import performance_tracker
from safety import audit_logger, circuit_breakers
from volatility_regime import classify_volatility_regime
from scoring import calculate_signal_score
from trade_database import add_trade as _db_add_trade
from analysis.regime import _get_available_qty

try:
    import telegram_client as tg
except Exception:
    tg = None


def _check_and_execute_exits(market: str, pf: dict, data_cache: dict):
    """
    Revisa todas las posiciones abiertas del mercado y ejecuta salidas automáticas
    si se cumplen condiciones de stop loss, take profit o trailing stop.

    Debe llamarse AL INICIO de cada ciclo, antes de evaluar nuevas entradas.
    El lock por mercado evita que _crypto_exit_monitor y main_cycle procesen
    la misma posición simultáneamente y envíen mensajes duplicados.
    """
    lock = _exits_locks.get(market)
    if lock and not lock.acquire(blocking=False):
        return  # otro thread ya está procesando exits para este mercado
    try:
        _check_and_execute_exits_inner(market, pf, data_cache)
    finally:
        if lock:
            lock.release()


def _check_and_execute_exits_inner(market: str, pf: dict, data_cache: dict):
    from broker.alpaca_client import _get_alpaca
    from broker.ibkr_client import _get_ibkr
    from execution.order_executor import execute_order

    for symbol in list(pf["open_symbols"]):
        data = data_cache.get(symbol)
        if not data:
            continue

        entry_info = performance_tracker.get_entry_info(market, symbol)

        if not entry_info:
            # Posición huérfana — intentar recuperar datos desde Alpaca
            if market in ("crypto", "usa"):
                try:
                    alpaca_client, alpaca_ok, _, _ = _get_alpaca()
                    if alpaca_ok and alpaca_client:
                        _ORPHAN_MAP = {"BTC-USD": "BTCUSD",
                                       "ETH-USD": "ETHUSD",
                                       "SOL-USD": "SOLUSD"}
                        alpaca_sym = _ORPHAN_MAP.get(symbol, symbol.replace("-", ""))
                        pos = alpaca_client.get_open_position(alpaca_sym)
                        entry_price = float(pos.avg_entry_price)
                        qty         = float(pos.qty)
                        performance_tracker.record_buy(
                            market, symbol, entry_price, qty
                        )
                        entry_info = performance_tracker.get_entry_info(
                            market, symbol
                        )
                        audit_logger.log("ORPHAN_RECOVERED", symbol,
                            f"entry={entry_price} qty={qty} — "
                            f"recuperado desde Alpaca")
                        try:
                            if tg:
                                tg.send_message(
                                    f"⚠️ Posición huérfana recuperada\n"
                                    f"*{symbol}* [{market.upper()}]\n"
                                    f"Entrada: ${entry_price:,.2f} × {qty}\n"
                                    f"Fuente: Alpaca — sin registro en tracker"
                                )
                        except Exception:
                            pass
                except Exception as e:
                    audit_logger.log("ORPHAN_ERROR", symbol, str(e))

            if not entry_info:
                continue

        current_price = data["price"]
        entry_price   = entry_info["price"]
        qty           = entry_info["qty"]

        performance_tracker.update_watermark(market, symbol, current_price)
        entry_info      = performance_tracker.get_entry_info(market, symbol)
        high_watermark  = entry_info["high_watermark"]

        regime = classify_volatility_regime(data)
        pnl_pct = (current_price - entry_price) / entry_price if entry_price > 0 else 0.0
        entry_mode = entry_info.get("strategy_mode", "SWING")

        sl_price_exit = entry_info.get("sl_price")
        tp_price_exit = entry_info.get("tp_price")
        if sl_price_exit is None or tp_price_exit is None:
            _sp_fb = STRATEGY_PARAMS.get(entry_mode, STRATEGY_PARAMS["SWING"])
            sl_price_exit = entry_price * (1 - _sp_fb["stop_loss_pct"])
            tp_price_exit = entry_price * (1 + _sp_fb["take_profit_pct"])

        should_exit  = False
        exit_reason  = ""
        exit_emoji   = ""

        # — Stop loss
        if current_price <= sl_price_exit:
            should_exit = True
            exit_emoji  = "🛑"
            exit_reason = (
                f"Stop loss ATR: ${current_price:.2f} ≤ ${sl_price_exit:.2f} "
                f"| P&L {pnl_pct:.1%} [{entry_mode}]"
            )

        # — Take profit
        elif current_price >= tp_price_exit:
            should_exit = True
            exit_emoji  = "💰"
            exit_reason = (
                f"Take profit ATR: ${current_price:.2f} ≥ ${tp_price_exit:.2f} "
                f"| P&L {pnl_pct:.1%}"
            )

        # — Scale-out
        if not should_exit and SCALE_OUT_ENABLED and entry_mode in SCALE_OUT_LEVELS:
            so_state = _scale_out_state.get((market, symbol))
            if so_state is None:
                so_state = {"done": [], "qty_remaining": float(entry_info["qty"])}
                _scale_out_state[(market, symbol)] = so_state

            _so_qty: float = float(so_state["qty_remaining"])
            _so_available = _get_available_qty(symbol, _so_qty, market)
            if abs(_so_qty - _so_available) > 0.0001:
                audit_logger.log(
                    "QTY_ADJUSTED", symbol,
                    f"tracker={_so_qty} broker={_so_available:.6f} "
                    f"diff={_so_qty - _so_available:.6f}",
                )
                so_state["qty_remaining"] = _so_available

            for level in SCALE_OUT_LEVELS[entry_mode]:
                level_pct = level["pnl_pct"]
                if level_pct in so_state["done"] or pnl_pct < level_pct:
                    continue

                qty_remaining = so_state["qty_remaining"]
                qty_to_close  = round(qty_remaining * level["close_pct"], 6)
                is_crypto_so  = symbol.endswith("-USD")
                if not is_crypto_so:
                    qty_to_close = int(qty_to_close)
                if (is_crypto_so and qty_to_close < 0.001) or (not is_crypto_so and qty_to_close < 1):
                    continue

                try:
                    execute_order(market, symbol, "SELL", qty_to_close, current_price)
                    so_state["done"].append(level_pct)
                    so_state["qty_remaining"] -= qty_to_close
                    circuit_breakers[market].register_trade()
                    audit_logger.log(
                        "SCALE_OUT", symbol,
                        f"level={level_pct:.0%} qty={qty_to_close} pnl={pnl_pct:.2%} "
                        f"remaining={so_state['qty_remaining']:.6f}",
                    )
                    print(
                        f"  {symbol:12} → SCALE-OUT | "
                        f"nivel={level_pct:.0%} qty={qty_to_close} P&L {pnl_pct:.1%} "
                        f"restante={so_state['qty_remaining']:.4f}"
                    )
                    if tg:
                        tg.send_trade(market, symbol, "SELL", qty_to_close, current_price,
                                      1.0, f"Scale-out {level_pct:.0%}")
                    proceeds_partial = qty_to_close * current_price
                    pf["cash"]            += proceeds_partial
                    pf["positions_value"]  = max(0.0, pf["positions_value"] - proceeds_partial)
                    _save_portfolio_state()
                except Exception as e_so:
                    audit_logger.error(market, symbol, f"Scale-out falló: {e_so}")

        so_final = _scale_out_state.get((market, symbol))
        if so_final is not None:
            qty = so_final["qty_remaining"] if symbol.endswith("-USD") \
                  else int(so_final["qty_remaining"])

        # — Trailing stop
        if not should_exit:
            _sp_ts = STRATEGY_PARAMS.get(entry_mode, STRATEGY_PARAMS["SWING"])
            trailing_activation = _sp_ts.get("trailing_activation", _sp_ts["trailing_stop_activation_pct"])
            if pnl_pct >= trailing_activation:
                atr  = data.get("atr", 0)
                mult = regime["trailing_multiplier"]
                if atr > 0:
                    trailing_distance   = atr * mult
                    trailing_stop_price = high_watermark - trailing_distance
                else:
                    trailing_distance   = high_watermark * _sp_ts["trailing_stop_distance_pct"]
                    trailing_stop_price = high_watermark - trailing_distance

                pos_key_trail = (market, symbol)
                if pos_key_trail not in _trailing_active_positions:
                    _trailing_active_positions.add(pos_key_trail)
                    audit_logger.log(
                        "TRAILING_ACTIVATED", symbol,
                        f"regime={regime['regime']} mult={mult} "
                        f"distance={trailing_distance:.4f} pnl={pnl_pct:.2%}",
                    )
                    try:
                        if tg:
                            tg.send_message(
                                f"📈 Trailing stop activado\n"
                                f"*{symbol}* [{market.upper()}]\n"
                                f"P&L actual: {pnl_pct:.1%}\n"
                                f"Régimen: {regime['regime']}\n"
                                f"Distancia trailing: ${trailing_distance:.4f}"
                            )
                    except Exception:
                        pass

                if current_price <= trailing_stop_price:
                    should_exit = True
                    exit_emoji  = "📉"
                    exit_reason = (
                        f"Trailing stop dinámico: precio ${current_price:.2f} "
                        f"< stop ${trailing_stop_price:.2f} (máx ${high_watermark:.2f})"
                    )
                    audit_logger.log(
                        "TRAILING_HIT", symbol,
                        f"regime={regime['regime']} mult={mult} "
                        f"peak={high_watermark:.4f} stop={trailing_stop_price:.4f} "
                        f"pnl={pnl_pct:.2%}",
                    )

        # — Time stop
        TIME_STOP_MIN_PNL = 0.03
        if not should_exit:
            entry_time_str = entry_info.get("time", "")
            if entry_time_str:
                try:
                    entry_dt   = datetime.fromisoformat(entry_time_str.rstrip("Z"))
                    duration_h = (datetime.utcnow() - entry_dt).total_seconds() / 3600

                    _pos_meta   = pf.get("positions_meta", {}).get(symbol, {})
                    _hours_ovrd = _pos_meta.get("max_hours")
                    if _hours_ovrd is not None:
                        max_hours = _hours_ovrd
                    else:
                        max_hours = regime["recommended_hold_hours"]
                        if symbol.endswith("-USD"):
                            max_hours = MAX_TRADE_DURATION.get("SWING_crypto", max_hours)
                        else:
                            max_hours = MAX_TRADE_DURATION.get("SWING_equity", max_hours)

                    if duration_h >= max_hours:
                        pos_key          = (market, symbol)
                        already_extended = pos_key in _extended_positions

                        if already_extended:
                            if duration_h >= max_hours + 24:
                                should_exit = True
                                exit_emoji  = "⏰"
                                exit_reason = (
                                    f"Time stop definitivo: {duration_h:.0f}h ≥ {max_hours+24:.0f}h "
                                    f"(+24h extensión agotada) [{regime['regime']}] | P&L: {pnl_pct:.1%}"
                                )
                        else:
                            do_extend  = False
                            score_now  = {"total": 0}
                            if pnl_pct >= TIME_STOP_MIN_PNL:
                                score_now = calculate_signal_score(data, symbol=symbol)
                                if score_now["total"] >= 40:
                                    do_extend = True

                            if do_extend:
                                _extended_positions.add(pos_key)
                                audit_logger.log(
                                    "TIME_STOP_EXTENDED", symbol,
                                    f"regime={regime['regime']} extended_to={max_hours+24:.0f}h "
                                    f"score={score_now['total']:+d} pnl={pnl_pct:.2%}",
                                )
                                try:
                                    if tg:
                                        tg.send_message(
                                            f"⏰ Time stop extendido\n"
                                            f"*{symbol}*\n"
                                            f"P&L: {pnl_pct:.1%} — extendiendo 24h más\n"
                                            f"Régimen: {regime.get('regime', 'N/A')}"
                                        )
                                except Exception:
                                    pass
                                print(
                                    f"  {symbol:12} → TIME-EXT  | "
                                    f"regime={regime['regime']} {duration_h:.0f}h ≥ {max_hours}h "
                                    f"| score={score_now['total']:+d} ≥ 40 | P&L {pnl_pct:.1%} → +24h"
                                )
                            elif pnl_pct >= TIME_STOP_MIN_PNL:
                                should_exit = True
                                exit_emoji  = "⏰"
                                exit_reason = (
                                    f"Time stop: {duration_h:.0f}h ≥ máx {max_hours}h "
                                    f"[{regime['regime']}] | P&L: {pnl_pct:.1%} ≥ +3%"
                                )
                            else:
                                print(
                                    f"  {symbol:12} → TIME-WAIT | "
                                    f"{duration_h:.0f}h ≥ {max_hours}h pero P&L {pnl_pct:.1%} "
                                    f"< +3% — esperando SL/TP"
                                )
                except Exception:
                    pass

        if not should_exit:
            continue

        print(f"  {symbol:12} → SELL AUTO | {exit_emoji} {exit_reason}")
        audit_logger.decision(market, symbol, "SELL", exit_reason, 1.0, current_price)

        qty_tracked = qty
        qty = _get_available_qty(symbol, qty_tracked, market)
        if abs(qty_tracked - qty) > 0.0001:
            audit_logger.log(
                "QTY_ADJUSTED", symbol,
                f"tracker={qty_tracked} broker={qty:.6f} "
                f"diff={qty_tracked - qty:.6f}",
            )

        execute_order(market, symbol, "SELL", qty, current_price)
        circuit_breakers[market].register_trade()
        if tg:
            tg.send_trade(market, symbol, "SELL", qty, current_price, 1.0, exit_reason)
        performance_tracker.record_sell(market, symbol, current_price)

        try:
            _pnl_pct = (current_price - entry_price) / entry_price if entry_price > 0 else 0.0
            # Recuperar score y regime de entrada desde positions_meta
            _meta      = pf.get("positions_meta", {}).get(symbol, {})
            _entry_score  = _meta.get("score")
            _entry_regime = _meta.get("regime") or regime.get("regime", "UNKNOWN")
            _db_add_trade({
                "source":      "live",
                "symbol":      symbol,
                "market":      market,
                "regime":      _entry_regime,
                "entry_price": entry_price,
                "exit_price":  current_price,
                "entry_time":  entry_info.get("time", ""),
                "exit_time":   datetime.utcnow().isoformat() + "Z",
                "pnl_pct":     round(_pnl_pct * 100, 4),
                "pnl_usd":     round((current_price - entry_price) * qty, 2),
                "outcome":     1 if _pnl_pct > 0 else 0,
                "exit_reason": exit_reason,
                "mode":        entry_mode,
                "features":    {"score": _entry_score} if _entry_score is not None else {},
                "mfe_pct":     entry_info.get("mfe_pct", 0.0),
                "mae_pct":     entry_info.get("mae_pct", 0.0),
            })
        except Exception as _dbe:
            audit_logger.order_execution_failed(market, symbol, "SELL", qty, current_price,
                                                f"BD falla al guardar: {_dbe}")

        proceeds = qty * current_price
        pf["cash"]            += proceeds
        pf["positions_value"]  = max(0.0, pf["positions_value"] - (qty * entry_price))
        pf["open_positions"]   = max(0, pf["open_positions"] - 1)
        pf["open_symbols"].discard(symbol)
        pf.get("positions_meta", {}).pop(symbol, None)
        _extended_positions.discard((market, symbol))
        _trailing_active_positions.discard((market, symbol))
        _scale_out_state.pop((market, symbol), None)
        _save_portfolio_state()


__all__ = ["_check_and_execute_exits"]
