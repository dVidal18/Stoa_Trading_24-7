"""
main_scheduler.py — Loop principal del agente de trading global STOA.

Usa la librería `ta` (compatible Python 3.9) en lugar de pandas-ta.
Ejecuta un ciclo de análisis cada 15 minutos para los mercados activos.

Uso:
    python3 main_scheduler.py          # Loop automático
    python3 main_scheduler.py --once   # Un solo ciclo y salir
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import logging
import threading
from datetime import datetime
from pathlib import Path

# ── Alpha Discovery Agent (auto-cargado) ──────────────────────────────────────
_ALPHA_PATH = str(Path(__file__).parent.parent / "Alpha_Discovery_Agent")
if _ALPHA_PATH not in sys.path:
    sys.path.insert(0, _ALPHA_PATH)

try:
    from discovery_agent import run_discovery as _alpha_run_discovery
    from strategy_injector import save_strategies as _alpha_save_strategies
    _ALPHA_AVAILABLE = True
except ImportError:
    _ALPHA_AVAILABLE = False

_alpha_log = logging.getLogger("alpha_discovery")

import pandas as pd
from yfinance_wrapper import download_with_retries

# Lazy imports — para permitir imports de módulos sin dependencias instaladas
ta = None

try:
    from apscheduler.schedulers.blocking import BlockingScheduler
except ImportError:
    BlockingScheduler = None

from agent import analyze
from config import (
    ALPACA_API_KEY,
    ALPACA_API_KEY_2,
    ALPACA_PAPER,
    ALPACA_SECRET_KEY,
    ALPACA_SECRET_KEY_2,
    ANALYSIS_INTERVAL_MIN,
    HISTORY_PERIOD,
    IBKR_CLIENT_ID,
    IBKR_HOST,
    IBKR_PORT,
    INITIAL_CAPITAL,
    INTRADAY_INTERVAL,
    MAX_TRADE_DURATION,
    RISK_RULES,
    SCALE_OUT_ENABLED,
    SCALE_OUT_LEVELS,
    AI_MIN_CONFIDENCE,
    SIGNAL_SCORE_LONG_THRESHOLD,
    EXPLORATION_CONFIG,
    STRATEGY_PARAMS,
    TRADING_MODE,
    WATCHLISTS,
    validate_config,
)
from data_enrichment import get_macro_context, get_symbol_context, log_sentiment_analysis
from symbol_scorer import SymbolScorer
from market_router import get_active_markets, market_status_summary
from performance_tracker import performance_tracker
from safety import audit_logger, circuit_breakers, validate_order
from volatility_regime import classify_volatility_regime
from forex_scorer import score_forex
from market_profiles import get_threshold, get_mode, is_active, get_scorer
from scoring import calculate_signal_score
from trade_database import add_trade as _db_add_trade

# ── Módulos refactorizados ────────────────────────────────────────────────────
from broker.alpaca_client import _get_alpaca, _sync_portfolio_from_alpaca
from broker.ibkr_client import _get_ibkr, _sync_portfolio_from_ibkr, IBKR_CONTRACTS
from portfolio.state import (
    portfolios, _cycle_counter, _tickers_trending,
    _extended_positions, _trailing_active_positions,
    _scale_out_state, _vix_cache, _exits_locks,
    _save_portfolio_state, _load_portfolio_state,
)
from portfolio.sizing import (
    _dynamic_position_size, _calculate_stop_loss, _risk_based_position_size,
)
from analysis.data_fetcher import fetch_data, fetch_vix
from analysis.regime import (
    detect_symbol_regime, _get_adaptive_score_threshold,
    _select_strategy_mode, _get_fundamental_inputs, _get_available_qty,
)
from execution.exit_manager import _check_and_execute_exits
from execution.order_executor import execute_order
from jobs.scheduled_jobs import (
    _alpha_discovery_job, _weekly_report_job,
    _nightly_optimization_job, validate_sentiment_sources,
)
from markets.usa import cycle_usa
from markets.asia import cycle_asia
from markets.europe import cycle_europe
from markets.forex import cycle_forex

# ── SymbolScorer (instancia global) ───────────────────────────────────────────
_scorer = SymbolScorer()

# ── Telegram (fail-safe) ───────────────────────────────────────────────────────
try:
    import telegram_client as tg
    print("✅ Telegram client cargado")
except Exception as _tg_err:
    tg = None
    print(f"⚠️  Telegram no disponible: {_tg_err}")

# ── Tier-0 enrichment: instancia compartida desde data_enrichment ─────────────
try:
    from data_enrichment import get_enricher as _get_enricher_fn
    _enricher = _get_enricher_fn()
    if _enricher:
        print("✅ Enricher compartido desde data_enrichment (sin doble scraping)")
    else:
        print("⚠️  Tier-0 enrichment no disponible")
except Exception as _enricher_err:
    _enricher = None
    print(f"⚠️  Tier-0 enrichment no disponible: {_enricher_err}")

# ── Ciclo por mercado ──────────────────────────────────────────────────────────
def run_cycle(market: str, macro_context: str = ""):
    cb = circuit_breakers[market]
    pf = portfolios[market]

    total_value = pf["cash"] + pf["positions_value"]
    can_trade, cb_msg = cb.check(total_value)

    # Actualizar daily_pnl_pct con el rendimiento real del día
    if cb.start_value and cb.start_value > 0:
        pf["daily_pnl_pct"] = (total_value - cb.start_value) / cb.start_value * 100

    if not can_trade:
        audit_logger.circuit_breaker(market, cb_msg)
        print(f"  🛑 {cb_msg}")
        if tg:
            tg.send_circuit_breaker(market, cb_msg)
        return

    print(f"\n{'─'*55}")
    print(f"📊 [{market.upper()}] {datetime.utcnow().strftime('%H:%M UTC')}")

    # ── Fase 1: Pre-fetch de todos los símbolos del mercado ────────────────────
    data_cache = {}
    for symbol in WATCHLISTS.get(market, []):
        data = fetch_data(symbol)
        if data:
            data_cache[symbol] = data
        else:
            print(f"  ⚠️  {symbol}: datos insuficientes — omitido")

    # ── Fase 2: Gestión automática de exits (stop loss / take profit / trailing) ─
    _check_and_execute_exits(market, pf, data_cache)

    # ── Fase 3: Historial de rendimiento para contexto del agente ─────────────
    perf_summary = performance_tracker.get_performance_summary(market)

    # Modelo premium (Sonnet) para crypto por mayor volatilidad
    use_premium = (market == "crypto")

    # ── Fase 4: Análisis y nuevas entradas ────────────────────────────────────

    # Filtro macro VIX (solo equity — crypto tiene su propio régimen detector)
    vix = fetch_vix()
    if vix > 40:
        vix_mult = 1.35   # pánico extremo
    elif vix > 30:
        vix_mult = 1.20   # volatilidad alta
    elif vix > 25:
        vix_mult = 1.10   # precaución
    else:
        vix_mult = 1.0    # normal

    if market in ("usa", "europe", "asia"):
        audit_logger.log("MACRO_FILTER", "VIX",
            f"vix={vix} mult={vix_mult} market={market}")

    _vix_ctx = f"VIX actual: {vix:.1f}" if market in ("usa", "europe", "asia") else ""

    for symbol, data in data_cache.items():
        try:
            # Saltar símbolos ya en posición (gestionados por exit logic)
            if symbol in pf["open_symbols"]:
                continue

            # Saltar símbolos desactivados en market_profiles
            if not is_active(symbol, market):
                continue

            # ── Filtro de volatilidad mínima (por mercado) ──────────────────
            # Umbral diferenciado: forex tiene ATR/precio estructuralmente bajo (OTC),
            # crypto y equity tienen rangos distintos al de equities USA
            _MIN_ATR_RATIO = {
                "usa":    0.006,   # large caps normales: AAPL, MSFT, SPY pasan
                "europe": 0.006,   # similar a USA
                "asia":   0.007,   # algo más exigente por liquidez variable
                "crypto": 0.010,   # crypto debe tener movimiento mínimo real
                "forex":  0.0008,  # forex OTC: ATR/precio es ~0.001–0.003 siempre
            }
            atr_ratio = data["atr"] / data["price"] if data["price"] > 0 else 0
            _min_atr  = _MIN_ATR_RATIO.get(market, 0.008)
            if atr_ratio < _min_atr:
                print(
                    f"  {symbol:12} → LOW-VOL  | "
                    f"ATR/price={atr_ratio:.4f} < {_min_atr} [{market}] — mercado sin movimiento"
                )
                continue

            # Defaults de tier/sizing (se sobrescriben en modo exploration)
            trade_tier      = "A"
            final_size_mult = 1.0

            # ── Scoring cuantitativo (filtro primario) ─────────────────────
            if get_scorer(market) == "forex":
                # Forex: scorer especializado en mean-reversion + sesión
                fx_result          = score_forex(data, symbol)
                score_total        = fx_result["total"]
                direction          = fx_result["direction"]
                regime             = fx_result["regime"]
                adaptive_threshold = fx_result["threshold"]
                symbol_score       = score_total
                adjustment_reason  = f"session={fx_result['session']}"
                breakdown          = fx_result["breakdown"]
                _pm = get_mode(symbol, market)
                trade_mode = "QUICK" if _pm in ("QUICK", "mean_reversion") else _pm

                audit_logger.log(
                    "SCORE", symbol,
                    f"market=forex score={score_total:+d} dir={direction} "
                    f"regime={regime} threshold={adaptive_threshold} "
                    f"mean_rev={breakdown.get('mean_reversion', 0):+d} "
                    f"vol={breakdown.get('volatility', 0):+d} "
                    f"breakout={breakdown.get('breakout', 0):+d} "
                    f"momentum={breakdown.get('momentum', 0):+d} "
                    f"session={breakdown.get('session', 0):+d} "
                    f"trend_bonus={breakdown.get('trend_bonus', 0):+d} "
                    f"[{fx_result['session']}]"
                )
            else:
                regime       = detect_symbol_regime(data)
                score_result = calculate_signal_score(data, symbol=symbol, regime=regime)
                score_total  = score_result["total"]
                direction    = score_result["direction"]
                breakdown    = score_result["breakdown"]

                # ── SymbolScorer: score compuesto (técnico + sentimiento + fundamental) ──
                insider_buys, insider_sells, actual_eps, expected_eps = _get_fundamental_inputs(symbol)

                # Multi-source sentiment aggregation (News + Options + Reddit + Analyst)
                sentiment_pts = _scorer.aggregated_sentiment_score(symbol)
                log_sentiment_analysis(symbol, market)  # Log detailed analysis
                insider_pts   = _scorer.insider_score(insider_buys, insider_sells)
                earnings_pts  = _scorer.earnings_score(actual_eps, expected_eps)

                symbol_score = _scorer.total_score(
                    trend_score      = breakdown.get("trend",      0),
                    momentum_score   = breakdown.get("momentum",   0),
                    sentiment_score  = sentiment_pts,
                    insider_score    = insider_pts,
                    earnings_score   = earnings_pts,
                    volatility_score = breakdown.get("volatility", 0),
                    breakout_score   = breakdown.get("breakout",   0),
                    volume_score     = breakdown.get("volume",     0),
                    clarity_score    = breakdown.get("clarity",    0),
                    adx_score        = breakdown.get("adx",        0),
                )

                adjustment_parts = []
                if sentiment_pts != 0:
                    adjustment_parts.append(f"Sentiment {sentiment_pts:+d}pt")
                if insider_pts != 0:
                    adjustment_parts.append(f"Insider {insider_pts:+d}pt")
                if earnings_pts != 0:
                    adjustment_parts.append(f"Earnings {earnings_pts:+d}pt")
                adjustment_reason = " | ".join(adjustment_parts)

                _pm = get_mode(symbol, market)
                if _pm != "dynamic":
                    trade_mode = _pm
                else:
                    trade_mode = _select_strategy_mode(market, symbol, data, regime)
                base_threshold     = get_threshold(symbol, market)
                adaptive_threshold = _get_adaptive_score_threshold(market, base=base_threshold)

                if TRADING_MODE == "exploration":
                    min_t = (EXPLORATION_CONFIG["min_threshold_crypto"]
                             if market == "crypto"
                             else EXPLORATION_CONFIG["min_threshold_equity"])
                    adaptive_threshold = max(
                        int(adaptive_threshold *
                            EXPLORATION_CONFIG["threshold_multiplier"]),
                        min_t,
                    )
                    bands = EXPLORATION_CONFIG["score_bands"]
                    if symbol_score >= bands["A"]["min_score"]:
                        trade_tier      = "A"
                        _size_mult      = 1.0
                    elif symbol_score >= bands["B"]["min_score"]:
                        trade_tier      = "B"
                        _size_mult      = 0.5
                    elif symbol_score >= adaptive_threshold:
                        trade_tier      = "C"
                        _size_mult      = 0.25
                    else:
                        trade_tier      = None
                        _size_mult      = 0.0
                        if symbol_score >= adaptive_threshold - 10:
                            audit_logger.log("NEAR_MISS", symbol,
                                f"score={symbol_score} threshold={adaptive_threshold} "
                                f"diff={adaptive_threshold - symbol_score} "
                                f"regime={regime}")

                    _regime_mult = {
                        "STRONG_BULL": 1.0,
                        "BULL":        1.0,
                        "NEUTRAL":     0.8,
                        "BEAR":        0.5,
                        "STRONG_BEAR": 0.35,
                    }.get(regime, 0.8)
                    final_size_mult = _size_mult * _regime_mult if trade_tier else 0.0
                else:
                    trade_tier      = "A"
                    final_size_mult = 1.0

                # ── Crypto regime overlay (solo market == "crypto") ───────────
                _meta_setup_type = trade_mode   # default: SWING / QUICK
                _meta_max_hours  = None         # None → exits usa lógica actual
                crypto_r = None
                # DESACTIVADO — reemplazado por crypto_strategy.py (Crypto Trend Pullback v1)
                # if market == "crypto":
                #     from crypto_regime import (
                #         detect_crypto_regime,
                #         score_long_reversion,
                #     )
                #     crypto_r     = detect_crypto_regime(data)
                #     _cr_reg_mult = {
                #         "STRONG_BULL": 1.0, "BULL": 1.0,
                #         "NEUTRAL":     0.8, "BEAR": 0.5, "STRONG_BEAR": 0.35,
                #     }.get(regime, 0.8)
                #
                #     if crypto_r == "BEAR_TREND":
                #         reversion = score_long_reversion(data)
                #         if reversion["passes"]:
                #             # Setup LONG_REVERSION confirmado — size reducido
                #             final_size_mult  = reversion["risk_mult"] * _cr_reg_mult
                #             _meta_setup_type = "LONG_REVERSION"
                #             _meta_max_hours  = reversion["max_hours"]   # 12h
                #             audit_logger.log("SETUP_DETECTED", symbol,
                #                 f"setup=LONG_REVERSION score={reversion['score']} "
                #                 f"threshold={reversion['threshold']} "
                #                 f"max_hours={reversion['max_hours']} "
                #                 f"signals={reversion['signals']}")
                #         else:
                #             # BEAR sin confirmación de reversión → skip
                #             audit_logger.log("SCORE", symbol,
                #                 f"market=crypto score={symbol_score:+d} "
                #                 f"crypto_regime=BEAR_NO_REVERSION "
                #                 f"reversion_score={reversion['score']} "
                #                 f"threshold={reversion['threshold']} — skip")
                #             continue
                #
                #     elif crypto_r == "CHOP":
                #         # Lateral — size reducido y threshold más estricto
                #         final_size_mult    = 0.35 * _cr_reg_mult
                #         adaptive_threshold = int(adaptive_threshold * 1.2)
                #
                #     # BULL_TREND → final_size_mult ya calculado, sin cambios

                # ── Bear reversion para equities (no crypto) ──────────────────
                bear_setup = None
                if market != "crypto" and regime in ("BEAR", "STRONG_BEAR"):
                    rsi        = data.get("rsi", 50)
                    score      = symbol_score
                    macd_hist  = data.get("macd_hist", 0)
                    price_drop = data.get("price_change_1h", 0)

                    if price_drop < -3:
                        # Caída libre — no comprar
                        audit_logger.log("BEAR_FILTER", symbol,
                            f"price_drop={price_drop:.1f}% — skip")
                    elif rsi < 30 and score >= 30 and macd_hist > -0.2:
                        # Mean reversion confirmada por MACD
                        bear_setup     = "bear_reversion"
                        size_mult      = 0.25
                        max_hours_ovr  = 24
                        bear_threshold = 30
                        audit_logger.log("SETUP_DETECTED", symbol,
                            f"setup=BEAR_REVERSION rsi={rsi:.1f} "
                            f"macd={macd_hist:.3f} score={score}")
                    elif rsi < 40 and score >= 35:
                        # Micro momentum en mercado BEAR
                        bear_setup     = "bear_momentum"
                        size_mult      = 0.40
                        max_hours_ovr  = 24
                        bear_threshold = 35
                        audit_logger.log("SETUP_DETECTED", symbol,
                            f"setup=BEAR_MOMENTUM rsi={rsi:.1f} "
                            f"score={score}")

                    if bear_setup:
                        threshold          = min(adaptive_threshold, bear_threshold)
                        adaptive_threshold = threshold
                        _meta_setup_type   = bear_setup
                        _meta_max_hours    = max_hours_ovr
                        final_size_mult    = size_mult * final_size_mult if final_size_mult > 0 else size_mult

                # Aplicar filtro macro VIX (solo equity — no crypto/forex)
                if market in ("usa", "europe", "asia") and vix_mult > 1.0:
                    adaptive_threshold = min(int(adaptive_threshold * vix_mult), 110)

                score_total = symbol_score
                if symbol_score >= adaptive_threshold:
                    direction = "LONG"
                elif symbol_score + adaptive_threshold <= 0:
                    direction = "SHORT"
                else:
                    direction = "NEUTRAL"

                _cr_tag = f"crypto_regime={crypto_r} " if crypto_r else ""
                audit_logger.log(
                    "SCORE", symbol,
                    f"market={market} score={score_total:+d} dir={direction} "
                    f"regime={regime} threshold={adaptive_threshold} tier={trade_tier} "
                    f"{_cr_tag}"
                    f"trend={breakdown.get('trend', 0):+d} "
                    f"mom={breakdown.get('momentum', 0):+d} "
                    f"vol={breakdown.get('volatility', 0):+d} "
                    f"breakout={breakdown.get('breakout', 0):+d} "
                    f"volume={breakdown.get('volume', 0):+d} "
                    f"clarity={breakdown.get('clarity', 0):+d}"
                    + (f" tier0=[{adjustment_reason}]" if adjustment_reason else "")
                )

            if direction == "NEUTRAL":
                print(
                    f"  {symbol:12} → NEUTRAL  | "
                    f"score={score_total:+d} regime={regime} threshold={adaptive_threshold}"
                )
                continue

            if direction == "SHORT":
                # Sin posición abierta → ignorar (no abrir shorts)
                if symbol not in pf["open_symbols"]:
                    print(
                        f"  {symbol:12} → SHORT    | "
                        f"score={score_total:+d} regime={regime} | sin posición → omitido"
                    )
                    continue

                # Con posición abierta → evaluar si Claude recomienda SELL
                audit_logger.log("SELL_SIGNAL_EVAL", symbol,
                    f"score={symbol_score} regime={regime} "
                    f"threshold={adaptive_threshold} — evaluando cierre")

                score_ctx = (
                    f"\n📊 SCORE CUANTITATIVO: {score_total:+d}/150 → SHORT"
                    + (f" [{adjustment_reason}]" if adjustment_reason else "")
                    + f"\n  Régimen: {regime} | Threshold SHORT: {adaptive_threshold}\n"
                    f"  Técnicos — Trend: {breakdown.get('trend', 0):+d} | "
                    f"Momentum: {breakdown.get('momentum', 0):+d} | "
                    f"Volatilidad: {breakdown.get('volatility', 0):+d} | "
                    f"Breakout: {breakdown.get('breakout', 0):+d} | "
                    f"Volumen: {breakdown.get('volume', 0):+d} | "
                    f"Claridad: {breakdown.get('clarity', 0):+d} | "
                    f"ADX: {breakdown.get('adx', 0):+d}\n"
                    f"  Señal de salida por score SHORT — evaluar cierre de posición existente"
                )
                symbol_ctx    = get_symbol_context(symbol)
                context_parts = [p for p in [perf_summary, macro_context, _vix_ctx, symbol_ctx, score_ctx] if p]
                full_context  = "\n".join(context_parts)

                decision, msg = analyze(
                    market, symbol, data, pf,
                    context=full_context,
                    use_premium=use_premium,
                )

                if not decision:
                    print(f"  ⚠️  {symbol}: {msg}")
                    continue

                # Solo ejecutar si Claude dice SELL con confianza suficiente
                if (decision.get("action") == "SELL" and
                        decision.get("confidence", 0) >= AI_MIN_CONFIDENCE):

                    entry_info = performance_tracker.get_entry_info(market, symbol)
                    qty = entry_info["qty"] if entry_info else 0

                    if qty > 0:
                        execute_order(market, symbol, "SELL", qty, data["price"])
                        audit_logger.log("SELL_SIGNAL_EXECUTED", symbol,
                            f"score={symbol_score} regime={regime} "
                            f"conf={decision['confidence']:.0%} "
                            f"reason={decision.get('reason','')[:60]}")
                        if tg:
                            tg.send_trade(
                                market, symbol, "SELL",
                                qty, data["price"],
                                decision["confidence"],
                                f"📉 Score SHORT {symbol_score} "
                                f"[{regime}] — señal de salida"
                            )
                else:
                    try:
                        if tg and decision:
                            tg.send_message(
                                f"🤔 Señal SHORT evaluada — sin acción\n"
                                f"*{symbol}* score={symbol_score} "
                                f"[{regime}]\n"
                                f"Claude: {decision.get('action')} "
                                f"({decision.get('confidence', 0):.0%})\n"
                                f"Razón: {decision.get('reason', '')[:80]}"
                            )
                    except Exception:
                        pass
                continue

            # direction == "LONG" → evaluar BUY
            price      = data["price"]

            # FIX 3 — NO_TRADE_ZONE: descartar si ATR < 0.5% del precio (sin rango real)
            atr_pct = data.get("atr", 0) / data.get("price", 1)
            if atr_pct < 0.005:
                audit_logger.order_blocked(market, symbol,
                    f"No-trade zone: ATR {atr_pct:.3%} < 0.5% — mercado sin rango")
                continue

            stop_loss  = _calculate_stop_loss(data, "LONG", trade_mode)   # para sizing

            # TP/SL dinámico por ATR (adapta targets a la volatilidad real del símbolo)
            _sp  = STRATEGY_PARAMS[trade_mode]
            _atr = data.get("atr", 0)
            if _atr > 0:
                atr_sl = price - _atr * _sp["atr_sl_mult"]
                atr_tp = price + _atr * _sp["atr_tp_mult"]
            else:
                # Fallback % si ATR no disponible
                atr_sl = price * (1 - _sp["stop_loss_pct"])
                atr_tp = price * (1 + _sp["take_profit_pct"])

            # Calcular qty con 1% de riesgo (crypto soporta fracciones)
            is_crypto  = (market == "crypto")
            total_val  = pf["cash"] + pf["positions_value"]
            qty        = _risk_based_position_size(total_val, price, stop_loss,
                                                   fractional=is_crypto)
            if final_size_mult < 1.0 and qty > 0:
                qty = (round(qty * final_size_mult, 6) if is_crypto
                       else int(qty * final_size_mult))

            audit_logger.log(
                "SIZING", symbol,
                f"mode={trade_mode} stop={stop_loss:.4f} qty={qty} "
                f"tier={trade_tier} size_mult={final_size_mult:.2f}"
            )

            # Score context para el agente (confirmación cualitativa)
            score_ctx = (
                f"\n📊 SCORE CUANTITATIVO: {score_total:+d}/150 → {direction}"
                + (f" [{adjustment_reason}]" if adjustment_reason else "")
                + f"\n  Técnicos — Trend: {breakdown.get('trend', 0):+d} | "
                f"Momentum: {breakdown.get('momentum', 0):+d} | "
                f"Volatilidad: {breakdown.get('volatility', 0):+d} | "
                f"Breakout: {breakdown.get('breakout', 0):+d} | "
                f"Volumen: {breakdown.get('volume', 0):+d} | "
                f"Claridad: {breakdown.get('clarity', 0):+d} | "
                f"ADX: {breakdown.get('adx', 0):+d}\n"
                f"  Fundamentales — Sentimiento: {sentiment_pts:+d}pt | "
                f"Insider: {insider_pts:+d}pt | "
                f"Earnings: {earnings_pts:+d}pt\n"
                f"  Estrategia seleccionada: {trade_mode} "
                f"(ATR×{_sp['atr_tp_mult']} TP=${atr_tp:.2f} / ATR×{_sp['atr_sl_mult']} SL=${atr_sl:.2f})\n"
                f"  ATR: ${_atr:.4f} | Sizing SL (swing): ${stop_loss:.4f}"
            )
            symbol_ctx    = get_symbol_context(symbol)
            context_parts = [p for p in [perf_summary, macro_context, symbol_ctx, score_ctx] if p]
            full_context  = "\n".join(context_parts)

            decision, msg = analyze(
                market, symbol, data, pf,
                context=full_context,
                use_premium=use_premium,
            )

            if not decision:
                print(f"  ⚠️  {symbol}: {msg}")
                audit_logger.order_blocked(market, symbol, msg)
                continue

            action     = decision["action"]
            confidence = decision["confidence"]
            reason     = decision["reason"]

            tier_tag = f"[tier={trade_tier}] " if trade_tier != "A" else ""
            audit_logger.decision(market, symbol, action,
                                  f"{tier_tag}{reason}", confidence, price)
            model_tag = "[S]" if use_premium else "[H]"
            print(
                f"  {symbol:12} → {action:4} | "
                f"score={score_total:+d} tier={trade_tier} | "
                f"{confidence:.0%} {model_tag} | {reason}"
            )

            if action == "HOLD":
                continue

            # FIX 4 — Filtro pullback: no entrar BUY si precio está en la mitad baja del rango 20p
            if action == "BUY":
                high_20 = data.get("high_20", data["price"])
                low_20  = data.get("low_20",  data["price"])
                rng     = high_20 - low_20
                if rng > 0:
                    pos = (data["price"] - low_20) / rng
                    if pos < 0.40:
                        audit_logger.order_blocked(market, symbol,
                            f"Pullback: precio en {pos:.0%} del rango — skip")
                        continue

            # Fallback a sizing dinámico si el riesgo-based no da qty válido
            if qty <= 0:
                if pf["cash"] <= 0:
                    msg = f"❌ Sin liquidez (cash: ${pf['cash']:,.0f})"
                    print(f"    {msg}")
                    audit_logger.order_blocked(market, symbol, msg)
                    continue
                max_spend = _dynamic_position_size(max(0.0, pf["cash"]), confidence)
                _spend = max_spend * final_size_mult if final_size_mult < 1.0 else max_spend
                if is_crypto:
                    # Crypto soporta fracciones — nunca se bloquea por precio unitario alto
                    qty = float(_spend) / float(price) if price > 0 else 0.0
                elif price > _spend:
                    msg = (f"❌ Precio ${price:,.2f} supera presupuesto "
                           f"${_spend:,.0f}")
                    print(f"    {msg}")
                    audit_logger.order_blocked(market, symbol, msg)
                    continue
                else:
                    qty = int(_spend / price)

            valid, val_msg = validate_order(
                symbol, qty, data["price"],
                pf["cash"], total_val, pf["open_positions"],
            )

            if not valid:
                print(f"    ❌ Orden bloqueada: {val_msg}")
                audit_logger.order_blocked(market, symbol, val_msg)
                continue

            # BUY: solo si NO tenemos el símbolo
            if action == "BUY" and symbol in pf["open_symbols"]:
                msg = f"❌ BUY ignorado — {symbol} ya tiene posición abierta"
                print(f"    {msg}")
                audit_logger.order_blocked(market, symbol, msg)
                continue

            # SELL manual del agente: solo si tenemos el símbolo
            if action == "SELL" and symbol not in pf["open_symbols"]:
                msg = f"❌ SELL ignorado — {symbol} no está en posición abierta"
                print(f"    {msg}")
                audit_logger.order_blocked(market, symbol, msg)
                continue

            execute_order(market, symbol, action, qty, data["price"])
            cb.register_trade()
            if tg and action in ("BUY", "SELL"):
                tg.send_trade(market, symbol, action, qty, data["price"], confidence, reason)

            # Loguear señales Tier-0 si hubo ajuste en esta operación
            if action == "BUY" and adjustment_reason and _enricher is not None:
                signals = _enricher.get_signal_dict(symbol)
                audit_logger.log("TIER0_SIGNALS", symbol, json.dumps(signals, default=str))

            # Actualizar portafolio y tracker
            cost = qty * data["price"]
            if action == "BUY":
                pf["cash"]            -= cost
                pf["positions_value"] += cost
                pf["open_positions"]  += 1
                pf["open_symbols"].add(symbol)
                pf.setdefault("positions_meta", {})[symbol] = {
                    "setup_type": _meta_setup_type,
                    "max_hours":  _meta_max_hours,
                    "entry_time": datetime.utcnow().isoformat(),
                    "score":      int(symbol_score) if "symbol_score" in dir() else None,
                    "regime":     regime if isinstance(regime, str) else str(regime),
                }
                performance_tracker.record_buy(market, symbol, data["price"], qty,
                                              strategy_mode=trade_mode,
                                              tp_price=atr_tp, sl_price=atr_sl)
                if SCALE_OUT_ENABLED:
                    _scale_out_state[(market, symbol)] = {
                        "done":          [],
                        "qty_remaining": float(qty),
                    }
            elif action == "SELL":
                entry_info  = performance_tracker.get_entry_info(market, symbol)
                entry_cost  = (entry_info["price"] * qty) if entry_info else cost
                pf["cash"]            += cost        # recibimos precio actual
                pf["positions_value"]  = max(0.0, pf["positions_value"] - entry_cost)
                pf["open_positions"]   = max(0, pf["open_positions"] - 1)
                pf["open_symbols"].discard(symbol)
                pf.get("positions_meta", {}).pop(symbol, None)
                _scale_out_state.pop((market, symbol), None)
                performance_tracker.record_sell(market, symbol, data["price"])

            _save_portfolio_state()

        except Exception as e:
            audit_logger.error(market, symbol, str(e))
            print(f"  ❌ Error procesando {symbol}: {e}")
            if tg:
                tg.send_error(f"{market}/{symbol}", str(e))


# ── Alpha Discovery Job (cada 4 horas) ────────────────────────────────────────
def _alpha_discovery_job():
    """
    Analiza trading_audit.jsonl y actualiza discovered_strategies.json.
    Se ejecuta automáticamente cada 4 horas desde el mismo scheduler.
    Falla silenciosamente si Alpha Discovery no está disponible.
    """
    if not _ALPHA_AVAILABLE:
        return
    try:
        _alpha_log.info("[Alpha Discovery] Iniciando análisis de patrones...")
        strategies = _alpha_run_discovery()
        if strategies:
            _alpha_save_strategies(strategies)
            _alpha_log.info(
                "[Alpha Discovery] ✅ %d estrategias actualizadas.", len(strategies)
            )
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
        else:
            _alpha_log.info("[Alpha Discovery] Sin estrategias nuevas (datos insuficientes).")
    except Exception as e:
        _alpha_log.warning("[Alpha Discovery] Error (no crítico): %s", e)


# ── Weekly Report Job (lunes 8:00 UTC) ────────────────────────────────────────
def _weekly_report_job():
    try:
        from weekly_report import generate_report
        generate_report(send_telegram=True)
    except Exception as e:
        _alpha_log.warning("[Weekly Report] Error: %s", e)


# ── Monitor de exits crypto (cada 15 min) ─────────────────────────────────────
def _nightly_optimization_job():
    """Optimización nocturna de parámetros. Corre a las 00:00 UTC."""
    try:
        from auto_optimizer import run_nightly_optimization
        run_nightly_optimization()
    except Exception as e:
        audit_logger.log("OPTIMIZATION_ERROR", "all", str(e))


# ── Ciclo de marketing (cada 2h) ───────────────────────────────────────────────
def main_cycle():
    """Actualiza tickers trending para inyectar en el contexto macro de cada mercado."""
    global _cycle_counter, _tickers_trending
    _cycle_counter += 1

    if _cycle_counter % 4 == 0:
        try:
            from marketing_strategy import generar_reporte_marketing
            reporte = generar_reporte_marketing()
            audit_logger.log("marketing", "REPORTE", str(reporte))
            _tickers_trending = reporte.get("tickers_trending", [])
            print(f"\n📈 Reporte de marketing generado: {len(_tickers_trending)} tickers trending")
        except Exception as e:
            print(f"⚠️  Error generando reporte de marketing: {e}")


def _build_macro_context() -> str:
    """Obtiene contexto macro e inyecta tickers trending si los hay."""
    ctx = get_macro_context()
    if _tickers_trending:
        ctx += f"\n**Tickers trending ahora:** {', '.join(_tickers_trending[:5])}"
    return ctx


# ── Ciclos independientes por mercado ──────────────────────────────────────────
def cycle_usa():
    """Ciclo independiente solo para mercado USA."""
    if not get_active_markets().get("usa"):
        return
    run_cycle("usa", macro_context=_build_macro_context())


def cycle_asia():
    """Ciclo independiente solo para mercado Asia."""
    if not get_active_markets().get("asia"):
        return
    run_cycle("asia", macro_context=_build_macro_context())


def cycle_europe():
    """Ciclo independiente solo para mercado Europa."""
    if not get_active_markets().get("europe"):
        return
    run_cycle("europe", macro_context=_build_macro_context())


def cycle_forex():
    """Ciclo independiente para forex — lunes a viernes."""
    if datetime.utcnow().weekday() >= 5:
        return
    run_cycle("forex", macro_context=_build_macro_context())


# ── Handler de comandos Telegram ──────────────────────────────────────────────
def _telegram_command_handler(command: str, args: list) -> str:
    """
    Procesa comandos recibidos desde Telegram.
    Retorna el texto de respuesta que se enviará al celular.

    Comandos:
      /estado        — resumen del portafolio por mercado
      /posiciones    — posiciones abiertas con P&L estimado
      /mercados      — mercados activos ahora mismo
      /stop [mkt]    — kill switch para un mercado (o todos)
      /ayuda         — lista de comandos
    """
    ts = datetime.utcnow().strftime("%H:%M UTC")

    if command in ("estado", "status"):
        lines = [f"📊 *Estado del portafolio* — `{ts}`\n"]
        for mkt, pf in portfolios.items():
            total = pf["cash"] + pf["positions_value"]
            pnl   = pf.get("daily_pnl_pct", 0.0)
            pnl_e = "📈" if pnl >= 0 else "📉"
            cb    = circuit_breakers[mkt]
            cb_ok, _ = cb.check(total)
            status = "✅" if cb_ok else "🛑"
            lines.append(
                f"{status} *{mkt.upper()}* — Total: ${total:,.0f} "
                f"| Cash: ${pf['cash']:,.0f} "
                f"| Pos: {pf['open_positions']} "
                f"| P&L: {pnl_e}{pnl:+.1f}%"
            )
        return "\n".join(lines)

    if command in ("posiciones", "positions", "pos"):
        lines = [f"📋 *Posiciones abiertas* — `{ts}`\n"]
        total_pos = 0
        for mkt, pf in portfolios.items():
            for sym in pf["open_symbols"]:
                total_pos += 1
                entry = performance_tracker.get_entry_info(mkt, sym)
                if entry:
                    entry_price = entry["price"]
                    qty         = entry["qty"]
                    # Precio actual desde caché no disponible aquí — mostrar precio entrada
                    lines.append(
                        f"• `{sym}` [{mkt.upper()}] — "
                        f"Entrada: ${entry_price:.2f} × {qty}"
                    )
                else:
                    lines.append(f"• `{sym}` [{mkt.upper()}]")
        if total_pos == 0:
            lines.append("_Sin posiciones abiertas_")
        return "\n".join(lines)

    if command in ("mercados", "markets"):
        from market_router import get_active_markets, market_status_summary
        active = get_active_markets()
        lines  = [f"🌍 *Estado de mercados* — `{ts}`\n"]
        for mkt, is_open in active.items():
            icon = "🟢" if is_open else "⚫"
            lines.append(f"{icon} {mkt.upper()}")
        return "\n".join(lines)

    if command in ("stop", "parar", "kill"):
        if not args:
            # Sin argumento: detener todos
            for mkt in circuit_breakers:
                circuit_breakers[mkt].kill("Kill switch manual via Telegram")
            return f"🛑 *Kill switch activado en TODOS los mercados*\n`{ts}`"
        mkt = args[0].lower()
        if mkt not in circuit_breakers:
            mercados = ", ".join(circuit_breakers.keys())
            return f"❌ Mercado desconocido: `{mkt}`\nOpciones: {mercados}"
        circuit_breakers[mkt].kill(f"Kill switch manual via Telegram")
        return f"🛑 *Kill switch activado* — {mkt.upper()}\n`{ts}`"

    if command in ("ayuda", "help", "start"):
        return (
            "🤖 *STOA Trading Bot — Comandos*\n\n"
            "/estado — resumen del portafolio\n"
            "/posiciones — posiciones abiertas\n"
            "/mercados — mercados activos ahora\n"
            "/stop — detener TODOS los mercados\n"
            "/stop usa — detener solo USA\n"
            "/stop crypto — detener solo Crypto\n"
            "/ayuda — este mensaje"
        )

    return f"❓ Comando desconocido: `/{command}`\nEscribe /ayuda para ver los comandos."


# ── Validación de Sentiment Sources ────────────────────────────────────────────
def validate_sentiment_sources():
    """Valida que todas las fuentes de sentimiento estén disponibles.

    Verifica:
    - yfinance (para earnings)
    - pytrends (para Google Trends)
    - Módulos MCP_INTEGRACIONES (reddit, github, insider, earnings, trends)
    """
    _mcp_path = str(Path(__file__).parent.parent / "MCP_INTEGRACIONES")
    if _mcp_path not in sys.path:
        sys.path.insert(0, _mcp_path)

    print("\n🔍 Validando fuentes de sentimiento...")

    # Check mandatory dependencies
    try:
        import yfinance
        print("   ✅ yfinance instalado")
    except ImportError:
        print("   ⚠️  yfinance no instalado (Earnings Surprise no disponible)")

    try:
        import pytrends
        print("   ✅ pytrends instalado")
    except ImportError:
        print("   ⚠️  pytrends no instalado (Google Trends no disponible)")

    try:
        import finnhub
        print("   ✅ finnhub-python instalado")
    except ImportError:
        print("   ⚠️  finnhub-python no instalado (News Sentiment no disponible)")

    # Check API credentials
    from config import FINNHUB_API_KEY
    if FINNHUB_API_KEY:
        print(f"   ✅ FINNHUB_API_KEY configurada")
    else:
        print("   ⚠️  FINNHUB_API_KEY no configurada (News Sentiment requiere API key)")

    # Check MCP modules
    sentiment_sources = {
        "reddit": False,
        "github": False,
        "insider": False,
        "earnings": False,
        "trends": False,
        "news": False,
        "options": False,
    }

    try:
        from data_enrichment import reddit_sentiment_score
        sentiment_sources["reddit"] = True
        print("   ✅ Reddit sentiment cargado")
    except Exception as e:
        print(f"   ⚠️  Reddit sentiment no disponible: {str(e)[:50]}")

    try:
        from data_enrichment import github_repo_analysis
        sentiment_sources["github"] = True
        print("   ✅ GitHub sentiment cargado")
    except Exception as e:
        print(f"   ⚠️  GitHub sentiment no disponible: {str(e)[:50]}")

    try:
        from enhanced_context_builder_stoa import STOA_V2_Integration
        stoa_v2 = STOA_V2_Integration()
        if stoa_v2._insider:
            sentiment_sources["insider"] = True
            print("   ✅ Insider Activity cargado")
        else:
            print("   ⚠️  Insider Activity no disponible")
        if stoa_v2._earnings:
            sentiment_sources["earnings"] = True
            print("   ✅ Earnings Surprise cargado")
        else:
            print("   ⚠️  Earnings Surprise no disponible (yfinance requerido)")
        if stoa_v2._trends:
            sentiment_sources["trends"] = True
            print("   ✅ Google Trends cargado")
        else:
            print("   ⚠️  Google Trends no disponible (pytrends requerido)")
    except Exception as e:
        print(f"   ⚠️  STOA V2 Integration no disponible: {str(e)[:50]}")

    # Check new sentiment sources (News + Options)
    try:
        import news_sentiment_fetcher  # noqa: F401
        sentiment_sources["news"] = True
        sentiment_sources["options"] = True
        print("   ✅ News + Options sentiment cargado")
    except Exception as e:
        print(f"   ⚠️  News/Options sentiment no disponible: {str(e)[:50]}")

    sources_active = sum(1 for v in sentiment_sources.values() if v)
    total_sources = len(sentiment_sources)

    print(f"\n   📊 Sentimiento: {sources_active}/{total_sources} fuentes activas")

    if sources_active >= 3:
        print("   ✅ Sistema de sentimiento OPERATIVO\n")
    else:
        print(f"   ⚠️  Sistema de sentimiento PARCIAL ({sources_active} fuentes)\n")

    return sentiment_sources


# ── Entrada principal ──────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="STOA Global Trading Agent")
    parser.add_argument(
        "--once", action="store_true",
        help="Ejecutar un solo ciclo y salir"
    )
    args = parser.parse_args()

    validate_config()
    validate_sentiment_sources()
    if tg:
        tg.start_polling(_telegram_command_handler)
        tg.send_startup()

    mode_str = "📄 PAPER" if ALPACA_PAPER else "💰 LIVE"
    print(f"\n🚀 STOA Global Trading Agent")
    print(f"   Modo: {mode_str}")
    print(f"   Ciclos: Crypto/USA/Asia/Europe/Forex cada {ANALYSIS_INTERVAL_MIN} min (independientes)")
    print(f"\n{market_status_summary()}\n")

    # Restaurar estado del ciclo anterior (posiciones en memoria)
    _load_portfolio_state()

    # Inicializar conexiones de brokers (lazy — no ocurren al importar el módulo)
    _get_alpaca()   # conecta Alpaca si las keys están configuradas
    _get_ibkr()     # conecta IBKR si ibapi está instalado y TWS está corriendo

    # Sincronizar con brokers reales — sobreescribe el estado guardado con valores actuales
    _sync_portfolio_from_alpaca()   # USA + Crypto desde Alpaca (market_value real)
    _sync_portfolio_from_ibkr()     # Asia + Europa desde IBKR TWS (si disponible)

    # Log de posiciones restauradas al arrancar (Protección 1 — STARTUP_SYNC)
    for _mkt, _pf in portfolios.items():
        if _pf.get("open_symbols"):
            audit_logger.log("STARTUP_SYNC", _mkt,
                f"Posiciones restauradas: {list(_pf['open_symbols'])}")

    if args.once:
        main_cycle()
        active = get_active_markets()
        if active.get("usa"):    cycle_usa()
        if active.get("asia"):   cycle_asia()
        if active.get("europe"): cycle_europe()
        sys.exit(0)

    # Primer ciclo inmediato — todos los mercados activos
    main_cycle()
    active = get_active_markets()
    if active.get("usa"):    cycle_usa()
    if active.get("asia"):   cycle_asia()
    if active.get("europe"): cycle_europe()

    # Loop automático con APScheduler — jobs independientes por mercado
    scheduler = BlockingScheduler()
    # DESACTIVADO — reemplazado por Crypto Trend Pullback v1 (cycle_crypto_v1)
    # scheduler.add_job(
    #     cycle_crypto, "interval", minutes=ANALYSIS_INTERVAL_MIN,
    #     id="cycle_crypto", name="Crypto Cycle",
    #     max_instances=1, coalesce=True, misfire_grace_time=1800,
    # )

    # ── Crypto Trend Pullback v1 — ciclo completamente separado de equities ──
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "Crypto_strategy"))
    from crypto_strategy import run_crypto_cycle as _run_crypto_v1
    from crypto_config import CRYPTO_CYCLE_INTERVAL_MIN
    scheduler.add_job(
        _run_crypto_v1, "interval",
        minutes=CRYPTO_CYCLE_INTERVAL_MIN,
        id="cycle_crypto_v1",
        name="Crypto Trend Pullback v1",
        max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    scheduler.add_job(
        cycle_usa, "interval", minutes=ANALYSIS_INTERVAL_MIN,
        id="cycle_usa", name="USA Cycle",
        max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    scheduler.add_job(
        cycle_asia, "interval", minutes=ANALYSIS_INTERVAL_MIN,
        id="cycle_asia", name="Asia Cycle",
        max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    scheduler.add_job(
        cycle_europe, "interval", minutes=ANALYSIS_INTERVAL_MIN,
        id="cycle_europe", name="Europe Cycle",
        max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    scheduler.add_job(
        cycle_forex, "interval", minutes=ANALYSIS_INTERVAL_MIN,
        id="cycle_forex", name="Forex Cycle",
        max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    scheduler.add_job(
        main_cycle, "interval", minutes=120,
        id="main_cycle", name="Marketing Cycle",
        max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    scheduler.add_job(
        _alpha_discovery_job, "interval", hours=4, id="alpha_discovery",
        max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    scheduler.add_job(
        _nightly_optimization_job, "cron",
        hour=0, minute=0,
        id="nightly_optimization",
        name="Nightly Parameter Optimization",
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        _weekly_report_job, "cron",
        day_of_week="mon", hour=8, minute=0,
        id="weekly_report",
        name="Weekly Performance Report",
        misfire_grace_time=3600,
    )
    # ── Nota: cycle_crypto_v1 ya agregado arriba en línea 2411 ─────────────────

    # ── Sincronizar estado inicial de crypto v1 con posiciones ya abiertas ──
    # Necesario para que la nueva estrategia conozca posiciones heredadas
    # al reiniciar el proceso sin perder el estado de Alpaca.
    try:
        from crypto_strategy import _portfolio as _v1_portfolio
        _existing = list(portfolios["crypto"]["open_symbols"])
        if _existing:
            _v1_portfolio["open_symbols"]   = _existing
            _v1_portfolio["open_positions"] = len(_existing)
            print(f"✅ Crypto v1: {len(_existing)} posición(es) sincronizada(s) → {_existing}")
        else:
            print("✅ Crypto v1: sin posiciones previas — estado limpio")
    except Exception as _e:
        print(f"⚠️  No se pudo sincronizar estado crypto v1: {_e}")

    try:
        scheduler.start()
    except KeyboardInterrupt:
        print("\n⏹  Agente detenido.")
    except Exception as e:
        print(f"\n💥 Scheduler crashed: {type(e).__name__}: {e}", flush=True)
        import traceback; traceback.print_exc()
    except BaseException as e:
        print(f"\n💥 BaseException en scheduler: {type(e).__name__}: {e}", flush=True)
        import traceback; traceback.print_exc()
    finally:
        print("⚠️  Scheduler salió — proceso terminando", flush=True)
        # Desconectar IBKR limpiamente para evitar CLOSE_WAIT en TCP
        if _ibkr_available and _ibkr_client is not None:
            try:
                _ibkr_client.disconnect()
            except Exception:
                pass


if __name__ == "__main__":
    main()
