"""Ciclo independiente para asia."""
from market_router import get_active_markets
from datetime import datetime


def cycle_asia():
    """Ciclo independiente para mercado asia."""
    from main_scheduler import run_cycle, _build_macro_context

    if "asia" == "forex":
        if datetime.utcnow().weekday() >= 5:
            return
    if not get_active_markets().get("asia"):
        return
    run_cycle("asia", macro_context=_build_macro_context())


__all__ = ["cycle_asia"]
