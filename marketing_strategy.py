"""
marketing_strategy.py — Análisis de sentimiento comunitario para marketing

Analiza tendencias en Reddit/GitHub para identificar:
- Sectores que están trending
- Tickers con mayor actividad comunitaria
- Narrativas de inversión actuales

Se ejecuta 1x cada 4 horas (sin costo de tokens de Claude).
"""

import sys
from pathlib import Path
from typing import Dict, List

# Agregar MCP_INTEGRACIONES al sys.path dinámicamente
MCP_PATH = Path(__file__).parent.parent / "MCP_INTEGRACIONES"
if str(MCP_PATH) not in sys.path:
    sys.path.insert(0, str(MCP_PATH))

try:
    from yahoo_finance_client import obtener_sectores_mercado
except (ImportError, TypeError):
    # TypeError si Python 3.9 encuentra sintaxis type hints incompatible (list[str] | None)
    obtener_sectores_mercado = None

try:
    from reddit_client import buscar_reddit
except (ImportError, TypeError):
    buscar_reddit = None

from config import WATCHLISTS


def generar_reporte_marketing() -> Dict:
    """
    Retorna un reporte de tendencias comunitarias para marketing.

    {
        "sectores_calientes": [{"sector": "Tecnología", "variacion_pct": 2.3}, ...],
        "tickers_trending": ["AAPL", "NVDA", ...],
        "sentimiento_general": "ALCISTA" | "BAJISTA" | "MIXTO",
        "narrativas": ["IA revolucionaria", "Fed baja tasas", ...],
    }
    """
    reporte = {
        "sectores_calientes": [],
        "tickers_trending": [],
        "sentimiento_general": "MIXTO",
        "narrativas": [],
    }

    # 1. Sectores en alza (Yahoo Finance)
    if obtener_sectores_mercado:
        try:
            sectores = obtener_sectores_mercado()
            # Top 3 sectores con mayor alza
            for s in sectores[:3]:
                reporte["sectores_calientes"].append({
                    "sector": s.get("sector", ""),
                    "variacion_pct": s.get("variacion_pct", 0),
                })
        except Exception:
            pass

    # 2. Tickers trending (búsqueda en Reddit)
    if buscar_reddit:
        ticker_menciones = {}  # {ticker: count}
        narrativas_set = set()

        # Buscar en watchlist USA
        for ticker in WATCHLISTS.get("usa", [])[:10]:  # Limitar a 10 para no saturar
            try:
                for subreddit in ["investing", "stocks", "StockMarket"]:
                    posts = buscar_reddit(subreddit, ticker, limite=5)
                    if isinstance(posts, list):
                        validos = [p for p in posts if p.get("incluir_en_analisis", False)]
                        if validos:
                            ticker_menciones[ticker] = ticker_menciones.get(ticker, 0) + len(validos)
                            # Extraer títulos como narrativas
                            for post in validos:
                                titulo = post.get("titulo", "")
                                if len(titulo) > 10:
                                    narrativas_set.add(titulo[:80])  # Limitar longitud
            except Exception:
                continue

        # Top tickers trending
        trending = sorted(ticker_menciones.items(), key=lambda x: x[1], reverse=True)
        reporte["tickers_trending"] = [t[0] for t in trending[:5]]

        # Narrativas únicas
        reporte["narrativas"] = list(narrativas_set)[:5]

    # 3. Sentimiento general
    # Basado en sectores en alza vs caída
    if reporte["sectores_calientes"]:
        variaciones = [s.get("variacion_pct", 0) for s in reporte["sectores_calientes"]]
        if variaciones:
            promedio = sum(variaciones) / len(variaciones)
            if promedio > 1.0:
                reporte["sentimiento_general"] = "ALCISTA"
            elif promedio < -1.0:
                reporte["sentimiento_general"] = "BAJISTA"
            else:
                reporte["sentimiento_general"] = "MIXTO"

    return reporte
