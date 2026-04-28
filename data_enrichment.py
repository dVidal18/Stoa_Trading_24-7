"""
data_enrichment.py — Módulo puente hacia MCP_INTEGRACIONES

Inyecta contexto de mercado (índices, sectores, sentimiento comunitario,
insider activity, earnings surprises, Google Trends) en el análisis del agente.
Maneja errores silenciosamente si faltan API keys o dependencias.

Caché en memoria (1 hora) para reducir llamadas API en ciclos de 15 min.
"""

import sys
import json
import logging
from datetime import datetime
from pathlib import Path

# Agregar MCP_INTEGRACIONES al sys.path dinámicamente
MCP_PATH = Path(__file__).parent.parent / "MCP_INTEGRACIONES"
if str(MCP_PATH) not in sys.path:
    sys.path.insert(0, str(MCP_PATH))

# Agregar Alpha_Discovery_Agent al sys.path para inyección de estrategias
_ALPHA_PATH = Path(__file__).parent.parent / "Alpha_Discovery_Agent"
if str(_ALPHA_PATH) not in sys.path:
    sys.path.insert(0, str(_ALPHA_PATH))

try:
    from yahoo_finance_client import resumen_yahoo_para_agente, obtener_sectores_mercado
except (ImportError, TypeError):
    resumen_yahoo_para_agente = None
    obtener_sectores_mercado = None

try:
    from github_client import buscar_repos_github
except (ImportError, TypeError):
    buscar_repos_github = None

try:
    from reddit_client import buscar_reddit
except (ImportError, TypeError):
    buscar_reddit = None

try:
    from enhanced_context_builder_stoa import STOA_V2_Integration
    _enricher = STOA_V2_Integration()
except Exception:
    _enricher = None

try:
    from news_sentiment_fetcher import (
        get_news_sentiment,
        get_options_sentiment,
        get_analyst_ratings,
    )
    _news_fetcher_available = True
except (ImportError, ModuleNotFoundError, TypeError):
    _news_fetcher_available = False


def get_enricher():
    """Retorna la instancia global del enricher para compartir con main_scheduler."""
    return _enricher

try:
    from strategy_injector import get_alpha_context as _get_alpha_context
except (ImportError, Exception):
    _get_alpha_context = None

# ── Caché en memoria ───────────────────────────────────────────────────────────
_MACRO_TTL  = 3600   # 1 hora — macro/índices no cambian tan rápido
_SYMBOL_TTL = 3600   # 1 hora — insider/earnings/trends/reddit

_macro_cache: dict = {}      # cache_key -> (datetime, str)
_symbol_cache: dict = {}     # symbol -> (datetime, str)
_sentiment_cache: dict = {}  # symbol -> (datetime, (polarity, vol_factor))


def _cache_valid(cache: dict, key: str, ttl: int) -> bool:
    if key not in cache:
        return False
    ts, _ = cache[key]
    return (datetime.now() - ts).total_seconds() < ttl


# ── Contexto macro ─────────────────────────────────────────────────────────────

def get_macro_context() -> str:
    """
    Obtiene contexto macro: índices globales + sectores líderes + macro trends.
    Se llama 1x por ciclo para evitar saturar el prompt. Cacheado 1 hora.
    """
    cache_key = "macro"
    if _cache_valid(_macro_cache, cache_key, _MACRO_TTL):
        return _macro_cache[cache_key][1]

    parts = []

    # Yahoo Finance: índices + sectores
    if resumen_yahoo_para_agente:
        try:
            parts.append(resumen_yahoo_para_agente())
        except Exception:
            pass

    # Google Trends: señales macro (recesión, crash, inflación…)
    if _enricher:
        try:
            macro_trends = _enricher._trends.get_market_trends()
            anomalies = [
                kw for kw, td in macro_trends.items()
                if td.get("is_anomaly") and td.get("is_rising")
            ]
            if anomalies:
                parts.append(
                    "\n**Macro Google Trends (anomalías activas):** "
                    + ", ".join(f"'{kw}'" for kw in anomalies)
                    + " — búsquedas sobre riesgo macro en alza."
                )
        except Exception:
            pass

    result = "\n".join(parts)
    _macro_cache[cache_key] = (datetime.now(), result)
    return result


