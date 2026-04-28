"""Portfolio state management — global state shared across all modules."""
from __future__ import annotations

import json
import os
import threading
from config import INITIAL_CAPITAL

# ── Estado en memoria del portafolio ──────────────────────────────────────────
portfolios: dict = {
    market: {
        "cash":             float(INITIAL_CAPITAL.get(market, 100_000)),
        "positions_value":  0.0,   # valor estimado de posiciones abiertas
        "open_positions":   0,
        "open_symbols":     set(),  # símbolos con posición abierta
        "daily_pnl_pct":    0.0,
        "positions_meta":   {},    # {symbol: {setup_type, max_hours, entry_time}}
        "last_sell_time":   {},    # {symbol: iso_timestamp} — cooldown post-exit
    }
    for market in ("usa", "asia", "europe", "forex")
}

# Contador de ciclos para marketing_strategy (cada 4 ciclos × 30min = 2 horas)
_cycle_counter = 0

# Tickers trending del último reporte de marketing — compartido entre ciclos por mercado
_tickers_trending: list = []

# Posiciones que ya recibieron una extensión de time stop (máx 1 vez por trade)
_extended_positions: set = set()   # elementos: (market, symbol)

# Posiciones donde el trailing stop ya se activó (para loguear solo 1 vez)
_trailing_active_positions: set = set()   # elementos: (market, symbol)

# Estado de scale-out por posición: niveles ejecutados y qty restante
_scale_out_state: dict = {}   # (market, symbol) → {"done": [], "qty_remaining": float}

# Caché de VIX — se refresca máx 1 vez/hora para evitar llamadas en cada símbolo
_vix_cache: dict = {"value": 20.0, "ts": 0.0}

# Lock por mercado para evitar que _crypto_exit_monitor y main_cycle
# ejecuten exits simultáneamente sobre las mismas posiciones
_exits_locks: dict = {m: threading.Lock() for m in ["usa", "asia", "europe"]}

# ── Persistencia de estado del portafolio ─────────────────────────────────────
_STATE_FILE = os.path.join(os.path.dirname(__file__), "..", "logs", "portfolio_state.json")


def _save_portfolio_state():
    """Guarda open_symbols y valores en disco para sobrevivir reinicios."""
    try:
        state = {}
        for market, pf in portfolios.items():
            state[market] = {
                "cash":            pf["cash"],
                "positions_value": pf["positions_value"],
                "open_positions":  pf["open_positions"],
                "open_symbols":    list(pf["open_symbols"]),
                "positions_meta":  pf.get("positions_meta", {}),
                "last_sell_time":  pf.get("last_sell_time", {}),
            }
        os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
        with open(_STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print(f"⚠️  No se pudo guardar estado del portafolio: {e}")


def _load_portfolio_state():
    """Restaura open_symbols y valores desde disco al arrancar."""
    try:
        with open(_STATE_FILE) as f:
            state = json.load(f)
        for market, pf_state in state.items():
            if market not in portfolios:
                continue
            portfolios[market]["cash"]           = pf_state["cash"]
            portfolios[market]["positions_value"] = pf_state["positions_value"]
            portfolios[market]["open_positions"]  = pf_state["open_positions"]
            portfolios[market]["open_symbols"]    = set(pf_state["open_symbols"])
            portfolios[market]["positions_meta"]  = pf_state.get("positions_meta", {})
            portfolios[market]["last_sell_time"]  = pf_state.get("last_sell_time", {})
        print(f"✅ Estado del portafolio restaurado desde archivo")
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"⚠️  Error al cargar estado: {e}")


__all__ = [
    "portfolios",
    "_cycle_counter",
    "_tickers_trending",
    "_extended_positions",
    "_trailing_active_positions",
    "_scale_out_state",
    "_vix_cache",
    "_exits_locks",
    "_save_portfolio_state",
    "_load_portfolio_state",
]
