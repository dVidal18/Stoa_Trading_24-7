"""
trade_database.py — Base de datos unificada de trades.

Fuentes:
  - logs/performance_history.json  (trades cerrados del agente)
  - logs/trading_audit.jsonl       (enriquecimiento: source, features, regime)

Destino:
  - logs/trade_database.jsonl      (append-only, una línea por trade)

Campos opcionales de excursión (se omiten si no están disponibles):
  mfe_pct  — Maximum Favorable Excursion: máximo profit alcanzado durante el trade
  mae_pct  — Maximum Adverse Excursion:   máximo drawdown intrátrade antes del cierre
             (backtester: calculado vela a vela; live: mfe via high_watermark,
              mae no disponible actualmente → 0.0)
"""

import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

_DIR       = os.path.join(os.path.dirname(__file__), "logs")
_DB_PATH   = os.path.join(_DIR, "trade_database.jsonl")
_AUDIT_PATH = os.path.join(_DIR, "trading_audit.jsonl")
_PERF_PATH  = os.path.join(_DIR, "performance_history.json")


# ─────────────────────────────── helpers ──────────────────────────────────────

def _load_audit_events() -> list:
    if not os.path.exists(_AUDIT_PATH):
        return []
    events = []
    with open(_AUDIT_PATH) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


def _parse_score_data(data_str: str) -> dict:
    """Extrae campos clave del campo 'data' de eventos SCORE."""
    result = {}
    for key in ("score", "threshold", "regime"):
        m = re.search(rf"{key}=([^\s]+)", data_str)
        if m:
            val = m.group(1)
            if key in ("score", "threshold"):
                try:
                    result[key] = int(val.lstrip("+"))
                except ValueError:
                    pass
            else:
                result[key] = val
    return result


def _existing_keys() -> set:
    """Retorna set de (symbol, entry_time) ya registrados para deduplicar."""
    if not os.path.exists(_DB_PATH):
        return set()
    keys = set()
    with open(_DB_PATH) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                t = json.loads(line)
                keys.add((t.get("symbol", ""), t.get("entry_time", "")))
            except json.JSONDecodeError:
                continue
    return keys


# ─────────────────────────────── core API ─────────────────────────────────────

def add_trade(trade: dict) -> None:
    """Append un trade a trade_database.jsonl. Asigna id y weight automáticamente."""
    trade.setdefault("id", str(uuid.uuid4()))
    trade.setdefault("mfe_pct", 0.0)
    trade.setdefault("mae_pct", 0.0)
    trade["weight"] = 1.0 if trade.get("source") == "live" else 0.3
    os.makedirs(_DIR, exist_ok=True)
    with open(_DB_PATH, "a") as f:
        f.write(json.dumps(trade) + "\n")


def load_trades(source: Optional[str] = None,
                symbol: Optional[str] = None,
                regime: Optional[str] = None,
                last_n: Optional[int] = None) -> list:
    """Lee trades con filtros opcionales."""
    if not os.path.exists(_DB_PATH):
        return []
    trades = []
    with open(_DB_PATH) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                t = json.loads(line)
            except json.JSONDecodeError:
                continue
            if source and t.get("source") != source:
                continue
            if symbol and t.get("symbol") != symbol:
                continue
            if regime and t.get("regime") != regime:
                continue
            trades.append(t)
    if last_n:
        return trades[-last_n:]
    return trades


def profit_factor(trades: list) -> float:
    if not trades:
        return 0.0
    winners = sum(t.get("pnl_pct", 0) for t in trades if t.get("outcome") == 1)
    losers  = abs(sum(t.get("pnl_pct", 0) for t in trades if t.get("outcome") == 0))
    if losers == 0:
        return 0.0
    return round(winners / losers, 3)


def win_rate(trades: list) -> float:
    if not trades:
        return 0.0
    return sum(1 for t in trades if t.get("outcome") == 1) / len(trades)