# ── Contexto por símbolo ───────────────────────────────────────────────────────

def get_symbol_context(symbol: str) -> str:
    """
    Obtiene contexto específico del símbolo:
      - Sentimiento Reddit + repos GitHub
      - Insider activity (OpenInsider scraping)
      - Earnings surprise (EPS beat/miss vs consenso)
      - Google Trends (demanda/búsquedas del símbolo)

    Cacheado 1 hora por símbolo para no re-fetchear en cada ciclo de 15 min.
    """
    if _cache_valid(_symbol_cache, symbol, _SYMBOL_TTL):
        return _symbol_cache[symbol][1]

    lineas = []

    # ── Reddit ────────────────────────────────────────────────────────────────
    subreddits = ["investing", "stocks", "StockMarket"]
    reddit_results = []

    for subreddit in subreddits:
        if not buscar_reddit:
            continue
        try:
            posts = buscar_reddit(subreddit, symbol, limite=3)
            if isinstance(posts, list):
                validos = [p for p in posts if p.get("incluir_en_analisis", False)]
                reddit_results.extend(validos)
        except Exception:
            continue

    # ── GitHub ────────────────────────────────────────────────────────────────
    github_results = []
    if buscar_repos_github:
        try:
            repos = buscar_repos_github(f"{symbol} trading stock analysis", max_results=3)
            if isinstance(repos, list):
                github_results = repos
        except Exception:
            pass

    if reddit_results or github_results:
        lineas.append(f"\n### Análisis comunitario para {symbol}\n")
        if reddit_results:
            lineas.append("**Reddit (r/investing, r/stocks, r/StockMarket):**")
            for post in reddit_results[:3]:
                lineas.append(
                    f"- {post.get('titulo', '')} ({post.get('upvotes', 0)} upvotes)"
                )
        if github_results:
            lineas.append("\n**GitHub (librerías técnicas relevantes):**")
            for repo in github_results[:2]:
                lineas.append(
                    f"- {repo.get('nombre', '')} ({repo.get('estrellas', 0)} estrellas)"
                )

    # ── Insider Activity ──────────────────────────────────────────────────────
    if _enricher:
        try:
            insider = _enricher._insider.get_insider_signal(symbol)
            if (
                insider
                and insider.get("signal") not in ("NEUTRAL", None)
                and insider.get("confidence", 0) >= 0.7
            ):
                strength    = float(insider.get('strength',   0.0) or 0.0)
                confidence  = float(insider.get('confidence', 0.0) or 0.0)
                buy_count   = int(insider.get('buy_count',  0) or 0)
                sell_count  = int(insider.get('sell_count', 0) or 0)
                signal_lbl  = insider.get('signal') or 'N/A'
                reasoning   = insider.get('reasoning') or ''
                lineas.append(
                    f"\n**Insider Activity ({symbol}):** {signal_lbl} "
                    f"| strength: {strength:.2f} "
                    f"| confianza: {confidence:.0%} "
                    f"| {buy_count} compras / "
                    f"{sell_count} ventas internas "
                    f"— {reasoning}"
                )
        except Exception:
            pass

        # ── Earnings Surprise ─────────────────────────────────────────────────
        try:
            earnings = _enricher._earnings.get_earnings_signal(symbol)
            if (
                earnings
                and earnings.get("signal") not in ("NEUTRAL", None)
                and earnings.get("confidence", 0) >= 0.7
            ):
                beat_pct   = float(earnings.get('beat_pct',   0.0) or 0.0)
                confidence = float(earnings.get('confidence', 0.0) or 0.0)
                signal_lbl = earnings.get('signal') or 'N/A'
                reasoning  = earnings.get('reasoning') or ''
                lineas.append(
                    f"\n**Earnings Surprise ({symbol}):** {signal_lbl} "
                    f"| {beat_pct:+.1f}% vs consenso "
                    f"| confianza: {confidence:.0%} "
                    f"— {reasoning}"
                )
        except Exception:
            pass

        # ── Google Trends ─────────────────────────────────────────────────────
        try:
            trends = _enricher._trends.get_trend_signal(symbol)
            if (
                trends
                and trends.get("signal") not in ("NEUTRAL", None)
                and trends.get("confidence", 0) >= 0.3
            ):
                strength   = float(trends.get('strength', 0.0) or 0.0)
                signal_lbl = trends.get('signal') or 'N/A'
                reasoning  = trends.get('reasoning') or ''
                lineas.append(
                    f"\n**Google Trends ({symbol}):** {signal_lbl} "
                    f"| strength: {strength:.2f} "
                    f"— {reasoning}"
                )
        except Exception:
            pass

    # ── Alpha Discovery Strategies ────────────────────────────────────────────
    if _get_alpha_context:
        try:
            alpha = _get_alpha_context(symbol=symbol, market="")
            if alpha:
                lineas.append(alpha)
        except Exception:
            pass

    result = "\n".join(lineas)
    _symbol_cache[symbol] = (datetime.now(), result)
    return result


