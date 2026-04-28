"""
score_tracker.py — Registra el score técnico diario de todos los símbolos.

Identifica cuáles generan señales fuertes consistentemente en este sistema.
Ejecutar manualmente o desde cron una vez al día.

Uso:
    python3 score_tracker.py              # scan completo + guardar
    python3 score_tracker.py --today      # ver scores de hoy
    python3 score_tracker.py --rankings   # ver top performers histórico
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from config import REGIME_THRESHOLDS, SIGNAL_SCORE_LONG_THRESHOLD, WATCHLISTS
from main_scheduler import detect_symbol_regime, fetch_data
from scoring import calculate_signal_score
from symbol_scorer import SymbolScorer
from volatility_regime import classify_volatility_regime

LOG_FILE = Path(__file__).parent / "logs" / "daily_scores.jsonl"
MIN_SESSIONS_FOR_RANKING = 5

MARKETS = list(WATCHLISTS.keys())

_scorer = SymbolScorer()


# ── Scan ──────────────────────────────────────────────────────────────────────

def run_scan() -> None:
    """Escanea todos los símbolos, imprime resultado y guarda en LOG_FILE."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    total_symbols = sum(len(WATCHLISTS[m]) for m in MARKETS)
    print(f"\n🔍 Escaneando {total_symbols} símbolos en {len(MARKETS)} mercados...\n")

    with open(LOG_FILE, "a") as fh:
        for market in MARKETS:
            symbols = WATCHLISTS[market]
            print(f"  [{market.upper()}] {len(symbols)} símbolos")
            for symbol in symbols:
                try:
                    data = fetch_data(symbol)
                    if data is None:
                        _write_error(fh, symbol, market, "no_data")
                        print(f"   ⚠️  {symbol:<15} [{market.upper():<6}] sin datos")
                        continue

                    score_result = calculate_signal_score(data, symbol=symbol)
                    breakdown    = score_result["breakdown"]

                    score = _scorer.total_score(
                        trend_score      = breakdown.get("trend",      0),
                        momentum_score   = breakdown.get("momentum",   0),
                        volatility_score = breakdown.get("volatility", 0),
                        breakout_score   = breakdown.get("breakout",   0),
                        volume_score     = breakdown.get("volume",     0),
                        clarity_score    = breakdown.get("clarity",    0),
                        adx_score        = breakdown.get("adx",        0),
                        # sentiment/insider/earnings = 0 — solo técnicos
                    )

                    vol_regime = classify_volatility_regime(data, symbol=symbol)
                    sym_regime = detect_symbol_regime(data)
                    regime_threshold = REGIME_THRESHOLDS.get(sym_regime, SIGNAL_SCORE_LONG_THRESHOLD)

                    ema50  = data.get("ema50",  0)
                    ema200 = data.get("ema200", 0)
                    ema_trend = "BULL" if ema50 > ema200 else "BEAR"

                    record = {
                        "timestamp":       datetime.now(timezone.utc).isoformat(),
                        "symbol":          symbol,
                        "market":          market,
                        "score":           score,
                        "direction":       score_result["direction"],
                        "regime":          vol_regime["regime"],
                        "sym_regime":      sym_regime,
                        "regime_threshold": regime_threshold,
                        "passes_threshold": score >= regime_threshold,
                        "adx":             round(data.get("adx", 0.0), 1),
                        "rsi":             round(data.get("rsi", 0.0), 1),
                        "ema_trend":       ema_trend,
                        "atr_pct":         round(vol_regime.get("atr_pct", 0.0) * 100, 3),
                        "vol_ratio":       round(data.get("vol_ratio", 0.0), 2),
                        "passes_95":       score >= 95,
                        "passes_85":       score >= 85,
                        "passes_75":       score >= 75,
                    }
                    fh.write(json.dumps(record) + "\n")
                    fh.flush()

                    _print_row(record)

                except Exception as exc:
                    _write_error(fh, symbol, market, str(exc)[:80])
                    print(f"   ⚠  {symbol:<14} error: {exc}")

            print()

    print(f"✅  Resultados guardados en {LOG_FILE}\n")


def _print_row(r: dict) -> None:
    score            = r["score"]
    sym              = r["symbol"]
    market           = r["market"].upper()
    direction        = r["direction"]
    ema_trend        = r["ema_trend"]
    adx              = r["adx"]
    sym_regime       = r.get("sym_regime", "NEUTRAL")
    regime_threshold = r.get("regime_threshold", SIGNAL_SCORE_LONG_THRESHOLD)
    passes           = r.get("passes_threshold", score >= regime_threshold)

    if passes:
        icon = "🟢"
    elif score >= 75:
        icon = "🔵"
    elif score >= 0:
        icon = "⚪"
    else:
        icon = "🔴"

    threshold_badge = f"≥{regime_threshold}{'✅' if passes else '❌'}"

    print(
        f"   {icon} {sym:<14} [{market:<6}]  "
        f"score={score:>+4}  {direction:<7}  {ema_trend}  "
        f"ADX={adx:>5.1f}  {threshold_badge}"
    )
    print(
        f"      regime={sym_regime:<11} threshold={regime_threshold}"
    )


def _write_error(fh, symbol: str, market: str, error: str) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "symbol":    symbol,
        "market":    market,
        "error":     error,
    }
    fh.write(json.dumps(record) + "\n")


