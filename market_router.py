"""
market_router.py — Detecta qué mercados están abiertos según el horario UTC actual.
"""
from datetime import datetime, time, timedelta
import pytz

_UTC = pytz.utc

# ── Zonas horarias ─────────────────────────────────────────────────────────────
TIMEZONES = {
    "usa":        pytz.timezone("America/New_York"),
    "tokyo":      pytz.timezone("Asia/Tokyo"),
    "hk":         pytz.timezone("Asia/Hong_Kong"),
    "sg":         pytz.timezone("Asia/Singapore"),
    "kr":         pytz.timezone("Asia/Seoul"),
    "taiwan":     pytz.timezone("Asia/Taipei"),    # TWSE — TSMC (2330.TW)
    "london":     pytz.timezone("Europe/London"),
    "berlin":     pytz.timezone("Europe/Berlin"),
    "london_fx":  pytz.timezone("Europe/London"),
    "new_york_fx": pytz.timezone("America/New_York"),
}

# ── Horarios locales de apertura / cierre ──────────────────────────────────────
MARKET_HOURS = {
    "usa":         (time(9, 30),  time(16, 0)),
    "tokyo":       (time(9, 0),   time(15, 30)),
    "hk":          (time(9, 30),  time(16, 0)),
    "sg":          (time(9, 0),   time(17, 0)),   # SGX cierra 17:00, no 17:30
    "kr":          (time(9, 0),   time(15, 30)),
    "taiwan":      (time(9, 0),   time(13, 30)),  # TWSE: 09:00–13:30 TST
    "london":      (time(8, 0),   time(16, 30)),
    "berlin":      (time(9, 0),   time(17, 30)),
    # Sesiones principales de forex (mayor liquidez)
    "london_fx":   (time(8, 0),   time(17, 0)),   # Londres 8am-5pm
    "new_york_fx": (time(8, 0),   time(17, 0)),   # Nueva York 8am-5pm
    # Overlap Londres+NY (8am-12pm NY) es la sesión más líquida
}

# ── Pausas de mediodía por mercado (hora local: inicio, fin) ──────────────────
LUNCH_BREAKS = {
    "tokyo": (time(11, 30), time(12, 30)),  # TSE: 11:30–12:30 JST
    "hk":    (time(12, 0),  time(13, 30)),  # HKEX: 12:00–13:30 HKT
    "sg":    (time(12, 0),  time(13, 0)),   # SGX: 12:00–13:00 SGT
}

# ── Agrupación de sub-mercados por región ──────────────────────────────────────
MARKET_GROUPS = {
    "usa":    ["usa"],
    "asia":   ["tokyo", "hk", "sg", "kr", "taiwan"],   # taiwan agregado (TWSE/TSMC)
    "europe": ["london", "berlin"],
    "crypto": [],   # siempre abierto (24/7)
    "forex":  ["london_fx", "new_york_fx"],   # activo cuando alguna sesión principal está abierta
}

# ── FROZEN_MARKETS: Control manual de qué mercados están congelados ──────────────
# Cuando un mercado está congelado, NO se ejecutan trades nuevos hasta que se desactive
# Usar freeze_market() y unfreeze_market() para modificar esto en tiempo de ejecución
FROZEN_MARKETS = {
    "usa": False,
    "asia": True,    # 🔴 CONGELADO (2026-04-24) — Kill switch activado -20.0% drawdown
    "europe": True,  # 🔴 CONGELADO (2026-04-24) — Kill switch activado -19.2% drawdown
    "crypto": False,  # 🟢 DESCONGELADO (2026-04-21) — Crypto Trend Pullback v1 activado
    "forex": False,
}


def freeze_market(market: str) -> None:
    """Congela un mercado (bloquea nuevas órdenes)."""
    if market in FROZEN_MARKETS:
        FROZEN_MARKETS[market] = True
        print(f"🔴 {market.upper()} CONGELADO — No se ejecutarán nuevas órdenes")


def unfreeze_market(market: str) -> None:
    """Descongela un mercado (reactiva órdenes)."""
    if market in FROZEN_MARKETS:
        FROZEN_MARKETS[market] = False
        print(f"🟢 {market.upper()} DESCONGELADO — Órdenes reactivadas")


def _is_open(market: str, safety_buffer_min: int = 30) -> bool:
    """Retorna True si el mercado está abierto ahora (con buffer de seguridad)."""
    tz    = TIMEZONES.get(market)
    hours = MARKET_HOURS.get(market)
    if not tz or not hours:
        return False

    now = datetime.now(tz)

    # Solo operar de lunes a viernes
    if now.weekday() >= 5:
        return False

    open_t, close_t = hours

    # Aplicar buffer: no operar en los últimos N minutos antes del cierre
    close_dt   = datetime.combine(now.date(), close_t, tzinfo=tz)
    safe_close = (close_dt - timedelta(minutes=safety_buffer_min)).time()

    if not (open_t <= now.time() <= safe_close):
        return False

    # Verificar pausa de mediodía (si aplica)
    lunch = LUNCH_BREAKS.get(market)
    if lunch:
        lunch_start, lunch_end = lunch
        if lunch_start <= now.time() < lunch_end:
            return False

    return True


def get_active_markets(safety_buffer_min: int = 30) -> dict:
    """
    Retorna un diccionario indicando qué mercados regionales están activos ahora.

    Respeta FROZEN_MARKETS: si un mercado está congelado, retorna False.

    Ejemplo:
        {"usa": False, "asia": True, "europe": False, "crypto": False}  # crypto congelado
    """
    result = {}
    for region, sub_markets in MARKET_GROUPS.items():
        # Primero chequear si el mercado está congelado
        if FROZEN_MARKETS.get(region, False):
            result[region] = False
            continue

        if region == "crypto":
            result[region] = True
        elif region == "forex":
            # Forex activo cuando alguna sesión principal está abierta (sin buffer de cierre)
            result[region] = any(_is_open(m, 0) for m in sub_markets)
        else:
            result[region] = any(
                _is_open(m, safety_buffer_min) for m in sub_markets
            )
    return result


def market_status_summary() -> str:
    """Genera un resumen legible del estado de mercados."""
    active = get_active_markets()
    lines = []
    icons = {"usa": "🇺🇸", "asia": "🌏", "europe": "🇪🇺", "crypto": "₿", "forex": "💱"}
    for region, is_open in active.items():
        status = "ABIERTO" if is_open else "cerrado"
        lines.append(f"  {icons.get(region, '')} {region.upper():8} {status}")
    return "\n".join(lines)