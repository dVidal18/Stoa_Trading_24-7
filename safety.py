"""
safety.py — Circuit breakers, validación de decisiones IA y auditoría.

REGLAS OBLIGATORIAS (fuente de verdad: config.py > este archivo > CLAUDE.md):
  - Confianza mínima: 60%  (AI_MIN_CONFIDENCE en config.py)
  - Solo BUY | SELL | HOLD  — sistema long-only, SHORT nunca es acción de apertura
  - Drawdown diario máx: configurable por mercado (RISK_RULES['daily_drawdown_limit_by_market'])
  -   default -3% | crypto -12% | asia -4%
  - Máx 10 trades/día por mercado  (RISK_RULES['max_trades_per_day'])
  - Máx 3 posiciones abiertas simultáneas  (RISK_RULES['max_open_positions'])
  - Máx $20,000 por orden / 20% del capital por posición
  - Riesgo por trade: 1% del capital | R:R mínimo 2:1
  - Score mínimo para operar: definido por REGIME_THRESHOLDS (config.py)
  - validate_ai_decision acepta campos opcionales: take_profit, stop_loss, trade_mode
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime

from config import AI_MIN_CONFIDENCE, EXPLORATION_CONFIG, LOG_FILE, RISK_RULES, TRADING_MODE

# ── Acciones válidas ───────────────────────────────────────────────────────────
ALLOWED_ACTIONS = {"BUY", "SELL", "HOLD"}


# ── Circuit Breaker por mercado ────────────────────────────────────────────────
class CircuitBreaker:
    """
    Controla si un mercado puede operar.

    Dispara (bloquea) si:
      - Drawdown diario supera RISK_RULES['daily_drawdown_limit'] (-3% según config.py)
      - Se alcanzan RISK_RULES['max_trades_per_day'] (5 según config.py) trades en el día
      - Se llama manualmente kill()

    NOTA: los valores reales vienen de config.py — no hardcodear aquí.
    """

    def __init__(self, market: str):
        self.market        = market
        self.triggered     = False
        self.trigger_reason = ""
        self.notified      = False  # evita spam: solo notifica Telegram 1 vez por activación
        self.daily_trades  = 0
        self.start_value   = None   # valor del portafolio al inicio del día
        self.trade_date    = date.today()

    def _reset_if_new_day(self):
        today = date.today()
        if today != self.trade_date:
            self.daily_trades = 0
            self.start_value  = None
            self.trade_date   = today
            self.notified     = False  # reset diario para todos los casos
            # Reset automático del circuit breaker por drawdown al nuevo día
            if self.triggered and "drawdown" in self.trigger_reason:
                self.triggered      = False
                self.trigger_reason = ""

    def check(self, current_portfolio_value: float) -> tuple:
        """
        Retorna (puede_operar: bool, mensaje: str).
        Debe llamarse antes de cada ciclo de análisis.
        """
        self._reset_if_new_day()

        if self.triggered:
            return False, f"🔴 KILL SWITCH [{self.market}]: {self.trigger_reason}"

        # Registrar valor inicial del día
        if self.start_value is None:
            self.start_value = current_portfolio_value

        # Verificar drawdown diario (límite por mercado — crypto usa umbral más amplio)
        _dd_by_market = RISK_RULES.get("daily_drawdown_limit_by_market", {})
        _dd_limit     = _dd_by_market.get(self.market, RISK_RULES["daily_drawdown_limit"])
        if self.start_value > 0:
            daily_return = (current_portfolio_value - self.start_value) / self.start_value
            if daily_return < -_dd_limit:
                self.triggered      = True
                self.trigger_reason = f"drawdown {daily_return:.1%}"
                return False, (
                    f"🚨 CIRCUIT BREAKER [{self.market}]: "
                    f"drawdown diario {daily_return:.1%} supera límite "
                    f"-{_dd_limit:.0%}"
                )

        # Verificar límite de trades diarios
        if self.daily_trades >= RISK_RULES["max_trades_per_day"]:
            return False, (
                f"⛔ [{self.market}] Límite de "
                f"{RISK_RULES['max_trades_per_day']} trades/día alcanzado"
            )

        return True, "✅ OK"

    def register_trade(self):
        """Llamar después de cada orden ejecutada."""
        self.daily_trades += 1

    def kill(self, reason: str = "manual"):
        """Kill switch manual de emergencia."""
        self.triggered      = True
        self.trigger_reason = reason
        print(f"🔴 KILL SWITCH [{self.market}]: {reason}")


# ── Validación de decisiones de Haiku ─────────────────────────────────────────
def validate_ai_decision(raw: str, has_open_position: bool = False) -> tuple:
    """
    Valida el JSON devuelto por Haiku/Sonnet.

    Retorna (decision_dict | None, mensaje: str).

    Reglas:
      - JSON válido con campos: action, reason, confidence
      - action en {BUY, SELL, HOLD}
      - confidence >= AI_MIN_CONFIDENCE (0.65)
      - reason no vacío
      - SELL solo válido si has_open_position=True (sistema long-only)
      - Campos opcionales preservados: take_profit, stop_loss, trade_mode

    Extracción robusta:
      - Intenta limpiar markdown (```json...```)
      - Si falla, busca {..} con regex (tolera truncamiento)
      - Si aún falla, retorna error
    """
    d = None

    # INTENTO 1: Limpieza agresiva de markdown
    try:
        clean = raw.strip()
        # Remover todas las variantes de markdown code blocks
        clean = re.sub(r'```(json)?\s*', '', clean)
        clean = clean.strip()
        d = json.loads(clean)
    except Exception:
        pass

    # INTENTO 2: Búsqueda regex de {...} si intento 1 falló
    # Esto tolera respuestas truncadas tipo: ```json\n{"action":"HOLD",...truncado
    if d is None:
        try:
            json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', raw, re.DOTALL)
            if json_match:
                json_str = json_match.group(0)
                d = json.loads(json_str)
        except Exception:
            pass

    # Si ambos intentos fallaron, retornar error
    if d is None:
        return None, f"❌ JSON inválido: '{raw[:80]}'"

    missing = {"action", "reason", "confidence"} - set(d.keys())
    if missing:
        return None, f"❌ Campos faltantes: {missing}"

    action = str(d.get("action", "")).upper()
    if action not in ALLOWED_ACTIONS:
        return None, f"❌ Acción inválida: '{action}' — solo BUY | SELL | HOLD"
    d["action"] = action

    # Sistema long-only: SELL solo permitido si hay posición abierta
    if action == "SELL" and not has_open_position:
        return None, (
            "⚠️  SELL bloqueado — sistema long-only: no hay posición abierta para cerrar. "
            "Forzando HOLD."
        )

    try:
        conf = float(d["confidence"])
    except (TypeError, ValueError):
        return None, "❌ 'confidence' debe ser un número entre 0 y 1"

    if conf < AI_MIN_CONFIDENCE:
        return None, (
            f"⚠️  Confianza {conf:.0%} < mínimo {AI_MIN_CONFIDENCE:.0%} — HOLD forzado"
        )

    if not str(d.get("reason", "")).strip():
        return None, "❌ El campo 'reason' no puede estar vacío"

    d["confidence"] = conf

    # Preservar campos opcionales de strategy_mode si vienen en el JSON
    # (take_profit, stop_loss, trade_mode pueden ser inyectados antes de validar)
    for optional in ("take_profit", "stop_loss", "trade_mode"):
        if optional in d:
            try:
                if optional in ("take_profit", "stop_loss"):
                    d[optional] = float(d[optional])
            except (TypeError, ValueError):
                d.pop(optional, None)   # descartar si no es parseable

    return d, "✅ OK"


# ── Validación de órdenes ──────────────────────────────────────────────────────
def validate_order(
    symbol: str,
    qty: int,
    price: float,
    cash: float,
    total_value: float,
    open_positions: int,
) -> tuple:
    """
    Verifica que una orden cumple las reglas de riesgo (CLAUDE.md CAPA 2).

    Retorna (es_válida: bool, mensaje: str).
    """
    if qty <= 0:
        return False, "❌ qty debe ser > 0"

    order_value = qty * price

    if order_value > RISK_RULES["max_order_usd"]:
        return False, (
            f"❌ ${order_value:,.2f} supera límite de "
            f"${RISK_RULES['max_order_usd']:,.0f} por orden"
        )

    if total_value > 0:
        position_pct = order_value / total_value
        if position_pct > RISK_RULES["max_position_pct"]:
            return False, (
                f"❌ Posición {position_pct:.0%} supera límite de "
                f"{RISK_RULES['max_position_pct']:.0%} del capital"
            )

    if order_value > cash:
        return False, (
            f"❌ Capital insuficiente: necesitas ${order_value:,.0f}, "
            f"disponible ${cash:,.0f}"
        )

    max_pos = (EXPLORATION_CONFIG["max_positions_per_market"]
               if TRADING_MODE == "exploration"
               else RISK_RULES["max_open_positions"])
    if open_positions >= max_pos:
        return False, (
            f"❌ Máximo {max_pos} posiciones abiertas por mercado"
        )

    return True, "✅ OK"


# ── Audit Logger ───────────────────────────────────────────────────────────────
class AuditLogger:
    """
    Guarda CADA evento en logs/trading_audit.jsonl (CLAUDE.md CAPA 5).

    Tipos de eventos: DECISION, ORDER_EXECUTED, ORDER_BLOCKED,
                      ORDER_EXECUTION_FAILED, CIRCUIT_BREAKER, ERROR
    """

    def __init__(self):
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

    def _write(self, event_type: str, data: dict):
        entry = {
            "timestamp":  datetime.utcnow().isoformat() + "Z",
            "event_type": event_type,
            **data,
        }
        with open(LOG_FILE, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def decision(self, market, symbol, action, reason, confidence, price):
        self._write("DECISION", dict(
            market=market, symbol=symbol, action=action,
            reason=reason, confidence=confidence, price=price,
        ))

    def order_executed(self, market, symbol, action, qty, price, order_id=""):
        self._write("ORDER_EXECUTED", dict(
            market=market, symbol=symbol, action=action,
            qty=qty, price=price, value_usd=round(qty * price, 2),
            order_id=order_id,
        ))

    def order_blocked(self, market, symbol, reason):
        self._write("ORDER_BLOCKED", dict(
            market=market, symbol=symbol, reason=reason,
        ))

    def order_execution_failed(self, market, symbol, action, qty, price, reason):
        """Registra cuando una orden se ejecutó pero falló post-ejecución (BD, webhook, etc)."""
        self._write("ORDER_EXECUTION_FAILED", dict(
            market=market, symbol=symbol, action=action,
            qty=qty, price=price, value_usd=round(qty * price, 2),
            reason=reason,
        ))

    def circuit_breaker(self, market, reason):
        self._write("CIRCUIT_BREAKER", dict(market=market, reason=reason))

    def error(self, market, symbol, error):
        self._write("ERROR", dict(market=market, symbol=symbol, error=str(error)))

    def log(self, event_type: str, label: str, data: str):
        self._write(event_type.upper(), dict(label=label, data=data))


# ── Instancias globales ────────────────────────────────────────────────────────
circuit_breakers = {m: CircuitBreaker(m) for m in ["usa", "asia", "europe", "crypto", "forex"]}
audit_logger     = AuditLogger()