# ── Rankings ──────────────────────────────────────────────────────────────────

def _load_records(date_filter: str = "") -> list[dict]:
    """Lee daily_scores.jsonl y devuelve registros válidos (sin error)."""
    if not LOG_FILE.exists():
        return []
    records = []
    with open(LOG_FILE) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                if "error" in d:
                    continue
                if date_filter and not d.get("timestamp", "").startswith(date_filter):
                    continue
                records.append(d)
            except Exception:
                continue
    return records


def _build_stats(records: list[dict]) -> list[dict]:
    """Agrega registros por símbolo y devuelve lista de stats ordenada."""
    grouped: dict = defaultdict(list)
    for r in records:
        grouped[(r["symbol"], r["market"])].append(r)

    stats = []
    for (sym, mkt), entries in grouped.items():
        n = len(entries)
        if n < MIN_SESSIONS_FOR_RANKING:
            continue
        scores = [e["score"] for e in entries]
        stats.append({
            "symbol":        sym,
            "market":        mkt,
            "avg_score":     round(sum(scores) / n, 1),
            "max_score":     max(scores),
            "min_score":     min(scores),
            "pct_long":      round(sum(1 for e in entries if e.get("direction") == "LONG") / n * 100),
            "pct_bull_ema":  round(sum(1 for e in entries if e.get("ema_trend") == "BULL") / n * 100),
            "pct_passes_85": round(sum(1 for e in entries if e.get("passes_85")) / n * 100),
            "sessions":      n,
        })

    stats.sort(key=lambda x: x["avg_score"], reverse=True)
    return stats


def _print_rankings(stats: list[dict], title: str) -> None:
    if not stats:
        print(f"\n  Sin suficientes datos (mínimo {MIN_SESSIONS_FOR_RANKING} sesiones por símbolo).\n")
        return

    print(f"\n{'═'*66}")
    print(f"  {title}")
    print(f"{'═'*66}")
    hdr = f"  {'Símbolo':<14} {'Mercado':<8} {'Avg':>5} {'Max':>5} {'Min':>5}  {'%LONG':>6} {'%BULL':>6} {'%≥85':>5} {'Ses':>4}"
    print(hdr)
    print(f"  {'─'*62}")

    for s in stats:
        print(
            f"  {s['symbol']:<14} {s['market'].upper():<8} "
            f"{s['avg_score']:>+5.1f} {s['max_score']:>+5} {s['min_score']:>+5}  "
            f"{s['pct_long']:>5}%  {s['pct_bull_ema']:>5}%  {s['pct_passes_85']:>4}%  {s['sessions']:>3}"
        )

    print(f"{'═'*66}")

    n_above_75 = sum(1 for s in stats if s["avg_score"] >= 75)
    print(f"  Símbolos con avg ≥ 75: {n_above_75} de {len(stats)}")

    if stats:
        by_market: dict = defaultdict(list)
        for s in stats:
            by_market[s["market"]].append(s["avg_score"])
        market_avgs = {m: round(sum(v) / len(v), 1) for m, v in by_market.items()}
        best_market = max(market_avgs, key=lambda m: market_avgs[m])
        print(f"  Mejor mercado por avg:  {best_market.upper()} ({market_avgs[best_market]:+.1f})")

    print()


def show_rankings() -> None:
    records = _load_records()
    if not records:
        print("\n  No hay datos en daily_scores.jsonl todavía.\n")
        return
    stats = _build_stats(records)
    n_sessions = len(set(r["timestamp"][:10] for r in records))
    _print_rankings(stats, f"TOP PERFORMERS — {n_sessions} días de datos, ≥{MIN_SESSIONS_FOR_RANKING} sesiones por símbolo")


def show_today() -> None:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    records = _load_records(date_filter=today)
    if not records:
        print(f"\n  Sin datos para hoy ({today}). Corre: python3 score_tracker.py\n")
        return

    # Para show_today bajamos el mínimo a 1 sesión (solo hay datos de hoy)
    grouped: dict = defaultdict(list)
    for r in records:
        grouped[(r["symbol"], r["market"])].append(r)

    stats = []
    for (sym, mkt), entries in grouped.items():
        scores = [e["score"] for e in entries]
        stats.append({
            "symbol":        sym,
            "market":        mkt,
            "avg_score":     round(sum(scores) / len(entries), 1),
            "max_score":     max(scores),
            "min_score":     min(scores),
            "pct_long":      round(sum(1 for e in entries if e.get("direction") == "LONG") / len(entries) * 100),
            "pct_bull_ema":  round(sum(1 for e in entries if e.get("ema_trend") == "BULL") / len(entries) * 100),
            "pct_passes_85": round(sum(1 for e in entries if e.get("passes_85")) / len(entries) * 100),
            "sessions":      len(entries),
        })
    stats.sort(key=lambda x: x["avg_score"], reverse=True)
    _print_rankings(stats, f"SCORES DE HOY — {today} UTC")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="STOA Score Tracker — seguimiento diario de scores técnicos"
    )
    parser.add_argument(
        "--rankings", action="store_true",
        help="Mostrar rankings históricos de todos los símbolos"
    )
    parser.add_argument(
        "--today", action="store_true",
        help="Mostrar solo los scores del día actual (UTC)"
    )
    args = parser.parse_args()

    if args.rankings:
        show_rankings()
    elif args.today:
        show_today()
    else:
        run_scan()