def get_expectancy(symbol: Optional[str] = None) -> dict:
    """
    Calcula la expectancy matemática del sistema.

    Expectancy = (win_rate × avg_win) + ((1 - win_rate) × avg_loss)

    Un valor positivo indica que el sistema es matemáticamente rentable:
    cada trade genera en promedio `expectancy` % de retorno esperado.

    Args:
        symbol: filtrar por símbolo (None = todos los trades)

    Returns:
        {
          "expectancy":     float,   # retorno esperado por trade (en %)
          "avg_win":        float,   # P&L medio de trades ganadores
          "avg_loss":       float,   # P&L medio de trades perdedores (negativo)
          "win_rate":       float,   # fracción de trades ganadores
          "profit_factor":  float,
          "total_trades":   int,
          "is_profitable":  bool,    # expectancy > 0
        }
    """
    trades  = load_trades(symbol=symbol)
    winners = [t for t in trades if t.get("outcome") == 1]
    losers  = [t for t in trades if t.get("outcome") == 0]

    avg_win  = (sum(t.get("pnl_pct", 0.0) for t in winners) / len(winners)) if winners else 0.0
    avg_loss = (sum(t.get("pnl_pct", 0.0) for t in losers)  / len(losers))  if losers  else 0.0
    wr       = len(winners) / len(trades) if trades else 0.0

    expectancy = (wr * avg_win) + ((1 - wr) * avg_loss)

    return {
        "expectancy":    round(expectancy, 4),
        "avg_win":       round(avg_win, 4),
        "avg_loss":      round(avg_loss, 4),
        "win_rate":      round(wr, 3),
        "profit_factor": profit_factor(trades),
        "total_trades":  len(trades),
        "is_profitable": expectancy > 0,
    }


def get_stats(symbol: Optional[str] = None,
              source: Optional[str] = None) -> dict:
    trades = load_trades(source=source, symbol=symbol)
    if not trades:
        return {
            "total": 0, "wins": 0, "losses": 0,
            "win_rate": 0.0, "profit_factor": 0.0,
            "avg_pnl": 0.0, "by_symbol": {}, "by_regime": {},
        }

    wins   = sum(1 for t in trades if t.get("outcome") == 1)
    losses = len(trades) - wins

    by_symbol: dict = {}
    by_regime: dict = {}
    for t in trades:
        sym = t.get("symbol", "?")
        reg = t.get("regime", "?")
        by_symbol.setdefault(sym, []).append(t)
        by_regime.setdefault(reg, []).append(t)

    return {
        "total":         len(trades),
        "wins":          wins,
        "losses":        losses,
        "win_rate":      win_rate(trades),
        "profit_factor": profit_factor(trades),
        "avg_pnl":       sum(t.get("pnl_pct", 0) for t in trades) / len(trades),
        "by_symbol": {
            sym: {
                "total":         len(ts),
                "wins":          sum(1 for t in ts if t.get("outcome") == 1),
                "win_rate":      win_rate(ts),
                "profit_factor": profit_factor(ts),
            }
            for sym, ts in sorted(by_symbol.items())
        },
        "by_regime": {
            reg: {
                "total":    len(ts),
                "win_rate": win_rate(ts),
            }
            for reg, ts in sorted(by_regime.items())
        },
    }


# ─────────────────────────── import from sources ──────────────────────────────

def import_from_audit_log() -> int:
    """
    Importa trades cerrados desde performance_history.json.
    Enriquece con audit log: source (live/simulated), regime, features.
    Retorna el número de trades nuevos importados.
    """
    if not os.path.exists(_PERF_PATH):
        print("  performance_history.json no encontrado — nada que importar")
        return 0

    with open(_PERF_PATH) as f:
        perf = json.load(f)

    audit_events = _load_audit_events()
    existing = _existing_keys()

    # Indexar ORDER_EXECUTED BUY por símbolo → lista ordenada
    buys_by_symbol: dict = {}
    for ev in audit_events:
        if ev.get("event_type") == "ORDER_EXECUTED" and ev.get("action") == "BUY":
            sym = ev.get("symbol", "")
            buys_by_symbol.setdefault(sym, []).append(ev)

    # Indexar SCORE events por símbolo → lista
    scores_by_symbol: dict = {}
    for ev in audit_events:
        if ev.get("event_type") == "SCORE":
            sym = ev.get("label", ev.get("symbol", ""))
            scores_by_symbol.setdefault(sym, []).append(ev)

    imported = 0

    for market, mdata in perf.items():
        history = mdata.get("history", [])
        for h in history:
            symbol     = h.get("symbol", "")
            entry_price = float(h.get("entry", 0))
            exit_price  = float(h.get("exit", 0))
            qty         = float(h.get("qty", 0))
            pnl_pct     = float(h.get("pnl_pct", 0))
            if abs(pnl_pct) > 1:   # escalar si viene en enteros (ej: -134 → -1.34%)
                pnl_pct /= 100
            exit_time   = h.get("time", "")

            # Buscar el BUY ORDER_EXECUTED más cercano en precio
            buy_event = None
            best_diff = float("inf")
            for ev in buys_by_symbol.get(symbol, []):
                diff = abs(ev.get("price", 0) - entry_price)
                if diff < best_diff:
                    best_diff = diff
                    buy_event = ev

            entry_time = buy_event.get("timestamp", "") if buy_event else exit_time
            dedup_key  = (symbol, entry_time)
            if dedup_key in existing:
                continue

            # source: live si order_id no es SIMULATED
            source = "live"
            if buy_event:
                oid = buy_event.get("order_id", "SIMULATED")
                if oid == "SIMULATED" or str(oid).upper() == "SIMULATED":
                    source = "simulated"

            # Enriquecer con SCORE (buscar el más cercano anterior al BUY)
            features: dict = {}
            regime = "UNKNOWN"
            if buy_event:
                buy_ts = buy_event.get("timestamp", "")
                best_score_ev = None
                for ev in scores_by_symbol.get(symbol, []):
                    ev_ts = ev.get("timestamp", "")
                    if ev_ts <= buy_ts:
                        best_score_ev = ev
                if best_score_ev:
                    parsed = _parse_score_data(best_score_ev.get("data", ""))
                    regime = parsed.get("regime", "UNKNOWN")
                    features["score"]     = parsed.get("score", 0)
                    features["threshold"] = parsed.get("threshold", 0)

            pnl_usd = (exit_price - entry_price) * qty
            outcome  = 1 if pnl_pct > 0 else 0

            trade = {
                "id":           str(uuid.uuid4()),
                "source":       source,
                "symbol":       symbol,
                "market":       market,
                "regime":       regime,
                "entry_price":  entry_price,
                "exit_price":   exit_price,
                "entry_time":   entry_time,
                "exit_time":    exit_time,
                "pnl_pct":      pnl_pct,
                "pnl_usd":      round(pnl_usd, 2),
                "outcome":      outcome,
                "exit_reason":  "",        # no disponible en performance_history
                "mode":         "",
                "weight":       1.0 if source == "live" else 0.3,
                "features":     features,
                "mfe_pct":      float(h.get("mfe_pct", 0.0)),
                "mae_pct":      float(h.get("mae_pct", 0.0)),
            }
            add_trade(trade)
            existing.add(dedup_key)
            imported += 1

    return imported


