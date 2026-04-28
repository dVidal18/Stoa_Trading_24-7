"""
backtester.py — Backtest histórico del sistema de scoring STOA.

Descarga datos con yfinance, aplica los mismos indicadores que fetch_data()
y calcula_signal_score(), y simula entradas/salidas con los parámetros de config.py.

Uso:
    python3 backtester.py --symbol AAPL
    python3 backtester.py --symbol EURUSD=X --period 2y
    python3 backtester.py --symbol BTC-USD --walk-forward
"""

import argparse
import math
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import pandas as pd
import ta

from config import (
    FOREX_SYMBOLS,
    STRATEGY_PARAMS,
    MAX_TRADE_DURATION,
)
from forex_scorer import score_forex
from scoring import calculate_signal_score
from analysis.regime import detect_symbol_regime
from yfinance_wrapper import download_with_retries


# ── Indicadores ───────────────────────────────────────────────────────────────

def download_data(symbol: str, period: str = "2y", interval: str = "1h") -> Optional[pd.DataFrame]:
    """
    Descarga datos históricos y calcula todos los indicadores de fetch_data().
    Retorna DataFrame con una fila por vela o None si datos insuficientes.
    """
    hist = download_with_retries(symbol, period=period, interval=interval, min_rows=250)

    if hist is None or hist.empty or len(hist) < 250:
        print(f"  ⚠️  {symbol}: datos insuficientes ({len(hist) if hist is not None else 0} velas)")
        return None

    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    close  = hist["Close"]
    high   = hist["High"]
    low    = hist["Low"]
    volume = hist["Volume"]

    df = pd.DataFrame(index=hist.index)
    df["close"]  = close
    df["high"]   = high
    df["low"]    = low
    df["volume"] = volume

    # RSI(14)
    rsi_series = ta.momentum.RSIIndicator(close=close, window=14).rsi()
    df["rsi"] = rsi_series.fillna(50.0)

    # Stochastic(14, 3)
    stoch = ta.momentum.StochasticOscillator(high=high, low=low, close=close,
                                              window=14, smooth_window=3)
    df["stoch_k"] = stoch.stoch().fillna(50.0)
    df["stoch_d"] = stoch.stoch_signal().fillna(50.0)

    # MACD(12, 26, 9)
    macd_obj = ta.trend.MACD(close=close, window_slow=26, window_fast=12, window_sign=9)
    df["macd"]      = macd_obj.macd().fillna(0.0)
    df["macd_hist"] = macd_obj.macd_diff().fillna(0.0)

    # EMA 50 y 200
    df["ema50"]  = ta.trend.EMAIndicator(close=close, window=50).ema_indicator().fillna(close)
    df["ema200"] = ta.trend.EMAIndicator(close=close, window=200).ema_indicator().fillna(close)

    # Bollinger Bands width
    bb = ta.volatility.BollingerBands(close=close, window=20, window_dev=2)
    df["bb_width"] = bb.bollinger_wband().fillna(0.0)

    # ATR(14)
    df["atr"] = ta.volatility.AverageTrueRange(
        high=high, low=low, close=close, window=14
    ).average_true_range().fillna(0.0)

    # ADX(14)
    df["adx"] = ta.trend.ADXIndicator(
        high=high, low=low, close=close, window=14
    ).adx().fillna(20.0)

    # Volumen ratio vs media 20p
    vol_mean     = volume.rolling(20).mean()
    df["vol_ratio"] = (volume / vol_mean).fillna(1.0)

    # Rango 20 períodos sobre close
    df["high_20"] = close.rolling(20).max().fillna(close)
    df["low_20"]  = close.rolling(20).min().fillna(close)

    # Swing high/low de 5 velas
    df["swing_high"] = high.rolling(5).max().fillna(high)
    df["swing_low"]  = low.rolling(5).min().fillna(low)

    # Descartar filas sin indicadores completos (warm-up de EMA200)
    df = df.dropna(subset=["ema200", "rsi", "atr"]).copy()

    if len(df) < 50:
        print(f"  ⚠️  {symbol}: tras limpieza quedan {len(df)} velas — insuficiente")
        return None

    print(f"  ✅ {symbol}: {len(df)} velas descargadas ({period}, {interval})")
    return df


