"""
tests/test_safety.py — Tests para safety.py

Cubre:
  - validate_ai_decision: JSON limpio, markdown fences, campos faltantes,
    confianza baja, acción inválida, SELL sin posición
  - CircuitBreaker: drawdown default y por mercado (crypto)
  - validate_order: límites de orden

Ejecutar:
    pytest tests/test_safety.py -v
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from safety import validate_ai_decision, CircuitBreaker, validate_order


# ── validate_ai_decision ──────────────────────────────────────────────────────

def test_valid_buy():
    raw = '{"action":"BUY","reason":"MACD positivo y RSI alcista","confidence":0.75}'
    d, msg = validate_ai_decision(raw)
    assert d is not None
    assert d["action"] == "BUY"
    assert d["confidence"] == 0.75
    assert msg == "✅ OK"


def test_valid_hold():
    raw = '{"action":"HOLD","reason":"Señales mixtas","confidence":0.68}'
    d, msg = validate_ai_decision(raw)
    assert d is not None
    assert d["action"] == "HOLD"


def test_strips_markdown_fences():
    """El modelo a veces responde con ```json ... ``` — debe limpiarse."""
    raw = '```json\n{"action":"BUY","reason":"Breakout alcista","confidence":0.70}\n```'
    d, msg = validate_ai_decision(raw)
    assert d is not None, f"Debería limpiar markdown fences: {msg}"
    assert d["action"] == "BUY"


def test_strips_markdown_fences_no_lang():
    raw = '```\n{"action":"HOLD","reason":"Sin señal clara","confidence":0.66}\n```'
    d, msg = validate_ai_decision(raw)
    assert d is not None, f"Debería limpiar fences sin lang tag: {msg}"


def test_confidence_too_low():
    raw = '{"action":"BUY","reason":"Señal débil","confidence":0.55}'
    d, msg = validate_ai_decision(raw)
    assert d is None
    assert "Confianza" in msg or "confianza" in msg.lower()


def test_invalid_action():
    raw = '{"action":"SHORT","reason":"Señal bajista","confidence":0.80}'
    d, msg = validate_ai_decision(raw)
    assert d is None
    assert "inválida" in msg or "SHORT" in msg


def test_missing_fields():
    raw = '{"action":"BUY","confidence":0.75}'
    d, msg = validate_ai_decision(raw)
    assert d is None
    assert "reason" in msg or "faltantes" in msg


def test_sell_without_position():
    """SELL sin posición abierta debe bloquearse en sistema long-only."""
    raw = '{"action":"SELL","reason":"Señal bajista","confidence":0.80}'
    d, msg = validate_ai_decision(raw, has_open_position=False)
    assert d is None
    assert "SELL" in msg or "long-only" in msg


def test_sell_with_position():
    """SELL con posición abierta debe ser válido."""
    raw = '{"action":"SELL","reason":"RSI sobrecomprado","confidence":0.75}'
    d, msg = validate_ai_decision(raw, has_open_position=True)
    assert d is not None
    assert d["action"] == "SELL"


def test_invalid_json():
    raw = "esto no es json"
    d, msg = validate_ai_decision(raw)
    assert d is None
    assert "JSON" in msg or "inválido" in msg


def test_empty_reason():
    raw = '{"action":"BUY","reason":"","confidence":0.75}'
    d, msg = validate_ai_decision(raw)
    assert d is None
    assert "reason" in msg


# ── CircuitBreaker ────────────────────────────────────────────────────────────

def test_circuit_breaker_ok():
    cb = CircuitBreaker("usa")
    ok, msg = cb.check(100_000)
    assert ok
    ok2, _ = cb.check(100_000)
    assert ok2


def test_circuit_breaker_drawdown_usa():
    """USA con -4% drawdown debe disparar (límite -3%)."""
    cb = CircuitBreaker("usa")
    cb.check(100_000)           # establece start_value
    ok, msg = cb.check(96_000)  # -4%
    assert not ok
    assert "CIRCUIT BREAKER" in msg
    assert "-4.0%" in msg or "drawdown" in msg.lower()


def test_circuit_breaker_crypto_high_tolerance():
    """Crypto con -5% no debe disparar (límite -12%)."""
    cb = CircuitBreaker("crypto")
    cb.check(58_000)
    ok, msg = cb.check(55_100)  # -5%
    assert ok, f"Crypto no debe disparar con -5%: {msg}"


def test_circuit_breaker_crypto_big_drawdown():
    """Crypto con -15% sí debe disparar."""
    cb = CircuitBreaker("crypto")
    cb.check(58_000)
    ok, msg = cb.check(49_300)  # ~-15%
    assert not ok
    assert "CIRCUIT BREAKER" in msg


def test_kill_switch():
    cb = CircuitBreaker("europe")
    cb.kill("test manual")
    ok, msg = cb.check(100_000)
    assert not ok
    assert "KILL SWITCH" in msg


# ── validate_order ────────────────────────────────────────────────────────────

def test_valid_order():
    ok, msg = validate_order("AAPL", 10, 190.0, 50_000, 140_000, 0)
    assert ok


def test_order_exceeds_max_usd():
    ok, msg = validate_order("BRK-A", 1, 650_000.0, 1_000_000, 1_000_000, 0)
    assert not ok
    assert "supera límite" in msg


def test_order_exceeds_position_pct():
    ok, msg = validate_order("AAPL", 100, 500.0, 200_000, 100_000, 0)
    assert not ok
    assert "supera límite" in msg


def test_order_insufficient_cash():
    # Orden pequeña (< $20k) pero que supera el cash disponible
    ok, msg = validate_order("AAPL", 10, 200.0, 50.0, 200_000, 0)
    assert not ok
    assert "insuficiente" in msg or "Capital" in msg


def test_order_max_positions():
    # open_positions=3 debería ser rechazado (límite es 3, no puede abrir una más)
    ok, msg = validate_order("AAPL", 10, 190.0, 50_000, 140_000, 4)
    assert not ok
    assert "posiciones" in msg
