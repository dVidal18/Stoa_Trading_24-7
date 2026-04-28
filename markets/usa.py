"""Ciclo independiente para usa."""
from market_router import get_active_markets
from datetime import datetime


def cycle_usa():
    """Ciclo independiente para mercado usa."""
    from main_scheduler import run_cycle, _build_macro_context

    if "usa" == "forex":
        if datetime.utcnow().weekday() >= 5:
            return
    if not get_active_markets().get("usa"):
        return
    run_cycle("usa", macro_context=_build_macro_context())


__all__ = ["cycle_usa"]