def import_from_backtest(trades: list,
                         symbol: str,
                         market: str = "usa") -> int:
    """
    Importa trades del backtester (simulate_strategy).
    Cada trade debe tener: entry_price, exit_price, entry_time,
    exit_time, pnl_pct, exit_reason, y opcionalmente features dict.
    Retorna el número de trades importados.
    """
    existing = _existing_keys()
    imported = 0

    for t in trades:
        entry_time = str(t.get("entry_time", ""))
        dedup_key  = (symbol, entry_time)
        if dedup_key in existing:
            continue

        entry_price = float(t.get("entry_price", 0))
        exit_price  = float(t.get("exit_price", 0))
        qty         = float(t.get("qty", 1))
        pnl_pct     = float(t.get("pnl_pct", 0))

        # Normalizar a porcentaje: el backtester guarda fracciones (0.015 = 1.5%)
        # mientras que los trades live usan porcentaje directo (1.5 = 1.5%).
        # Si el valor es < 1.0 en valor absoluto, asumimos que es fracción.
        if abs(pnl_pct) < 1.0 and pnl_pct != 0:
            pnl_pct = round(pnl_pct * 100, 4)

        pnl_usd     = (exit_price - entry_price) * qty

        features = t.get("features", {})

        trade = {
            "id":           str(uuid.uuid4()),
            "source":       "simulated",
            "symbol":       symbol,
            "market":       market,
            "regime":       t.get("regime", "UNKNOWN"),
            "entry_price":  entry_price,
            "exit_price":   exit_price,
            "entry_time":   entry_time,
            "exit_time":    str(t.get("exit_time", "")),
            "pnl_pct":      pnl_pct,
            "pnl_usd":      round(pnl_usd, 2),
            "outcome":      1 if pnl_pct > 0 else 0,
            "exit_reason":  t.get("exit_reason", ""),
            "mode":         t.get("mode", ""),
            "weight":       0.3,
            "features":     features,
            "mfe_pct":      float(t.get("mfe_pct", 0.0)),
            "mae_pct":      float(t.get("mae_pct", 0.0)),
        }
        add_trade(trade)
        existing.add(dedup_key)
        imported += 1

    return imported


# ─────────────────────────────── CLI ──────────────────────────────────────────

if __name__ == "__main__":
    n = import_from_audit_log()
    print(f"Importados: {n} trades nuevos")
    s = get_stats()
    print(f"Total en DB: {s['total']}  |  WR: {s['win_rate']:.1%}  |  PF: {s['profit_factor']:.2f}")
    if s["by_symbol"]:
        print("\nPor símbolo:")
        for sym, st in s["by_symbol"].items():
            print(f"  {sym:<14} {st['total']:>3} trades  "
                  f"WR={st['win_rate']:.0%}  PF={st['profit_factor']:.2f}")
