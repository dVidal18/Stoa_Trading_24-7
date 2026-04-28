"""Ciclo independiente para europe."""
from market_router import get_active_markets
from datetime import datetime


def cycle_europe():
    """Ciclo independiente para mercado europe."""
    from main_scheduler import run_cycle, _build_macro_context

    if "europe" == "forex":
        if datetime.utcnow().weekday() >= 5:
            return
    if not get_active_markets().get("europe"):
        return
    run_cycle("europe", macro_context=_build_macro_context())


__all__ = ["cycle_europe"]
