"""Scheduled jobs — discovery, reports, optimization."""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from datetime import datetime

_alpha_log = logging.getLogger("alpha_discovery")

try:
    from discovery_agent import run_discovery as _alpha_run_discovery
    from strategy_injector import save_strategies as _alpha_save_strategies
    _ALPHA_AVAILABLE = True
except ImportError:
    _ALPHA_AVAILABLE = False

try:
    import telegram_client as tg
except Exception:
    tg = None


def _alpha_discovery_job():
    """Analiza patrones y actualiza estrategias descubiertas."""
    if not _ALPHA_AVAILABLE:
        return
    try:
        _alpha_log.info("[Alpha Discovery] Iniciando análisis...")
        strategies = _alpha_run_discovery()
        if strategies:
            _alpha_save_strategies(strategies)
            _alpha_log.info(f"[Alpha Discovery] ✅ {len(strategies)} estrategias actualizadas.")
            try:
                if tg:
                    n = len(strategies)
                    best = max(strategies,
                               key=lambda s: s.get("win_rate", 0),
                               default=None)
                    msg = f"🔬 Alpha Discovery — {n} estrategias\n"
                    if best:
                        msg += (
                            f"Mejor: {best.get('symbol', '?')} "
                            f"WR={best.get('win_rate', 0):.0%} "
                            f"avg={best.get('avg_pnl', 0):+.1%}"
                        )
                    tg.send_message(msg)
            except Exception:
                pass
    except Exception as e:
        _alpha_log.warning(f"[Alpha Discovery] Error: {e}")


def _weekly_report_job():
    """Genera reporte semanal (lunes 8:00 UTC)."""
    try:
        from weekly_report import generate_report
        generate_report(send_telegram=True)
    except Exception as e:
        _alpha_log.warning(f"[Weekly Report] Error: {e}")


def _nightly_optimization_job():
    """Optimización nocturna de parámetros (00:00 UTC)."""
    # auto_optimizer.py eliminado — job desactivado hasta reimplementar
    _alpha_log.warning("[Optimization] auto_optimizer no disponible — skipped")


def validate_sentiment_sources():
    """Valida disponibilidad de fuentes de sentimiento."""
    try:
        import yfinance
        return True
    except Exception:
        return False


__all__ = [
    "_alpha_discovery_job",
    "_weekly_report_job",
    "_nightly_optimization_job",
    "validate_sentiment_sources",
]
