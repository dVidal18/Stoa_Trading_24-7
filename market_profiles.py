"""
market_profiles.py — Cargador de perfiles de mercado desde market_profiles.json
Compatible con Python 3.9
"""

import json
from pathlib import Path
from typing import Optional

_PROFILES_FILE = Path(__file__).parent / "market_profiles.json"
_CACHE = None

def _load_profiles():
    """Carga los perfiles de mercado desde el JSON."""
    global _CACHE
    if _CACHE is None:
        try:
            _CACHE = json.loads(_PROFILES_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"⚠️ Error cargando market_profiles.json: {e}")
            _CACHE = {}
    return _CACHE

def get_threshold(market: str, symbol: str) -> int:
    """Obtiene el threshold de score para un símbolo."""
    profiles = _load_profiles()
    market_data = profiles.get("markets", {}).get(market, {})
    symbol_data = market_data.get("symbols", {}).get(symbol, {})
    return symbol_data.get("threshold", market_data.get("default_threshold", 70))

def get_mode(market: str, symbol: str) -> str:
    """Obtiene el modo de trading (dynamic, QUICK, SWING) para un símbolo."""
    profiles = _load_profiles()
    market_data = profiles.get("markets", {}).get(market, {})
    symbol_data = market_data.get("symbols", {}).get(symbol, {})
    return symbol_data.get("mode", market_data.get("default_mode", "dynamic"))

def is_active(market: str, symbol: str) -> bool:
    """Verifica si un símbolo está activo para trading."""
    profiles = _load_profiles()
    market_data = profiles.get("markets", {}).get(market, {})

    # Si el mercado está congelado, nada está activo
    if market_data.get("frozen", False):
        return False

    symbol_data = market_data.get("symbols", {}).get(symbol, {})
    return symbol_data.get("active", True)

def is_market_frozen(market: str) -> bool:
    """Verifica si un mercado está congelado."""
    profiles = _load_profiles()
    market_data = profiles.get("markets", {}).get(market, {})
    return market_data.get("frozen", False)

def get_scorer(market: str) -> str:
    """Obtiene el tipo de scorer para un mercado."""
    profiles = _load_profiles()
    market_data = profiles.get("markets", {}).get(market, {})
    return market_data.get("scorer", "equity")

def get_all_symbols(market: str, active_only: bool = True) -> list:
    """Obtiene todos los símbolos de un mercado."""
    profiles = _load_profiles()
    market_data = profiles.get("markets", {}).get(market, {})
    symbols_data = market_data.get("symbols", {})

    if active_only:
        return [s for s, data in symbols_data.items() if data.get("active", True)]
    return list(symbols_data.keys())

def reload_profiles():
    """Recarga los perfiles desde el archivo (útil para cambios en vivo)."""
    global _CACHE
    _CACHE = None
    return _load_profiles()
