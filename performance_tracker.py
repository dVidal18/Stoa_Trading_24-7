"""
performance_tracker.py — Memoria de rendimiento de trades.

Registra precios de entrada/salida por símbolo, calcula P&L real y genera
un resumen textual para alimentar contexto al agente de IA. También gestiona
el high watermark necesario para el trailing stop.

Estructura de datos persistida en logs/performance_history.json:
{
  "usa": {
    "open":    {"AAPL": {"price": 150.0, "qty": 10, "high_watermark": 155.0, "time": "..."}},
    "history": [{"symbol":"AAPL","entry":150.0,"exit":160.0,"pnl_pct":6.67,"time":"..."}]
  },
  ...
}
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Optional

_PERF_FILE = os.path.join(os.path.dirname(__file__), "logs", "performance_history.json")


class PerformanceTracker:
    """
    Rastrea P&L de trades cerrados y estado de posiciones abiertas.

    Uso:
        from performance_tracker import performance_tracker

        # Al ejecutar BUY
        performance_tracker.record_buy(market, symbol, price, qty)

        # Al ejecutar SELL (manual o auto-exit)
        performance_tracker.record_sell(market, symbol, current_price)

        # En cada ciclo, actualizar máximo para trailing stop
        performance_tracker.update_watermark(market, symbol, current_price)

        # Obtener resumen para el prompt del agente
        summary = performance_tracker.get_performance_summary(market)
    """

    def __init__(self, filepath: str = _PERF_FILE):
        self.filepath = filepath
        self._data: dict = self._load()

    # ── Persistencia ───────────────────────────────────────────────────────────

    def _load(self) -> dict:
        try:
            with open(self.filepath) as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except Exception as e:
            print(f"⚠️  PerformanceTracker: error cargando historial: {e}")
            return {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
            with open(self.filepath, "w") as f:
                json.dump(self._data, f, indent=2)
        except Exception as e:
            print(f"⚠️  PerformanceTracker: error guardando: {e}")

    def _market_data(self, market: str) -> dict:
        if market not in self._data:
            self._data[market] = {"open": {}, "history": []}
        return self._data[market]

    # ── Registro de trades ────────────────────────────────────────────────────

    def record_buy(self, market: str, symbol: str, price: float, qty: int,
                   strategy_mode: str = "SWING",
                   tp_price: Optional[float] = None,
                   sl_price: Optional[float] = None):
        """Registra entrada de posición. Llamar justo después de execute_order BUY."""
        md = self._market_data(market)
        md["open"][symbol] = {
            "price":          price,
            "qty":            qty,
            "high_watermark": price,
            "strategy_mode":  strategy_mode,
            "tp_price":       tp_price,
            "sl_price":       sl_price,
            "time":           datetime.utcnow().isoformat() + "Z",
        }
        self._save()

    def _is_duplicate_close(self, history: list, symbol: str,
                             entry_price: float, exit_price: float) -> bool:
        """Detecta si el cierre ya existe en history (tolerancia 0.01%)."""
        tol = 0.0001
        for t in reversed(history[-10:]):
            if t.get("symbol") != symbol or t.get("partial"):
                continue
            if abs(t["entry"] - entry_price) / max(entry_price, 1e-9) > tol:
                continue
            if abs(t["exit"]  - exit_price)  / max(exit_price,  1e-9) > tol:
                continue
            return True
        return False

    def record_sell(self, market: str, symbol: str, exit_price: float):
        """Registra salida completa y calcula P&L. Llamar justo después de execute_order SELL."""
        md = self._market_data(market)
        entry = md["open"].pop(symbol, None)
        if entry is None:
            return

        entry_price = entry["price"]
        pnl_pct = (
            (exit_price - entry_price) / entry_price * 100
            if entry_price > 0 else 0.0
        )

        # DEDUPLICATION: block if identical close already in history
        if self._is_duplicate_close(md["history"], symbol, entry_price, exit_price):
            print(f"❌ DUPLICATE CLOSE BLOCKED: {symbol} entry={entry_price} exit={exit_price}")
            return

        # MFE desde high_watermark (MAE no disponible en live — no se rastrea low)
        high_watermark = entry.get("high_watermark", entry_price)
        mfe_pct = round(
            (high_watermark - entry_price) / entry_price * 100
            if entry_price > 0 else 0.0,
            2,
        )

        md["history"].append({
            "symbol":    symbol,
            "entry":     entry_price,
            "exit":      exit_price,
            "qty":       entry["qty"],
            "pnl_pct":   round(pnl_pct, 2),
            "mfe_pct":   mfe_pct,
            "mae_pct":   0.0,
            "partial":   False,
            "time":      datetime.utcnow().isoformat() + "Z",
        })
        # Mantener solo los últimos 50 trades por mercado
        md["history"] = md["history"][-50:]
        self._save()

    def record_partial_sell(self, market: str, symbol: str, exit_price: float,
                            qty_sold: float):
        """
        Registra una salida parcial (scale-out) sin cerrar la posición.

        Actualiza la qty restante en el registro abierto y añade una entrada
        al historial marcada como partial=True para separar scale-outs de
        cierres completos en métricas de rendimiento.

        Llamar justo después de execute_order SELL en escala-out exitoso.
        """
        md = self._market_data(market)
        entry = md["open"].get(symbol)
        if entry is None:
            return

        entry_price = entry["price"]
        pnl_pct = (
            (exit_price - entry_price) / entry_price * 100
            if entry_price > 0 else 0.0
        )

        # Reducir qty registrada — no eliminar la posición
        prev_qty = float(entry.get("qty", qty_sold))
        entry["qty"] = max(0.0, prev_qty - qty_sold)

        md["history"].append({
            "symbol":    symbol,
            "entry":     entry_price,
            "exit":      exit_price,
            "qty":       qty_sold,
            "pnl_pct":   round(pnl_pct, 2),
            "mfe_pct":   0.0,
            "mae_pct":   0.0,
            "partial":   True,
            "time":      datetime.utcnow().isoformat() + "Z",
        })
        md["history"] = md["history"][-50:]
        self._save()

    # ── Trailing stop: watermark ───────────────────────────────────────────────

    def update_watermark(self, market: str, symbol: str, current_price: float):
        """Actualiza el máximo histórico para cálculo de trailing stop."""
        md = self._market_data(market)
        if symbol in md["open"]:
            if current_price > md["open"][symbol].get("high_watermark", 0):
                md["open"][symbol]["high_watermark"] = current_price
                self._save()

    def get_entry_info(self, market: str, symbol: str) -> Optional[dict]:
        """
        Retorna info de la posición abierta:
            {"price": float, "qty": int, "high_watermark": float, "time": str}
        o None si no hay posición registrada.
        """
        return self._market_data(market)["open"].get(symbol)

    # ── Contexto para el agente ────────────────────────────────────────────────

    def get_performance_summary(self, market: str, last_n: int = 5) -> str:
        """
        Genera resumen textual de rendimiento reciente para inyectar en el prompt.

        Ejemplo:
            "📊 Historial USA (5 trades): AAPL +3.2%, NVDA -1.1%, MSFT +5.0%
             | Win rate: 67% | Promedio: +2.4%"
        """
        history = self._market_data(market)["history"][-last_n:]
        if not history:
            return ""

        trades_str = ", ".join(
            f"{t['symbol']} {'+' if t['pnl_pct'] >= 0 else ''}{t['pnl_pct']:.1f}%"
            for t in history
        )
        wins     = sum(1 for t in history if t["pnl_pct"] > 0)
        win_rate = wins / len(history) * 100
        avg_pnl  = sum(t["pnl_pct"] for t in history) / len(history)

        return (
            f"📊 Historial reciente {market.upper()} (últimos {len(history)} trades): "
            f"{trades_str} | Win rate: {win_rate:.0f}% | P&L promedio: {avg_pnl:+.1f}%"
        )

    def get_open_positions_summary(self, market: str) -> str:
        """Resumen de posiciones abiertas con P&L no realizado (requiere precio actual)."""
        open_pos = self._market_data(market)["open"]
        if not open_pos:
            return ""
        return f"Posiciones abiertas: {', '.join(open_pos.keys())}"

    def validate_and_clean_duplicates(self) -> dict:
        """
        Escanea todo performance_history.json y elimina trades duplicados.
        Retorna {market: removed_count}.
        """
        summary = {}
        for market, mdata in self._data.items():
            history  = mdata.get("history", [])
            seen     = []
            removed  = 0
            for trade in history:
                sym  = trade.get("symbol", "")
                entr = trade.get("entry", 0.0)
                extt = trade.get("exit",  0.0)
                if not self._is_duplicate_close(seen, sym, entr, extt):
                    seen.append(trade)
                else:
                    removed += 1
                    print(f"  🧹 Duplicado eliminado [{market}]: {sym} "
                          f"entry={entr} exit={extt}")
            mdata["history"] = seen
            summary[market]  = removed
        if any(summary.values()):
            self._save()
        return summary


# ── Instancia global ──────────────────────────────────────────────────────────
performance_tracker = PerformanceTracker()