# ── Scoring por fila ──────────────────────────────────────────────────────────

def _row_to_data(row: pd.Series, symbol: str) -> dict:
    """Convierte una fila del DataFrame al formato dict que usa calculate_signal_score()."""
    return {
        "symbol":     symbol,
        "price":      float(row["close"]),
        "rsi":        float(row["rsi"]),
        "stoch_k":    float(row["stoch_k"]),
        "stoch_d":    float(row["stoch_d"]),
        "macd":       float(row["macd"]),
        "macd_hist":  float(row["macd_hist"]),
        "ema50":      float(row["ema50"]),
        "ema200":     float(row["ema200"]),
        "ema200_pct": ((float(row["close"]) - float(row["ema200"])) / float(row["ema200"]) * 100
                       if row["ema200"] else 0.0),
        "bb_width":   float(row["bb_width"]),
        "atr":        float(row["atr"]),
        "adx":        float(row["adx"]),
        "vol_ratio":  float(row["vol_ratio"]),
        "high_20":    float(row["high_20"]),
        "low_20":     float(row["low_20"]),
        "swing_high": float(row["swing_high"]),
        "swing_low":  float(row["swing_low"]),
    }


# ── Split ─────────────────────────────────────────────────────────────────────

def split_data(df: pd.DataFrame, in_sample_pct: float = 0.70) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Divide el DataFrame en in-sample (70%) y out-of-sample (30%)."""
    cut = int(len(df) * in_sample_pct)
    df_in  = df.iloc[:cut].copy()
    df_out = df.iloc[cut:].copy()
    return df_in, df_out


# ── Simulación ────────────────────────────────────────────────────────────────

# ── Costos de transacción ─────────────────────────────────────────────────────
# Modelo conservador de fees + slippage. Ajustar según broker real.
COST_MODEL = {
    # Fee por lado como fracción del valor nocional
    "usa":    {"fee_pct": 0.0005, "slippage_pct": 0.0003},   # ~0.05% + 0.03% slippage
    "crypto": {"fee_pct": 0.0010, "slippage_pct": 0.0005},   # ~0.10% + 0.05%
    "forex":  {"fee_pct": 0.0002, "slippage_pct": 0.0001},   # spreads más bajos
    "asia":   {"fee_pct": 0.0010, "slippage_pct": 0.0005},
    "europe": {"fee_pct": 0.0010, "slippage_pct": 0.0005},
}


def _round_trip_cost_pct(market: str) -> float:
    """Retorna el costo total del viaje de ida y vuelta (entry + exit) como fracción del precio."""
    c = COST_MODEL.get(market, COST_MODEL["usa"])
    return 2 * (c["fee_pct"] + c["slippage_pct"])


def simulate_strategy(
    df: pd.DataFrame,
    symbol: str,
    market: str = "usa",
    threshold: int = 80,
    mode: str = "SWING",
    regime_filter: bool = True,
) -> List[dict]:
    """
    Simula entradas y salidas vela a vela, incluyendo fees y slippage.

    Entrada: score >= threshold y dirección LONG, sin posición abierta.
    Salida:  stop loss (ATR × sl_mult), take profit (ATR × tp_mult),
             time stop (48h SWING / 12h QUICK).

    regime_filter=True (default): bloquea entradas en BEAR/STRONG_BEAR.
    regime_filter=False:          sin filtro de régimen (comportamiento anterior).

    Costos aplicados:
      - Slippage de entrada: precio real = precio × (1 + slippage_pct)
      - Slippage de salida:  precio real = precio × (1 − slippage_pct)
      - Fee por lado:        descontado del P&L como porcentaje del nocional
    """
    is_forex   = symbol in FOREX_SYMBOLS
    params     = STRATEGY_PARAMS[mode]
    sl_mult    = params["atr_sl_mult"]
    tp_mult    = params["atr_tp_mult"]
    time_stop  = MAX_TRADE_DURATION.get(mode, 48)   # horas

    # Costo por lado (fee + slippage)
    _costs     = COST_MODEL.get(market, COST_MODEL["usa"])
    _fee_side  = _costs["fee_pct"]
    _slip_side = _costs["slippage_pct"]

    position     = None   # dict con entry_price, entry_time, stop, target, atr
    trades: List[dict] = []

    for ts, row in df.iterrows():
        data  = _row_to_data(row, symbol)
        price = data["price"]
        atr   = data["atr"]

        # Gestión de posición abierta
        if position is not None:
            entry_price  = position["entry_price"]
            stop         = position["stop"]
            target       = position["target"]
            entry_ts     = position["entry_ts"]

            # Calcular horas transcurridas
            if hasattr(ts, "tzinfo") and ts.tzinfo is not None and \
               hasattr(entry_ts, "tzinfo") and entry_ts.tzinfo is not None:
                elapsed_h = (ts - entry_ts).total_seconds() / 3600
            else:
                elapsed_h = 0.0

            # MFE/MAE: excursión máxima favorable/adversa vela a vela
            h = float(row.get("high", price))
            l = float(row.get("low",  price))
            if entry_price > 0:
                position["mfe_pct"] = max(position["mfe_pct"], (h - entry_price) / entry_price)
                position["mae_pct"] = min(position["mae_pct"], (l - entry_price) / entry_price)

            exit_reason = None
            exit_price  = price

            if price <= stop:
                exit_reason = "stop_loss"
                exit_price  = stop
            elif price >= target:
                exit_reason = "take_profit"
                exit_price  = target
            elif elapsed_h >= time_stop:
                exit_reason = "time_stop"

            if exit_reason:
                # Apply exit slippage (sell into worse price) and deduct round-trip fees
                exit_price_net = exit_price * (1 - _slip_side)
                pnl_pct_gross  = (exit_price_net - entry_price) / entry_price
                pnl_pct        = pnl_pct_gross - 2 * _fee_side
                trades.append({
                    "entry_time":   entry_ts,
                    "exit_time":    ts,
                    "symbol":       symbol,
                    "mode":         mode,
                    "regime":       position.get("regime", "UNKNOWN"),
                    "entry_price":  entry_price,
                    "exit_price":   exit_price_net,
                    "pnl_pct":      pnl_pct,
                    "exit_reason":  exit_reason,
                    "hold_hours":   elapsed_h,
                    "mfe_pct":      round(position["mfe_pct"], 4),
                    "mae_pct":      round(position["mae_pct"], 4),
                    "cost_pct":     round(2 * (_fee_side + _slip_side), 6),
                })
                position = None
            continue   # no abrir nueva posición en la misma vela que se cierra

        # Evaluar entrada
        # ── Régimen: detectar y filtrar antes del score ───────────────────────
        regime = detect_symbol_regime(data)
        if regime_filter and not is_forex:
            if regime in ("BEAR", "STRONG_BEAR"):
                continue   # no operar long en mercado bajista

        if is_forex:
            result    = score_forex(data, symbol)
            score_val = result["total"]
            direction = result["direction"]
            dyn_thr   = result["threshold"]
            passes    = score_val >= dyn_thr
        else:
            result    = calculate_signal_score(data, symbol, regime=regime)
            score_val = result["total"]
            direction = result["direction"]
            passes    = score_val >= threshold

        if not passes or direction != "LONG":
            continue

        # ATR mínimo — forex usa ATR absoluto (EUR/USD ATR% nunca llega a 0.5%)
        if atr == 0:
            continue
        if not is_forex and (atr / price) < 0.005:
            continue

        # Filtro pullback: solo para equities (no para forex mean-reversion)
        # Forex entra precisamente cuando el precio está en la parte baja del rango
        if not is_forex:
            high_20 = data.get("high_20", price)
            low_20  = data.get("low_20",  price)
            rng = high_20 - low_20
            if rng > 0:
                pos_in_range = (price - low_20) / rng
                if pos_in_range < 0.40:
                    continue

        stop   = max(data.get("swing_low", price * 0.97), price - atr * sl_mult)
        target = price + atr * tp_mult
        # Slippage en entrada: compramos a un precio ligeramente peor
        entry_price_net = price * (1 + _slip_side)

        position = {
            "entry_price": entry_price_net,
            "entry_price_raw": price,
            "entry_ts":    ts,
            "regime":      regime,
            "stop":        stop,
            "target":      target,
            "score":       score_val,
            "mfe_pct":     0.0,
            "mae_pct":     0.0,
        }

    # Cerrar posición abierta al final del período (mark-to-market)
    if position is not None and not df.empty:
        last_row       = df.iloc[-1]
        exit_price_raw = float(last_row["close"])
        # Slippage en salida: vendemos a un precio ligeramente peor
        exit_price_net = exit_price_raw * (1 - _slip_side)
        entry_price    = position["entry_price"]
        # P&L neto = precio neto − fees de ambos lados
        pnl_pct_gross  = (exit_price_net - entry_price) / entry_price
        pnl_pct        = pnl_pct_gross - 2 * _fee_side
        trades.append({
            "entry_time":   position["entry_ts"],
            "exit_time":    df.index[-1],
            "symbol":       symbol,
            "mode":         mode,
            "regime":       position.get("regime", "UNKNOWN"),
            "entry_price":  entry_price,
            "exit_price":   exit_price_net,
            "pnl_pct":      pnl_pct,
            "exit_reason":  "end_of_period",
            "hold_hours":   0.0,
            "mfe_pct":      round(position["mfe_pct"], 4),
            "mae_pct":      round(position["mae_pct"], 4),
            "cost_pct":     round(2 * (_fee_side + _slip_side), 6),
        })

    return trades


# ── Estadísticas ──────────────────────────────────────────────────────────────

def calculate_stats(trades: List[dict]) -> dict:
    """Calcula métricas de rendimiento a partir de la lista de trades (P&L ya neto de costos)."""
    if not trades:
        return {
            "total_trades": 0, "winners": 0, "losers": 0,
            "win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0,
            "profit_factor": 0.0, "total_pnl_pct": 0.0,
            "max_drawdown": 0.0, "sharpe_ratio": 0.0,
            "max_consecutive_losses": 0,
            "avg_cost_pct": 0.0,
        }

    pnls    = [t["pnl_pct"] for t in trades]
    winners = [p for p in pnls if p > 0]
    losers  = [p for p in pnls if p <= 0]

    win_rate = len(winners) / len(pnls)
    avg_win  = sum(winners) / len(winners) if winners else 0.0
    avg_loss = sum(losers)  / len(losers)  if losers  else 0.0

    gross_profit = sum(winners) if winners else 0.0
    gross_loss   = abs(sum(losers)) if losers else 0.0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    # Drawdown máximo (equity curve acumulada)
    equity   = 1.0
    peak     = 1.0
    max_dd   = 0.0
    for p in pnls:
        equity *= (1 + p)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak
        if dd > max_dd:
            max_dd = dd

    # Sharpe aproximado (ratio retorno / std, sin risk-free)
    import statistics
    if len(pnls) >= 2:
        std = statistics.stdev(pnls)
        sharpe = (sum(pnls) / len(pnls)) / std * math.sqrt(len(pnls)) if std > 0 else 0.0
    else:
        sharpe = 0.0

    # Máximo de pérdidas consecutivas
    max_consec = 0
    current    = 0
    for p in pnls:
        if p <= 0:
            current += 1
            max_consec = max(max_consec, current)
        else:
            current = 0

    avg_cost = (sum(t.get("cost_pct", 0.0) for t in trades) / len(trades)
                if trades else 0.0)

    return {
        "total_trades":            len(trades),
        "winners":                 len(winners),
        "losers":                  len(losers),
        "win_rate":                win_rate,
        "avg_win":                 avg_win,
        "avg_loss":                avg_loss,
        "profit_factor":           profit_factor,
        "total_pnl_pct":           sum(pnls),
        "max_drawdown":            max_dd,
        "sharpe_ratio":            sharpe,
        "max_consecutive_losses":  max_consec,
        "avg_cost_pct":            avg_cost,
    }


# ── Impresión ─────────────────────────────────────────────────────────────────

def print_stats(stats: dict, label: str = "") -> None:
    if label:
        print(f"\n  {'─'*40}")
        print(f"  {label}")
        print(f"  {'─'*40}")
    print(f"  Trades totales:       {stats['total_trades']}")
    print(f"  Ganadores:            {stats['winners']}")
    print(f"  Perdedores:           {stats['losers']}")
    print(f"  Win rate:             {stats['win_rate']:.1%}")
    print(f"  Avg win:              {stats['avg_win']:+.2%}")
    print(f"  Avg loss:             {stats['avg_loss']:+.2%}")
    print(f"  Profit factor:        {stats['profit_factor']:.2f}")
    print(f"  P&L total acumulado:  {stats['total_pnl_pct']:+.2%}  (neto de costos)")
    print(f"  Costo medio/trade:    {stats.get('avg_cost_pct', 0):.3%}  (fees + slippage R/T)")
    print(f"  Max drawdown:         {stats['max_drawdown']:.1%}")
    print(f"  Sharpe (aprox):       {stats['sharpe_ratio']:.2f}")
    print(f"  Max pérd. consec.:    {stats['max_consecutive_losses']}")


def _robustez(stats_in: dict, stats_out: dict) -> None:
    print(f"\n  {'─'*40}")
    print(f"  === ROBUSTEZ ===")
    print(f"  {'─'*40}")

    degradacion = stats_in["win_rate"] - stats_out["win_rate"]
    print(f"  Degradación win rate IS→OOS: {degradacion:+.1%}")
    if degradacion < 0.10:
        print("  ✅ Sistema robusto (degradación < 10%)")
    elif degradacion < 0.20:
        print("  ⚠️  Degradación moderada (10-20%)")
    else:
        print("  ❌ Overfitting probable (> 20%)")

    pf_in  = stats_in["profit_factor"]
    pf_out = stats_out["profit_factor"]
    print(f"  Profit factor IS: {pf_in:.2f} | OOS: {pf_out:.2f}")

    dd_in  = stats_in["max_drawdown"]
    dd_out = stats_out["max_drawdown"]
    print(f"  Max drawdown IS:  {dd_in:.1%} | OOS: {dd_out:.1%}")


# ── Backtest completo ─────────────────────────────────────────────────────────

def _print_regime_cohorts(trades: List[dict], label: str = "") -> None:
    """Imprime breakdown de rendimiento por régimen de mercado."""
    from collections import defaultdict
    by_regime: dict = defaultdict(list)
    for t in trades:
        by_regime[t.get("regime", "UNKNOWN")].append(t["pnl_pct"])

    if not by_regime:
        return

    order = ["STRONG_BULL", "BULL", "NEUTRAL", "BEAR", "STRONG_BEAR", "UNKNOWN"]
    print(f"\n  {'─'*55}")
    if label:
        print(f"  COHORTES POR RÉGIMEN — {label}")
    else:
        print(f"  COHORTES POR RÉGIMEN")
    print(f"  {'─'*55}")
    print(f"  {'Régimen':<14} {'N':>4}  {'WR':>6}  {'Avg':>7}  {'PF':>6}  {'Total':>8}")
    print(f"  {'─'*14} {'─'*4}  {'─'*6}  {'─'*7}  {'─'*6}  {'─'*8}")
    for regime in order:
        pnls = by_regime.get(regime)
        if not pnls:
            continue
        wins   = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        wr     = len(wins) / len(pnls)
        avg    = sum(pnls) / len(pnls)
        pf     = sum(wins) / abs(sum(losses)) if losses and wins else float("inf")
        total  = sum(pnls)
        pf_str = f"{pf:.2f}" if pf != float("inf") else "  ∞"
        flag   = "✅" if pf >= 1.5 and wr >= 0.45 else ("⚠️ " if pf >= 1.0 else "❌")
        print(f"  {regime:<14} {len(pnls):>4}  {wr:>6.1%}  {avg:>+6.2f}%  {pf_str:>6}  {total:>+7.2f}% {flag}")


def run_backtest(symbol: str, period: str = "2y", threshold: int = 80,
                 mode: str = "SWING") -> None:
    market = "forex" if symbol in FOREX_SYMBOLS else (
        "crypto" if symbol.endswith("-USD") else "usa"
    )
    # Forex siempre QUICK; crypto puede ser QUICK
    if market in ("forex", "crypto"):
        mode = "QUICK"

    print(f"\n{'═'*55}")
    print(f"  BACKTEST: {symbol}  |  {period}  |  {mode}")
    print(f"{'═'*55}")

    df = download_data(symbol, period=period)
    if df is None:
        return

    df_in, df_out = split_data(df)
    n_in  = len(df_in)
    n_out = len(df_out)
    ts_in_start  = df_in.index[0]
    ts_in_end    = df_in.index[-1]
    ts_out_start = df_out.index[0]
    ts_out_end   = df_out.index[-1]

    print(f"\n  In-Sample  ({n_in:>5} velas): {ts_in_start}  →  {ts_in_end}")
    print(f"  Out-Sample ({n_out:>5} velas): {ts_out_start}  →  {ts_out_end}")

    # ── Con filtro de régimen (comportamiento nuevo) ───────────────────────────
    print("\n=== IN-SAMPLE (70%) — CON FILTRO RÉGIMEN ===")
    trades_in = simulate_strategy(df_in,  symbol, market=market,
                                  threshold=threshold, mode=mode, regime_filter=True)
    stats_in  = calculate_stats(trades_in)
    print_stats(stats_in)
    _print_regime_cohorts(trades_in, "IS")

    print("\n=== OUT-OF-SAMPLE (30%) — CON FILTRO RÉGIMEN ===")
    trades_out = simulate_strategy(df_out, symbol, market=market,
                                   threshold=threshold, mode=mode, regime_filter=True)
    stats_out  = calculate_stats(trades_out)
    print_stats(stats_out)
    _print_regime_cohorts(trades_out, "OOS")

    _robustez(stats_in, stats_out)

    # ── Sin filtro de régimen (comportamiento anterior — comparativo) ──────────
    print(f"\n{'─'*55}")
    print("  COMPARATIVO: SIN filtro de régimen (baseline)")
    print(f"{'─'*55}")
    trades_in_base  = simulate_strategy(df_in,  symbol, market=market,
                                        threshold=threshold, mode=mode, regime_filter=False)
    trades_out_base = simulate_strategy(df_out, symbol, market=market,
                                        threshold=threshold, mode=mode, regime_filter=False)
    stats_in_base   = calculate_stats(trades_in_base)
    stats_out_base  = calculate_stats(trades_out_base)

    print(f"\n  {'Métrica':<25} {'SIN filtro IS':>14} {'CON filtro IS':>14}")
    print(f"  {'─'*25} {'─'*14} {'─'*14}")
    print(f"  {'Trades':.<25} {stats_in_base['total_trades']:>14} {stats_in['total_trades']:>14}")
    print(f"  {'Win rate':.<25} {stats_in_base['win_rate']:>13.1%} {stats_in['win_rate']:>13.1%}")
    print(f"  {'Profit factor':.<25} {stats_in_base['profit_factor']:>14.2f} {stats_in['profit_factor']:>14.2f}")
    print(f"  {'Avg trade':.<25} {stats_in_base['total_pnl_pct']/max(stats_in_base['total_trades'],1):>+13.2f}% {stats_in['total_pnl_pct']/max(stats_in['total_trades'],1):>+13.2f}%")
    print(f"  {'Max drawdown':.<25} {stats_in_base['max_drawdown']:>13.1%} {stats_in['max_drawdown']:>13.1%}")
    print(f"\n  {'Métrica':<25} {'SIN filtro OOS':>14} {'CON filtro OOS':>14}")
    print(f"  {'─'*25} {'─'*14} {'─'*14}")
    print(f"  {'Trades':.<25} {stats_out_base['total_trades']:>14} {stats_out['total_trades']:>14}")
    print(f"  {'Win rate':.<25} {stats_out_base['win_rate']:>13.1%} {stats_out['win_rate']:>13.1%}")
    print(f"  {'Profit factor':.<25} {stats_out_base['profit_factor']:>14.2f} {stats_out['profit_factor']:>14.2f}")
    print(f"  {'Max drawdown':.<25} {stats_out_base['max_drawdown']:>13.1%} {stats_out['max_drawdown']:>13.1%}")

    # Detalle de los últimos 10 trades OOS (con filtro)
    if trades_out:
        print(f"\n  Últimos trades OOS (con filtro régimen):")
        print(f"  {'Entrada':<20} {'Régimen':<12} {'P&L':>7}  {'Razón'}")
        print(f"  {'─'*20} {'─'*12} {'─'*7}  {'─'*15}")
        for t in trades_out[-10:]:
            entry  = str(t["entry_time"])[:16]
            regime = t.get("regime", "?")[:11]
            pnl    = f"{t['pnl_pct']:+.2f}%"
            why    = t["exit_reason"]
            mark   = "✅" if t["pnl_pct"] > 0 else "❌"
            print(f"  {entry:<20} {regime:<12} {pnl:>7}  {why} {mark}")



# ── Walk-Forward ──────────────────────────────────────────────────────────────

def walk_forward(symbol: str, windows: int = 5, period: str = "2y",
                 threshold: int = 80) -> None:
    market = "forex" if symbol in FOREX_SYMBOLS else (
        "crypto" if symbol.endswith("-USD") else "usa"
    )
    mode = "QUICK" if market in ("forex", "crypto") else "SWING"

    print(f"\n{'═'*55}")
    print(f"  WALK-FORWARD: {symbol}  |  {windows} ventanas  |  {mode}")
    print(f"{'═'*55}")

    df = download_data(symbol, period=period)
    if df is None:
        return

    total    = len(df)
    win_size = total // windows

    wf_results = []
    for i in range(windows):
        start = i * win_size
        end   = start + win_size if i < windows - 1 else total
        chunk = df.iloc[start:end].copy()

        df_in, df_out = split_data(chunk)
        if len(df_in) < 50 or len(df_out) < 20:
            print(f"  Ventana {i+1}: datos insuficientes — omitida")
            continue

        trades_in  = simulate_strategy(df_in,  symbol, market=market,
                                       threshold=threshold, mode=mode)
        trades_out = simulate_strategy(df_out, symbol, market=market,
                                       threshold=threshold, mode=mode)
        stats_in   = calculate_stats(trades_in)
        stats_out  = calculate_stats(trades_out)
        degradacion = stats_in["win_rate"] - stats_out["win_rate"]
        wf_results.append((stats_in, stats_out, degradacion, chunk.index[0], chunk.index[-1]))

    if not wf_results:
        print("  Sin resultados.")
        return

    print(f"\n  {'#':<4} {'Período':<22} {'IS trades':>9} {'IS WR':>7} {'OOS WR':>7} {'Degr':>7} {'Robusto'}")
    print(f"  {'─'*4} {'─'*22} {'─'*9} {'─'*7} {'─'*7} {'─'*7} {'─'*7}")
    for idx, (si, so, deg, ts_start, ts_end) in enumerate(wf_results, 1):
        periodo = f"{str(ts_start)[:10]}…{str(ts_end)[:10]}"
        robusto = "✅" if deg < 0.10 else ("⚠️ " if deg < 0.20 else "❌")
        print(f"  {idx:<4} {periodo:<22} {si['total_trades']:>9} "
              f"{si['win_rate']:>7.1%} {so['win_rate']:>7.1%} "
              f"{deg:>+7.1%} {robusto}")

    # Resumen de consistencia
    oos_wrs = [so["win_rate"] for _, so, *_ in wf_results]
    avg_oos = sum(oos_wrs) / len(oos_wrs)
    std_oos = (sum((w - avg_oos) ** 2 for w in oos_wrs) / len(oos_wrs)) ** 0.5

    print(f"\n  Win rate OOS promedio: {avg_oos:.1%}")
    print(f"  Desviación estándar:   {std_oos:.1%}")
    if std_oos < 0.10:
        print("  ✅ Alta consistencia entre ventanas (std < 10%)")
    elif std_oos < 0.20:
        print("  ⚠️  Consistencia moderada (std 10-20%)")
    else:
        print("  ❌ Alta varianza entre ventanas — estrategia inestable")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="STOA Backtester")
    parser.add_argument("--symbol",       default="AAPL",  help="Símbolo yfinance")
    parser.add_argument("--period",       default="2y",    help="Período (ej: 1y, 2y)")
    parser.add_argument("--threshold",    default=80, type=int,
                        help="Score mínimo para entrada (default: 80)")
    parser.add_argument("--mode",         default="SWING",
                        choices=["SWING", "QUICK"],
                        help="Modo de estrategia")
    parser.add_argument("--walk-forward", action="store_true",
                        help="Ejecutar walk-forward analysis")
    args = parser.parse_args()

    if args.walk_forward:
        walk_forward(args.symbol, period=args.period, threshold=args.threshold)
    else:
        run_backtest(args.symbol, period=args.period,
                     threshold=args.threshold, mode=args.mode)
