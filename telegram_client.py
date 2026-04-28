"""
telegram_client.py — Bot bidireccional Telegram para STOA Trading.
- Envía alertas al celular (trades, errores, circuit breakers)
- Recibe comandos desde el celular (/estado, /stop, etc.)
Usa la API HTTP de Telegram directamente (sin librerías externas).
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime
from typing import Callable, Optional

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID", "")
_BASE_URL  = f"https://api.telegram.org/bot{_BOT_TOKEN}"

# ── Envío de mensajes ──────────────────────────────────────────────────────────

def _send(text: str, parse_mode: str = "Markdown") -> bool:
    """Envía un mensaje. Retorna False silenciosamente si falla."""
    if not _BOT_TOKEN or not _CHAT_ID:
        return False
    try:
        r = requests.post(
            f"{_BASE_URL}/sendMessage",
            json={"chat_id": _CHAT_ID, "text": text, "parse_mode": parse_mode},
            timeout=8,
        )
        return r.status_code == 200
    except Exception as e:
        logger.warning(f"Telegram send error: {e}")
        return False


def send_startup() -> bool:
    """Envía startup solo si el bot no se reinició en los últimos 5 minutos."""
    import os, json
    stamp_file = os.path.join(os.path.dirname(__file__), "logs", ".last_startup")
    now = time.time()
    try:
        with open(stamp_file) as f:
            last = float(f.read().strip())
        if now - last < 300:  # menos de 5 min → no spam
            logger.info("Startup suprimido — reinicio reciente (< 5 min)")
            return True
    except Exception:
        pass
    try:
        os.makedirs(os.path.dirname(stamp_file), exist_ok=True)
        with open(stamp_file, "w") as f:
            f.write(str(now))
    except Exception:
        pass
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    return _send(
        f"🚀 *STOA Trading iniciado*\n`{ts}`\n\n"
        f"Comandos disponibles:\n"
        f"/estado — resumen del portafolio\n"
        f"/posiciones — posiciones abiertas\n"
        f"/mercados — mercados activos\n"
        f"/stop \[mercado\] — kill switch\n"
        f"/ayuda — lista completa"
    )


def send_trade(market: str, symbol: str, action: str, qty,
               price: float, confidence: float, reason: str) -> bool:
    emoji = "🟢" if action == "BUY" else "🔴"
    ts    = datetime.utcnow().strftime("%H:%M UTC")
    msg = (
        f"{emoji} *{action} ejecutado* — `{symbol}` [{market.upper()}]\n"
        f"*Precio:* ${price:.2f}  *Qty:* {qty}  *Conf:* {confidence:.0%}\n"
        f"_{reason[:200]}_\n`{ts}`"
    )
    return _send(msg)


def send_circuit_breaker(market: str, reason: str) -> bool:
    ts = datetime.utcnow().strftime("%H:%M UTC")
    return _send(f"🛑 *Circuit Breaker* — {market.upper()}\n_{reason}_\n`{ts}`")


def send_error(context: str, error: str) -> bool:
    ts = datetime.utcnow().strftime("%H:%M UTC")
    return _send(f"⚠️ *Error* — {context}\n`{error[:300]}`\n`{ts}`")


# ── Polling bidireccional ──────────────────────────────────────────────────────

def _get_updates(offset: int, timeout: int = 8) -> list:
    """Short polling: espera hasta `timeout` segundos por nuevos mensajes."""
    if not _BOT_TOKEN:
        return []
    try:
        r = requests.get(
            f"{_BASE_URL}/getUpdates",
            params={"offset": offset, "timeout": timeout, "allowed_updates": ["message"]},
            timeout=timeout + 3,
        )
        if r.status_code == 200:
            return r.json().get("result", [])
    except Exception as e:
        logger.warning(f"Telegram polling error: {e}")
    return []


def start_polling(command_handler: Callable[[str, list], Optional[str]]) -> None:
    """
    Inicia polling en un hilo daemon.
    Cuando llega un mensaje del chat autorizado, llama a:
        command_handler(comando, args) → respuesta str o None
    Solo acepta mensajes del CHAT_ID configurado en .env (seguridad).
    """
    if not _BOT_TOKEN or not _CHAT_ID:
        logger.warning("Telegram polling no iniciado — credenciales no configuradas")
        return

    def _poll_loop():
        offset = 0
        backoff = 5  # segundos de espera en error, con incremento exponencial
        print(f"[Telegram] Polling iniciado. CHAT_ID esperado: '{_CHAT_ID}'", flush=True)
        logger.info("Telegram polling iniciado")
        while True:
            try:
                updates = _get_updates(offset)
                backoff = 5  # reset backoff tras éxito
                for update in updates:
                    offset = update["update_id"] + 1
                    msg = update.get("message", {})
                    chat_id = str(msg.get("chat", {}).get("id", ""))
                    text    = msg.get("text", "").strip()

                    print(f"[Telegram] Mensaje recibido: chat_id='{chat_id}' texto='{text}' (esperado='{_CHAT_ID}' match={chat_id == str(_CHAT_ID)})", flush=True)

                    # Seguridad: solo procesar mensajes del chat autorizado
                    if chat_id != str(_CHAT_ID):
                        print(f"[Telegram] ⚠️  CHAT_ID no coincide — ignorando. Actualiza .env: TELEGRAM_CHAT_ID={chat_id}", flush=True)
                        continue
                    if not text.startswith("/"):
                        continue

                    parts   = text.split()
                    command = parts[0].lower().lstrip("/")
                    args    = parts[1:]

                    try:
                        response = command_handler(command, args)
                        if response:
                            _send(response)
                    except Exception as e:
                        logger.error(f"Command handler error: {e}")
                        _send(f"⚠️ Error procesando comando: `{e}`")

            except Exception as e:
                logger.warning(f"Polling loop error: {e}")
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)  # backoff exponencial, máx 60s
                continue

    t = threading.Thread(target=_poll_loop, daemon=True, name="telegram-polling")
    t.start()
    logger.info("Telegram polling thread iniciado")


# Alias público para uso externo (ej. weekly_report.py)
send_message = _send


if __name__ == "__main__":
    ok = _send("✅ Telegram conectado correctamente!")
    print("Mensaje enviado" if ok else "Error — revisa BOT_TOKEN y CHAT_ID en .env")
