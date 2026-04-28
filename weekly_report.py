"""
weekly_report.py — Reporte semanal de performance de STOA Trading.

Genera métricas de la semana y acumuladas, evalúa criterios del sistema,
y envía el reporte por Telegram (lunes 8:00 UTC vía APScheduler).

La decisión de pasar a live trading es SIEMPRE del usuario.
Este módulo NUNCA sugiere ni toma esa decisión.

Uso:
    python3 weekly_report.py                     # genera + envía Telegram
    python3 weekly_report.py --no-telegram       # genera sin enviar
    python3 weekly_report.py --check-performance # solo ver criterios
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

try:
    from telegram_client import send_message as tg_send
    _TG_AVAILABLE = True
except Exception:
    _TG_AVAILABLE = False

from config import INITIAL_CAPITAL, RISK_RULES

try:
    from trade_database import (
        load_trades    as db_load_trades,
        get_stats      as db_get_stats,
    )
    _TRADEDB_AVAILABLE = True
except Exception:
    _TRADEDB_AVAILABLE = False

# ── Rutas ──────────────────────────────────────────────────────────────────────

AUDIT_LOG   = Path(__file__).parent / "logs" / "trading_audit.jsonl"
REPORTS_DIR = Path(__file__).parent / "logs" / "weekly_reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# ── Criterios de evaluación ────────────────────────────────────────────────────

PERFORMANCE_CRITERIA = {
    "min_trades":        50,
    "min_win_rate":      0.55,
    "min_profit_factor": 1.5,
    "max_drawdown":      0.10,
    "min_weeks":         4,
}

# ── Capital base (excluye forex — nunca activo) ────────────────────────────────

_CAPITAL_TOTAL = sum(v for k, v in INITIAL_CAPITAL.items() if k != "forex")


# ── Helpers de trade_database ──────────────────────────────────────────────────

def _max_dd_from_db(trades: list) -> float:
    """Max drawdown sobre trades de trade_database (pnl_pct en puntos porcentuales).
    Se parte de una base de 100 para evitar división por cero cuando el primer
    trade es una pérdida (peak=0 inicial daría dd=inf)."""
    if not trades:
        return 0.0
    base   = 100.0
    equity = base
    peak   = base
    max_dd = 0.0
    for t in trades:
        equity += t.get("pnl_pct", 0)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
    return max_dd


def _expectancy_from_db(trades: list) -> dict:
    """Calcula expectancy directamente desde lista de trades de trade_database."""
    if not trades:
        return {
            "expectancy": 0.0, "avg_win": 0.0, "avg_loss": 0.0,
            "win_rate": 0.0, "profit_factor": 0.0,
            "total_trades": 0, "is_profitable": False,
        }
    winners = [t for t in trades if t.get("outcome") == 1]
    losers  = [t for t in trades if t.get("outcome") == 0]
    wr       = len(winners) / len(trades)
    avg_win  = (sum(t.get("pnl_pct", 0) for t in winners) / len(winners)) if winners else 0.0
    avg_loss = (sum(t.get("pnl_pct", 0) for t in losers)  / len(losers))  if losers  else 0.0
    exp      = wr * avg_win + (1 - wr) * avg_loss
    gains    = sum(t.get("pnl_pct", 0) for t in winners)
    losses   = abs(sum(t.get("pnl_pct", 0) for t in losers))
    pf       = round(gains / losses, 3) if losses > 0 else 0.0
    return {
        "expectancy":    round(exp, 4),
        "avg_win":       round(avg_win, 4),
        "avg_loss":      round(avg_loss, 4),
        "win_rate":      round(wr, 3),
        "profit_factor": pf,
        "total_trades":  len(trades),
        "is_profitable": exp > 0,
    }


# ── Carga de trades (audit log — para sección semanal) ─────────────────────────

def load_trades(days: int = 7) -> list:
    """Lee trading_audit.jsonl y retorna ORDER_EXECUTED de los últimos `days` días."""
    if not AUDIT_LOG.exists():
        return []
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=days)
    trades = []
    with open(AUDIT_LOG, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("event_type") != "ORDER_EXECUTED":
                continue
            try:
                ts = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            if ts < cutoff:
                continue
            trades.append({
                "timestamp": ts,
                "market":    entry.get("market", "unknown"),
                "symbol":    entry.get("symbol", ""),
                "action":    entry.get("action", ""),
                "qty":       float(entry.get("qty", 0)),
                "price":     float(entry.get("price", 0)),
                "value_usd": float(entry.get("value_usd", 0)),
            })
    trades.sort(key=lambda t: t["timestamp"])
    return trades


def load_all_trades() -> list:
    """Lee todos los ORDER_EXECUTED del audit log sin filtro de fecha."""
    if not AUDIT_LOG.exists():
        return []
    trades = []
    with open(AUDIT_LOG, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("event_type") != "ORDER_EXECUTED":
                continue
            try:
                ts = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            trades.append({
                "timestamp": ts,
                "market":    entry.get("market", "unknown"),
                "symbol":    entry.get("symbol", ""),
                "action":    entry.get("action", ""),
                "qty":       float(entry.get("qty", 0)),
                "price":     float(entry.get("price", 0)),
                "value_usd": float(entry.get("value_usd", 0)),
            })
    trades.sort(key=lambda t: t["timestamp"])
    return trades


# ── Métricas (audit log — para sección semanal) ────────────────────────────────

def _empty_metrics() -> dict:
    return {
        "total_trades":  0,
        "winners":       0,
        "losers":        0,
        "win_rate":      0.0,
        "avg_win_pct":   0.0,
        "avg_loss_pct":  0.0,
        "profit_factor": 0.0,
        "total_pnl_usd": 0.0,
        "total_pnl_pct": 0.0,
        "best_trade":    None,
        "worst_trade":   None,
        "by_market":     {},
        "by_symbol":     {},
        "max_drawdown":  0.0,
    }


def calculate_metrics(trades: list) -> dict:
    """
    Empareja BUY→SELL por símbolo (FIFO) para calcular P&L por trade.
    Retorna métricas agregadas globales, por mercado y por símbolo.
    """
    if not trades:
        return _empty_metrics()

    buy_queues = defaultdict(list)
    completed  = []

    for t in trades:
        key = (t["market"], t["symbol"])
        if t["action"] == "BUY":
            buy_queues[key].append({
                "price":     t["price"],
                "qty":       t["qty"],
                "remaining": t["qty"],
                "market":    t["market"],
                "symbol":    t["symbol"],
            })
        elif t["action"] == "SELL":
            sell_qty   = t["qty"]
            sell_price = t["price"]
            while sell_qty > 1e-9 and buy_queues[key]:
                buy     = buy_queues[key][0]
                matched = min(sell_qty, buy["remaining"])
                pnl_pct = (sell_price - buy["price"]) / buy["price"] if buy["price"] > 0 else 0.0
                pnl_usd = (sell_price - buy["price"]) * matched
                completed.append({
                    "market":     t["market"],
                    "symbol":     t["symbol"],
                    "buy_price":  buy["price"],
                    "sell_price": sell_price,
                    "qty":        matched,
                    "pnl_pct":    pnl_pct,
                    "pnl_usd":    pnl_usd,
                    "winner":     pnl_pct > 0,
                })
                buy["remaining"] -= matched
                sell_qty         -= matched
                if buy["remaining"] <= 1e-9:
                    buy_queues[key].pop(0)

    if not completed:
        return _empty_metrics()

    winners = [c for c in completed if c["winner"]]
    losers  = [c for c in completed if not c["winner"]]

    total_gain    = sum(c["pnl_usd"] for c in winners)
    total_loss    = abs(sum(c["pnl_usd"] for c in losers))
    profit_factor = (total_gain / total_loss) if total_loss > 0 else float("inf")

    equity, peak, max_dd = float(_CAPITAL_TOTAL), float(_CAPITAL_TOTAL), 0.0
    for c in completed:
        equity += c["pnl_usd"]
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    by_market_raw = defaultdict(list)
    for c in completed:
        by_market_raw[c["market"]].append(c)
    by_market = {}
    for mkt, mc in by_market_raw.items():
        mwin = [x for x in mc if x["winner"]]
        by_market[mkt] = {
            "trades":        len(mc),
            "win_rate":      len(mwin) / len(mc),
            "total_pnl_usd": sum(x["pnl_usd"] for x in mc),
        }

    by_symbol_raw = defaultdict(list)
    for c in completed:
        by_symbol_raw[c["symbol"]].append(c)
    by_symbol = {}
    for sym, sc in by_symbol_raw.items():
        swin = [x for x in sc if x["winner"]]
        by_symbol[sym] = {
            "trades":        len(sc),
            "win_rate":      len(swin) / len(sc),
            "total_pnl_usd": sum(x["pnl_usd"] for x in sc),
            "avg_pnl_usd":   sum(x["pnl_usd"] for x in sc) / len(sc),
        }

    best  = max(completed, key=lambda c: c["pnl_pct"])
    worst = min(completed, key=lambda c: c["pnl_pct"])
    total_pnl_usd = sum(c["pnl_usd"] for c in completed)

    return {
        "total_trades":  len(completed),
        "winners":       len(winners),
        "losers":        len(losers),
        "win_rate":      len(winners) / len(completed),
        "avg_win_pct":   sum(c["pnl_pct"] for c in winners) / len(winners) if winners else 0.0,
        "avg_loss_pct":  sum(c["pnl_pct"] for c in losers)  / len(losers)  if losers  else 0.0,
        "profit_factor": profit_factor,
        "total_pnl_usd": total_pnl_usd,
        "total_pnl_pct": total_pnl_usd / _CAPITAL_TOTAL if _CAPITAL_TOTAL > 0 else 0.0,
        "best_trade":    {"symbol": best["symbol"],  "pnl_pct": best["pnl_pct"],  "pnl_usd": best["pnl_usd"]},
        "worst_trade":   {"symbol": worst["symbol"], "pnl_pct": worst["pnl_pct"], "pnl_usd": worst["pnl_usd"]},
        "by_market":     by_market,
        "by_symbol":     by_symbol,
        "max_drawdown":  max_dd,
    }


# ── Evaluación de criterios ────────────────────────────────────────────────────

def _count_weeks_of_data() -> int:
    """Cuenta cuántas semanas completas hay en el audit log."""
    if not AUDIT_LOG.exists():
        return 0
    first_ts = None
    with open(AUDIT_LOG, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                ts    = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
                first_ts = ts
                break
            except Exception:
                continue
    if not first_ts:
        return 0
    delta = datetime.now(tz=timezone.utc) - first_ts
    return max(0, delta.days // 7)


def evaluate_performance(stats_live: dict, max_dd_live: float = 0.0) -> dict:
    """
    Evalúa el estado del sistema contra PERFORMANCE_CRITERIA.
    Usa ÚNICAMENTE trades live (no sintéticos) para los criterios.
    NO toma ni sugiere ninguna decisión — solo reporta números.
    La decisión de pasar a live trading es siempre del usuario.
    """
    weeks = _count_weeks_of_data()
    c     = PERFORMANCE_CRITERIA

    pf_actual = float(stats_live.get("profit_factor", 0.0))
    if pf_actual == float("inf"):
        pf_actual = 99.0

    total_live = stats_live.get("total", 0)
    wr_live    = float(stats_live.get("win_rate", 0.0))

    criteria = {
        "min_trades": {
            "required": c["min_trades"],
            "actual":   total_live,
            "pass":     total_live >= c["min_trades"],
        },
        "min_win_rate": {
            "required": c["min_win_rate"],
            "actual":   round(wr_live, 4),
            "pass":     wr_live >= c["min_win_rate"],
        },
        "min_profit_factor": {
            "required": c["min_profit_factor"],
            "actual":   round(pf_actual, 2),
            "pass":     pf_actual >= c["min_profit_factor"],
        },
        "max_drawdown": {
            "required": c["max_drawdown"],
            "actual":   round(max_dd_live, 4),
            "pass":     max_dd_live <= c["max_drawdown"],
        },
        "min_weeks": {
            "required": c["min_weeks"],
            "actual":   weeks,
            "pass":     weeks >= c["min_weeks"],
        },
    }

    score = sum(1 for v in criteria.values() if v["pass"])

    return {
        "criteria_met": score == 5,
        "decision":     "TUYA",
        "criteria":     criteria,
        "score":        f"{score}/5 criterios cumplidos",
    }


# ── Formato del reporte ────────────────────────────────────────────────────────

def format_telegram_report(
    metrics_week: dict,
    stats_live:   dict,
    stats_sim:    dict,
    exp_live:     dict,
    exp_sim:      dict,
    performance:  dict,
    week_label:   str,
) -> str:
    sep  = "═" * 32
    now  = datetime.now(tz=timezone.utc)
    week_start = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    week_end   = now.strftime("%Y-%m-%d")

    def _pnl_sign(v: float) -> str:
        return f"+${v:,.0f}" if v >= 0 else f"-${abs(v):,.0f}"

    def _pct_sign(v: float) -> str:
        return f"+{v:.2%}" if v >= 0 else f"{v:.2%}"

    def _pf(v: float) -> str:
        return "∞" if v >= 99 else f"{v:.2f}"

    lines = [
        sep,
        f"📊 STOA Weekly Report — {week_label}",
        f"{week_start} → {week_end}",
        sep,
        "",
        "📅 ESTA SEMANA (trades live)",
    ]

    if metrics_week["total_trades"] == 0:
        lines.append("Sin trades completados esta semana.")
    else:
        mw      = metrics_week
        best_w  = mw["best_trade"]
        worst_w = mw["worst_trade"]
        lines += [
            f"Trades:     {mw['total_trades']}  ({mw['winners']} ganadores / {mw['losers']} perdedores)",
            f"Win Rate:   {mw['win_rate']:.0%}",
            f"P&L:        {_pnl_sign(mw['total_pnl_usd'])} ({_pct_sign(mw['total_pnl_pct'])})",
            f"Mejor:      {best_w['symbol']} {_pct_sign(best_w['pnl_pct'])}",
            f"Peor:       {worst_w['symbol']} {_pct_sign(worst_w['pnl_pct'])}",
        ]

    # ── Histórico LIVE ─────────────────────────────────────────────────────────
    lines += ["", "📈 HISTÓRICO LIVE (solo trades reales)"]
    n_live = stats_live.get("total", 0)
    if n_live == 0:
        lines.append("Sin trades live en trade_database.")
    else:
        pf_live = float(stats_live.get("profit_factor", 0.0))
        wr_live = float(stats_live.get("win_rate", 0.0))
        lines += [
            f"Trades:          {n_live}",
            f"Win Rate:        {wr_live:.0%}",
            f"Profit Factor:   {_pf(pf_live)}",
        ]
        if exp_live and exp_live.get("total_trades", 0) > 0:
            e     = exp_live
            sign  = "+" if e["expectancy"] >= 0 else ""
            label = "✅ RENTABLE" if e["is_profitable"] else "❌ NO RENTABLE"
            lines += [
                f"Expectancy:      {sign}{e['expectancy']:.4f}% por trade  {label}",
                f"Avg ganador:     +{e['avg_win']:.2f}%",
                f"Avg perdedor:    {e['avg_loss']:.2f}%",
            ]

    # ── Base Sintética ─────────────────────────────────────────────────────────
    lines += ["", "🧪 BASE SINTÉTICA (backtest 2 años)"]
    n_sim = stats_sim.get("total", 0)
    if n_sim == 0:
        lines.append("Sin trades simulados en trade_database.")
    else:
        pf_sim = float(stats_sim.get("profit_factor", 0.0))
        wr_sim = float(stats_sim.get("win_rate", 0.0))
        lines += [
            f"Trades:          {n_sim}",
            f"Win Rate:        {wr_sim:.0%}",
            f"Profit Factor:   {_pf(pf_sim)}",
        ]
        if exp_sim and exp_sim.get("total_trades", 0) > 0:
            es   = exp_sim
            sign = "+" if es["expectancy"] >= 0 else ""
            label = "✅" if es["is_profitable"] else "❌"
            lines.append(f"Expectancy:      {sign}{es['expectancy']:.4f}%  {label}")
        lines.append("Nota: datos de entrenamiento, no cuentan para ir a live")

    # ── Estado del sistema ─────────────────────────────────────────────────────
    cr = performance["criteria"]
    lines += ["", "📋 ESTADO DEL SISTEMA (criterios sobre trades LIVE)"]

    def _icon(passed: bool) -> str:
        return "✅" if passed else "❌"

    lines += [
        f"{_icon(cr['min_trades']['pass'])} Trades mínimos (50):     {cr['min_trades']['actual']}",
        f"{_icon(cr['min_win_rate']['pass'])} Win Rate (≥55%):         {cr['min_win_rate']['actual']:.0%}",
        f"{_icon(cr['min_profit_factor']['pass'])} Profit Factor (≥1.5):    {_pf(cr['min_profit_factor']['actual'])}",
        f"{_icon(cr['max_drawdown']['pass'])} Max Drawdown (<10%):     {cr['max_drawdown']['actual']:.1%}",
        f"{_icon(cr['min_weeks']['pass'])} Semanas de datos (≥4):   {cr['min_weeks']['actual']}",
        "",
        f"Criterios cumplidos: {performance['score']}",
    ]

    # Disclaimer — aparece en TODOS los reportes sin excepción
    next_monday = now + timedelta(days=(7 - now.weekday()))
    next_report = next_monday.strftime("%Y-%m-%d")
    lines += [
        "",
        sep,
        "⚠️  El bot NUNCA cambia a live",
        "trading automáticamente.",
        "Cuando TÚ decidas hacerlo:",
        ".env → ALPACA_PAPER=false",
        "y reinicia con ./start.sh",
        sep,
        f"Próximo reporte: {next_report} (lunes)",
        sep,
    ]

    return "\n".join(lines)


# ── Generación del reporte ─────────────────────────────────────────────────────

def generate_report(send_telegram: bool = True) -> None:
    """
    Genera el reporte semanal, lo guarda en disco y opcionalmente lo envía
    por Telegram.
    """
    week_trades = load_trades(days=7)

    now         = datetime.now(tz=timezone.utc)
    week_number = now.isocalendar()[1]
    year        = now.year
    week_label  = f"Semana {week_number} — {year}"

    # Valores por defecto (sin trade_database)
    stats_live:   dict  = {"total": 0, "win_rate": 0.0, "profit_factor": 0.0}
    stats_sim:    dict  = {"total": 0, "win_rate": 0.0, "profit_factor": 0.0}
    exp_live:     dict  = {"total_trades": 0, "expectancy": 0.0, "is_profitable": False}
    exp_sim:      dict  = {"total_trades": 0, "expectancy": 0.0, "is_profitable": False}
    max_dd_live:  float = 0.0

    if _TRADEDB_AVAILABLE:
        try:
            stats_live   = db_get_stats(source="live")
            stats_sim    = db_get_stats(source="simulated")
            live_trades  = db_load_trades(source="live")
            sim_trades   = db_load_trades(source="simulated")
            exp_live     = _expectancy_from_db(live_trades)
            exp_sim      = _expectancy_from_db(sim_trades)
            max_dd_live  = _max_dd_from_db(live_trades)
        except Exception:
            pass

    total_known = stats_live.get("total", 0) + stats_sim.get("total", 0)
    if total_known < 3 and len(load_all_trades()) < 3:
        report_text = (
            f"📊 STOA Report — Acumulando datos.\n"
            f"Trades live: {stats_live.get('total', 0)} | "
            f"Trades sintéticos: {stats_sim.get('total', 0)}.\n"
            f"El reporte completo se genera con 3+ trades."
        )
        print(report_text)
        if send_telegram and _TG_AVAILABLE:
            tg_send(report_text)
        _save_report(report_text, week_number, year)
        return

    metrics_week = calculate_metrics(week_trades)
    performance  = evaluate_performance(stats_live, max_dd_live)

    report_text = format_telegram_report(
        metrics_week=metrics_week,
        stats_live=stats_live,
        stats_sim=stats_sim,
        exp_live=exp_live,
        exp_sim=exp_sim,
        performance=performance,
        week_label=week_label,
    )

    print(report_text)
    _save_report(report_text, week_number, year)

    if send_telegram and _TG_AVAILABLE:
        tg_send(report_text)


def _save_report(text: str, week_number: int, year: int) -> None:
    path = REPORTS_DIR / f"week_{week_number}_{year}.txt"
    path.write_text(text, encoding="utf-8")
    print(f"\n📁 Reporte guardado: {path}")


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="STOA Weekly Performance Report")
    parser.add_argument(
        "--no-telegram",
        action="store_true",
        help="Generar reporte sin enviar a Telegram",
    )
    parser.add_argument(
        "--check-performance",
        action="store_true",
        help="Solo mostrar estado de criterios sin reporte completo",
    )
    args = parser.parse_args()

    if args.check_performance:
        sl: dict  = {"total": 0, "win_rate": 0.0, "profit_factor": 0.0}
        dd: float = 0.0
        if _TRADEDB_AVAILABLE:
            try:
                sl = db_get_stats(source="live")
                dd = _max_dd_from_db(db_load_trades(source="live"))
            except Exception:
                pass
        perf = evaluate_performance(sl, dd)
        print("\n📋 ESTADO DEL SISTEMA (criterios sobre trades LIVE únicamente)")
        for k, v in perf["criteria"].items():
            icon = "✅" if v["pass"] else "❌"
            print(f"  {icon} {k}: {v['actual']} / {v['required']}")
        print(f"\n  Criterios cumplidos: {perf['score']}")
        print("\n  ⚠️  La decisión de pasar a live es siempre tuya.")
    else:
        generate_report(send_telegram=not args.no_telegram)