# ── Sentiment inputs para SymbolScorer ─────────────────────────────────────────

_BULLISH_WORDS = {
    "bullish", "buy", "long", "calls", "surge", "beat", "rally", "upgrade",
    "breakout", "growth", "strong", "upside", "positive", "outperform",
}
_BEARISH_WORDS = {
    "bearish", "sell", "short", "puts", "crash", "drop", "fall", "miss",
    "downgrade", "weak", "negative", "recession", "warning", "breakdown",
}


def get_sentiment_inputs(symbol: str) -> tuple:
    """
    Retorna (polarity, mention_volume_factor) para SymbolScorer.sentiment_score().

    polarity              : −1 a +1 (keywords alcistas vs bajistas en títulos Reddit)
    mention_volume_factor : 0 a 5   (upvotes totales normalizados)

    Cacheado 1 hora. Retorna (0.0, 0.0) si Reddit no está configurado.
    """
    if _cache_valid(_sentiment_cache, symbol, _SYMBOL_TTL):
        return _sentiment_cache[symbol][1]

    all_posts = []
    for subreddit in ["investing", "stocks", "StockMarket"]:
        if not buscar_reddit:
            break
        try:
            posts = buscar_reddit(subreddit, symbol, limite=5)
            if isinstance(posts, list):
                all_posts.extend(p for p in posts if p.get("incluir_en_analisis", False))
        except Exception:
            continue

    if not all_posts:
        result = (0.0, 0.0)
        _sentiment_cache[symbol] = (datetime.now(), result)
        return result

    total_upvotes = 0
    weighted_polarity = 0.0
    for post in all_posts:
        words = set(post.get("titulo", "").lower().split())
        bull = len(words & _BULLISH_WORDS)
        bear = len(words & _BEARISH_WORDS)
        upvotes = max(1, post.get("upvotes", 1))
        total_upvotes += upvotes
        if bull + bear > 0:
            weighted_polarity += ((bull - bear) / (bull + bear)) * upvotes

    polarity = max(-1.0, min(1.0, weighted_polarity / total_upvotes))
    mention_volume_factor = min(5.0, total_upvotes / 200.0)
    result = (polarity, mention_volume_factor)
    _sentiment_cache[symbol] = (datetime.now(), result)
    return result


