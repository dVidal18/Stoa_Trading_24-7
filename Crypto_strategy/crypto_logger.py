"""
crypto_logger.py — Logging estructurado EXCLUSIVO para crypto.

Escribe eventos en logs/crypto_strategy.jsonl y en consola.
Formato de línea en consola: [CRYPTO][SYMBOL] EVENT: detail

Los logs facilitan debugging real — cada rechazo tiene razón explícita.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

# Directorio de logs (relativo al proyecto)
_LOG_DIR  = Path(__file__).parent.parent / "Stoa_trading_24" / "logs"
_LOG_FILE = _LOG_DIR / "crypto_strategy.jsonl"

# Logger de Python para salida en consola
_console = logging.getLogger("crypto")


def _ensure_log_dir():
    _LOG_DIR.mkdir(parents=True, exist_ok=True)


def _write(event_type: str, symbol: str, data: dict):
    """Escribe entrada en JSONL y en consola."""
    _ensure_log_dir()
    entry = {
        "ts":         datetime.utcnow().isoformat() + "Z",
        "market":     "crypto",
        "event":      event_type.upper(),
        "symbol":     symbol,
        **data,
    }
    try:
        with open(_LOG_FILE, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # no bloquear el bot por fallo de log


# ── API pública ────────────────────────────────────────────────────────────────

def log_regime(symbol: str, regime: str, details: dict | None = None):
    msg = f"regime={regime}"
    suffix = f" -> {'eligible' if regime == 'BULLISH' else 'skip'}"
    _console.info(f"[CRYPTO][{symbol}] {msg}{suffix}")
    _write("REGIME", symbol, {"regime": regime, **(details or {})})


def log_rejected(symbol: str, reason: str, details: dict | None = None):
    _console.info(f"[CRYPTO][{symbol}] rejected: {reason}")
    _write("REJECTED", symbol, {"reason": reason, **(details or {})})


def log_entry_confirmed(symbol: str, entry: float, stop: float, tp1: float, tp2: float, qty: float):
    _console.info(
        f"[CRYPTO][{symbol}] entry_confirmed "
        f"entry={entry:.4f} sl={stop:.4f} tp1={tp1:.4f} tp2={tp2:.4f} qty={qty:.6f}"
    )
    _write("ENTRY_CONFIRMED", symbol, {
        "entry": entry, "stop_loss": stop,
        "tp1": tp1, "tp2": tp2, "qty": qty,
    })


def log_order_placed(symbol: str, action: str, qty: float, price: float, order_id: str = ""):
    _console.info(f"[CRYPTO][{symbol}] order_placed {action} qty={qty:.6f} @ {price:.4f}")
    _write("ORDER_PLACED", symbol, {
        "action": action, "qty": qty, "price": price, "order_id": order_id,
    })


def log_exit(symbol: str, reason: str, qty_pct: float, price: float):
    label = "FULL" if qty_pct >= 1.0 else f"PARTIAL {qty_pct:.0%}"
    _console.info(f"[CRYPTO][{symbol}] exit {label} reason={reason} @ {price:.4f}")
    _write("EXIT", symbol, {"reason": reason, "qty_pct": qty_pct, "price": price})


def log_cycle_start(n_symbols: int):
    _console.info(f"[CRYPTO] ── Ciclo iniciado ({n_symbols} símbolos) ──")
    _write("CYCLE_START", "ALL", {"n_symbols": n_symbols})


def log_cycle_end(evaluated: int, entries: int, skipped: int):
    _console.info(
        f"[CRYPTO] ── Ciclo completado: "
        f"evaluados={evaluated} entradas={entries} omitidos={skipped} ──"
    )
    _write("CYCLE_END", "ALL", {
        "evaluated": evaluated, "entries": entries, "skipped": skipped,
    })


def log_btc_context(btc_strong: bool, summary: str):
    status = "STRONG" if btc_strong else "WEAK"
    _console.info(f"[CRYPTO][BTC] context={status} {summary}")
    _write("BTC_CONTEXT", "BTC-USD", {"status": status, "summary": summary})


def log_exit_check(symbol: str, pnl_pct: float, reason: str):
    _console.debug(
        f"[CRYPTO][{symbol}] exit_check pnl={pnl_pct:+.2%} → {reason}"
    )
    _write("EXIT_CHECK", symbol, {"pnl_pct": round(pnl_pct, 4), "reason": reason})


def log_error(symbol: str, error: str):
    _console.error(f"[CRYPTO][{symbol}] ERROR: {error}")
    _write("ERROR", symbol, {"error": error})


def log_cooldown(symbol: str, elapsed_h: float, required_h: float):
    _console.info(
        f"[CRYPTO][{symbol}] cooldown: {elapsed_h:.1f}h < {required_h}h required"
    )
    _write("COOLDOWN", symbol, {"elapsed_h": elapsed_h, "required_h": required_h})
