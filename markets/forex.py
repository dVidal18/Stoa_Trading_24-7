"""Ciclo independiente para forex."""
from market_router import get_active_markets
from datetime import datetime


def cycle_forex():
    """Ciclo independiente para mercado forex."""
    from main_scheduler import run_cycle, _build_macro_context

    if "forex" == "forex":
        if datetime.utcnow().weekday() >= 5:
            return
    if not get_active_markets().get("forex"):
        return
    run_cycle("forex", macro_context=_build_macro_context())


__all__ = ["cycle_forex"]