def get_aggregated_sentiment(symbol: str) -> float:
    """
    Agregación multi-fuente de sentimiento: -15 a +15.

    Combina:
    - Reddit sentiment (polarity × 10 + mention_volume × 5) — hasta ±15
    - Financial news sentiment (Finnhub) — hasta ±15
    - Options market sentiment (put/call ratio) — hasta ±15
    - Analyst rating changes (upgrades/downgrades) — hasta ±15

    Retorna el promedio ponderado de todas las fuentes disponibles.
    Diseño conservador: sentimiento no supera técnico, solo confirma.
    """
    sources = []
    weights = []

    # Fuente 1: Reddit sentiment (original)
    try:
        polarity, mention_vol = get_sentiment_inputs(symbol)
        reddit_score = int(polarity * 10 + mention_vol * 5)
        reddit_score = max(-15, min(15, reddit_score))
        sources.append(reddit_score)
        weights.append(1.0)  # Baseline weight
    except Exception:
        pass

    # Fuente 2: Financial news (Finnhub)
    if _news_fetcher_available:
        try:
            news_score = get_news_sentiment(symbol)
            if news_score != 0.0:
                sources.append(news_score)
                weights.append(0.8)  # Slightly lower weight than Reddit (less reliable)
        except Exception:
            pass

    # Fuente 3: Options market sentiment
    if _news_fetcher_available:
        try:
            options_score = get_options_sentiment(symbol)
            if options_score != 0.0:
                sources.append(options_score)
                weights.append(0.9)  # Near-equal to Reddit (market-based)
        except Exception:
            pass

    # Fuente 4: Analyst ratings (future enhancement)
    # if _news_fetcher_available:
    #     try:
    #         analyst_score = get_analyst_ratings(symbol)
    #         if analyst_score != 0.0:
    #             sources.append(analyst_score)
    #             weights.append(0.7)
    #     except Exception:
    #         pass

    # Calcular promedio ponderado
    if not sources:
        return 0.0  # Neutral si no hay datos

    total_weight = sum(weights)
    weighted_sum = sum(s * w for s, w in zip(sources, weights))
    aggregated = weighted_sum / total_weight

    # Clamp a [-15, +15]
    aggregated = max(-15, min(15, aggregated))

    return aggregated


def log_sentiment_analysis(symbol: str, market: str) -> dict:
    """
    Registra análisis detallado de sentimiento a sentiment_debug.jsonl.

    Captura todas las fuentes de sentimiento y su contribución individual.
    Retorna un dict con los detalles para ser usado en logs de órdenes.

    Returns:
        dict: {
            "symbol": str,
            "aggregated_score": float,
            "sources": {
                "reddit": {...},
                "news": {...},
                "options": {...},
                ...
            },
            "primary_sources": list,  # Cuáles aportaron datos
        }
    """
    BASE_DIR = Path(__file__).parent
    SENTIMENT_LOG = BASE_DIR / "logs" / "sentiment_debug.jsonl"

    try:
        sentiment_details = {
            "timestamp": datetime.now().isoformat() + "Z",
            "symbol": symbol,
            "market": market,
            "sources": {},
        }

        # Recolectar datos de cada fuente
        # Fuente 1: Reddit
        try:
            polarity, mention_vol = get_sentiment_inputs(symbol)
            reddit_score = int(polarity * 10 + mention_vol * 5)
            reddit_score = max(-15, min(15, reddit_score))
            sentiment_details["sources"]["reddit"] = {
                "polarity": round(polarity, 2),
                "mention_volume": round(mention_vol, 2),
                "score": reddit_score,
                "available": polarity != 0.0 or mention_vol != 0.0,
            }
        except Exception:
            sentiment_details["sources"]["reddit"] = {"available": False, "score": 0}

        # Fuente 2: News (Finnhub)
        if _news_fetcher_available:
            try:
                news_score = get_news_sentiment(symbol)
                sentiment_details["sources"]["news"] = {
                    "score": round(news_score, 1),
                    "available": news_score != 0.0,
                }
            except Exception:
                sentiment_details["sources"]["news"] = {"available": False, "score": 0}
        else:
            sentiment_details["sources"]["news"] = {"available": False, "score": 0}

        # Fuente 3: Options
        if _news_fetcher_available:
            try:
                options_score = get_options_sentiment(symbol)
                sentiment_details["sources"]["options"] = {
                    "score": round(options_score, 1),
                    "available": options_score != 0.0,
                }
            except Exception:
                sentiment_details["sources"]["options"] = {"available": False, "score": 0}
        else:
            sentiment_details["sources"]["options"] = {"available": False, "score": 0}

        # Fuente 4: Insider Activity
        if _enricher:
            try:
                insider_data = _enricher.get_insider_signal(symbol)
                insider_score = 0
                if insider_data and insider_data.get("signal"):
                    signal = insider_data["signal"]
                    score_map = {
                        "STRONG_BUY": 15,
                        "MODERATE_BUY": 10,
                        "NEUTRAL": 0,
                        "MODERATE_SELL": -10,
                        "STRONG_SELL": -15,
                    }
                    insider_score = score_map.get(signal, 0)
                sentiment_details["sources"]["insider"] = {
                    "signal": insider_data.get("signal", "UNKNOWN") if insider_data else "N/A",
                    "score": insider_score,
                    "available": insider_data is not None,
                }
            except Exception:
                sentiment_details["sources"]["insider"] = {"available": False, "score": 0}
        else:
            sentiment_details["sources"]["insider"] = {"available": False, "score": 0}

        # Fuente 5: Earnings Surprise
        if _enricher:
            try:
                earnings_data = _enricher.get_earnings_signal(symbol)
                earnings_score = 0
                if earnings_data and earnings_data.get("signal"):
                    signal = earnings_data["signal"]
                    score_map = {
                        "STRONG_BEAT": 10,
                        "MODERATE_BEAT": 7,
                        "NEUTRAL": 0,
                        "MODERATE_MISS": -7,
                        "STRONG_MISS": -10,
                    }
                    earnings_score = score_map.get(signal, 0)
                sentiment_details["sources"]["earnings"] = {
                    "signal": earnings_data.get("signal", "UNKNOWN") if earnings_data else "N/A",
                    "score": earnings_score,
                    "available": earnings_data is not None,
                }
            except Exception:
                sentiment_details["sources"]["earnings"] = {"available": False, "score": 0}
        else:
            sentiment_details["sources"]["earnings"] = {"available": False, "score": 0}

        # Fuente 6: Google Trends
        if _enricher:
            try:
                trends_data = _enricher.get_trends_signal(symbol)
                trends_score = 0
                if trends_data and trends_data.get("signal"):
                    signal = trends_data["signal"]
                    score_map = {"BUY": 8, "WATCH": 2, "NEUTRAL": 0, "SELL": -8}
                    trends_score = score_map.get(signal, 0)
                sentiment_details["sources"]["trends"] = {
                    "signal": trends_data.get("signal", "UNKNOWN") if trends_data else "N/A",
                    "score": trends_score,
                    "available": trends_data is not None,
                }
            except Exception:
                sentiment_details["sources"]["trends"] = {"available": False, "score": 0}
        else:
            sentiment_details["sources"]["trends"] = {"available": False, "score": 0}

        # Calcular score agregado
        aggregated = get_aggregated_sentiment(symbol)
        sentiment_details["aggregated_score"] = round(aggregated, 2)

        # Identificar fuentes activas
        active_sources = [
            src for src, data in sentiment_details["sources"].items()
            if data.get("available", False)
        ]
        sentiment_details["active_sources"] = active_sources
        sentiment_details["source_count"] = len(active_sources)

        # Clasificación de sentimiento
        if aggregated >= 10:
            sentiment_details["sentiment_level"] = "VERY_BULLISH"
        elif aggregated >= 5:
            sentiment_details["sentiment_level"] = "BULLISH"
        elif aggregated > -5:
            sentiment_details["sentiment_level"] = "NEUTRAL"
        elif aggregated > -10:
            sentiment_details["sentiment_level"] = "BEARISH"
        else:
            sentiment_details["sentiment_level"] = "VERY_BEARISH"

        # Guardar a JSON Lines
        try:
            with open(SENTIMENT_LOG, "a") as f:
                f.write(json.dumps(sentiment_details) + "\n")
        except Exception as e:
            logging.warning(f"Could not write sentiment log: {e}")

        return sentiment_details

    except Exception as e:
        logging.error(f"Error logging sentiment for {symbol}: {e}")
        return {
            "symbol": symbol,
            "aggregated_score": 0.0,
            "error": str(e),
            "sources": {},
        }
