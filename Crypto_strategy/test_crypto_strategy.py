"""
tests/test_crypto_strategy.py — Tests mínimos de la estrategia Crypto Trend Pullback v1.

Cubre los 8 casos requeridos:
  1. Estrategia solo corre en market == "crypto"
  2. No se ejecuta sobre equities
  3. Bloquea altcoins cuando BTC está débil
  4. Bloquea activos fuera de atr_ratio
  5. Bloquea precio extendido
  6. Permite entrada cuando el setup sí cumple
  7. No abre shorts
  8. Respeta el límite de riesgo

Ejecutar:
  cd Stoa_trading_24
  python -m pytest tests/test_crypto_strategy.py -v
"""

import sys
import os
import pytest

# Agregar directorio padre al path para imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures: datos de mercado sintéticos
# ─────────────────────────────────────────────────────────────────────────────

def _bullish_data(symbol="ETH-USD", price=3000.0) -> dict:
    """Datos sintéticos de un activo en régimen BULLISH con setup válido."""
    atr = price * 0.025  # 2.5% ATR — dentro del rango 1.5%-8%
    return {
        "symbol":         symbol,
        "price":          price,
        "open":           price * 0.994,   # cierra más alto → vela alcista (0.6% cuerpo)
        "close_prev":     price * 0.997,
        "candle_body":    atr * 0.30,      # 0.30 × ATR → supera el mínimo de 0.25 × ATR
        "ema20":          price * 0.996,   # precio justo sobre EMA20 (pullback)
        "ema50":          price * 0.990,
        "ema200":         price * 0.960,
        "rsi":            52.0,             # zona media válida
        "rsi_prev2":      49.0,             # RSI girando al alza
        "macd_hist":      0.5,              # positivo
        "macd_hist_prev": 0.3,
        "atr":            atr,
        "atr_ratio":      0.025,            # 2.5% — dentro del rango
        "adx":            28.0,             # tendencia fuerte
        "volume":         1_000_000.0,
        "vol_ratio":      1.2,              # volumen normal
        "swing_low":      price * 0.982,
    }


def _btc_strong() -> dict:
    """BTC en contexto alcista."""
    return {
        "symbol": "BTC-USD",
        "price":  65_000.0,
        "ema50":  63_000.0,
        "ema200": 58_000.0,
        "adx":    30.0,
        "atr_ratio": 0.020,
        "atr":    1300.0,
    }


def _btc_weak() -> dict:
    """BTC débil: precio bajo EMA50."""
    d = _btc_strong()
    d["price"] = 58_000.0  # por debajo de ema50=63_000
    return d


# ─────────────────────────────────────────────────────────────────────────────
# TEST 1: Guard de mercado — solo corre en "crypto"
# ─────────────────────────────────────────────────────────────────────────────

class TestMarketGuard:

    def test_raises_on_non_crypto_market(self):
        """La estrategia debe lanzar ValueError si market != 'crypto'."""
        from crypto_strategy import _assert_crypto_market

        with pytest.raises(ValueError, match="EXCLUSIVA para market='crypto'"):
            _assert_crypto_market("usa")

    def test_raises_on_europe(self):
        from crypto_strategy import _assert_crypto_market
        with pytest.raises(ValueError):
            _assert_crypto_market("europe")

    def test_raises_on_forex(self):
        from crypto_strategy import _assert_crypto_market
        with pytest.raises(ValueError):
            _assert_crypto_market("forex")

    def test_raises_on_asia(self):
        from crypto_strategy import _assert_crypto_market
        with pytest.raises(ValueError):
            _assert_crypto_market("asia")

    def test_passes_on_crypto(self):
        """No debe lanzar excepción con market='crypto'."""
        from crypto_strategy import _assert_crypto_market
        _assert_crypto_market("crypto")  # no debe lanzar


# ─────────────────────────────────────────────────────────────────────────────
# TEST 2: No se ejecuta sobre equities (universo)
# ─────────────────────────────────────────────────────────────────────────────

class TestCryptoUniverse:

    def test_universe_contains_only_crypto_pairs(self):
        """Todos los símbolos del universo deben ser pares -USD."""
        from crypto_config import CRYPTO_UNIVERSE
        for sym in CRYPTO_UNIVERSE:
            assert sym.endswith("-USD"), f"{sym} no es par crypto válido"

    def test_universe_no_equity_symbols(self):
        """No deben existir símbolos de equity en el universo."""
        from crypto_config import CRYPTO_UNIVERSE
        equity_symbols = ["AAPL", "MSFT", "NVDA", "GOOGL", "TSLA", "META",
                          "AMZN", "GS", "INTC", "SAP", "SPY", "QQQ"]
        for eq in equity_symbols:
            assert eq not in CRYPTO_UNIVERSE, f"Equity {eq} encontrado en CRYPTO_UNIVERSE"

    def test_universe_no_forex_symbols(self):
        """No deben existir símbolos forex en el universo."""
        from crypto_config import CRYPTO_UNIVERSE
        forex_symbols = ["EUR/USD", "GBP/USD", "USD/JPY", "EURUSD"]
        for fx in forex_symbols:
            assert fx not in CRYPTO_UNIVERSE


# ─────────────────────────────────────────────────────────────────────────────
# TEST 3: Filtro BTC — bloquea altcoins cuando BTC está débil
# ─────────────────────────────────────────────────────────────────────────────

class TestBtcFilter:

    def test_altcoin_blocked_when_btc_weak(self):
        """ETH debe ser rechazado cuando BTC está débil."""
        from btc_context_filter import check_btc_context
        passes, reason = check_btc_context("ETH-USD", _btc_weak())
        assert not passes
        assert "btc_price_below_ema50" in reason

    def test_altcoin_passes_when_btc_strong(self):
        """ETH debe pasar cuando BTC está fuerte."""
        from btc_context_filter import check_btc_context
        passes, reason = check_btc_context("ETH-USD", _btc_strong())
        assert passes
        assert reason == "btc_context_ok"

    def test_btc_bypasses_own_filter(self):
        """BTC no debe validarse a sí mismo."""
        from btc_context_filter import check_btc_context
        # BTC débil no debe bloquear BTC
        passes, reason = check_btc_context("BTC-USD", _btc_weak())
        assert passes
        assert reason == "btc_is_guide_asset"

    def test_blocked_when_btc_data_unavailable(self):
        """Sin datos de BTC, las altcoins deben ser bloqueadas por seguridad."""
        from btc_context_filter import check_btc_context
        passes, reason = check_btc_context("SOL-USD", None)
        assert not passes
        assert "unavailable" in reason

    def test_blocked_when_btc_ema50_below_ema200(self):
        """Altcoin bloqueada cuando EMA50 de BTC < EMA200 de BTC."""
        from btc_context_filter import check_btc_context
        btc = _btc_strong()
        btc["ema50"]  = 55_000.0   # EMA50 < EMA200
        btc["ema200"] = 60_000.0
        passes, reason = check_btc_context("AVAX-USD", btc)
        assert not passes
        assert "btc_ema50_below_ema200" in reason


# ─────────────────────────────────────────────────────────────────────────────
# TEST 4: Filtro de volatilidad ATR
# ─────────────────────────────────────────────────────────────────────────────

class TestVolatilityFilter:

    def test_blocked_atr_too_low(self):
        """atr_ratio < 0.015 debe bloquear la señal."""
        from crypto_signals import filter_volatility
        data = {"symbol": "ADA-USD", "atr_ratio": 0.010}
        result = filter_volatility(data)
        assert not result
        assert "too_low" in result.reason

    def test_blocked_atr_too_high(self):
        """atr_ratio > 0.08 debe bloquear la señal."""
        from crypto_signals import filter_volatility
        data = {"symbol": "SOL-USD", "atr_ratio": 0.095}
        result = filter_volatility(data)
        assert not result
        assert "too_high" in result.reason

    def test_passes_atr_in_range(self):
        """atr_ratio en rango [0.015, 0.08] debe pasar."""
        from crypto_signals import filter_volatility
        for ratio in [0.015, 0.025, 0.05, 0.079]:
            data = {"symbol": "BTC-USD", "atr_ratio": ratio}
            result = filter_volatility(data)
            assert result, f"atr_ratio={ratio} debería pasar"

    def test_boundary_exactly_at_min(self):
        """Exactamente en el mínimo debe pasar."""
        from crypto_signals import filter_volatility
        data = {"symbol": "ETH-USD", "atr_ratio": 0.015}
        result = filter_volatility(data)
        assert result


# ─────────────────────────────────────────────────────────────────────────────
# TEST 5: Filtro de extensión de precio
# ─────────────────────────────────────────────────────────────────────────────

class TestExtensionFilter:

    def test_blocked_price_too_extended(self):
        """Precio > 2.5 ATR sobre EMA20 debe bloquearse."""
        from crypto_signals import filter_extension
        price = 100.0
        atr   = 2.0
        ema20 = price - (3.0 * atr)   # precio 3 ATR sobre EMA20 → extendido
        data  = {"symbol": "LINK-USD", "price": price, "ema20": ema20, "atr": atr}
        result = filter_extension(data)
        assert not result
        assert "extended" in result.reason

    def test_passes_price_near_ema20(self):
        """Precio cerca de EMA20 (pullback válido) debe pasar."""
        from crypto_signals import filter_extension
        price = 100.0
        atr   = 2.0
        ema20 = price * 1.001  # precio levemente bajo EMA20
        data  = {"symbol": "SOL-USD", "price": price, "ema20": ema20, "atr": atr}
        result = filter_extension(data)
        assert result

    def test_boundary_exactly_at_max(self):
        """Exactamente en 2.5 ATR debe pasar (límite inclusivo)."""
        from crypto_signals import filter_extension
        price = 100.0
        atr   = 2.0
        ema20 = price - (2.5 * atr)
        data  = {"symbol": "ETH-USD", "price": price, "ema20": ema20, "atr": atr}
        result = filter_extension(data)
        assert result


# ─────────────────────────────────────────────────────────────────────────────
# TEST 6: Setup válido completo — permite entrada
# ─────────────────────────────────────────────────────────────────────────────

class TestValidSetup:

    def test_full_valid_setup_passes_all_filters(self):
        """Un setup completo válido debe pasar todos los filtros de señal."""
        from crypto_signals import evaluate_entry_signal
        data = _bullish_data("ETH-USD")
        result = evaluate_entry_signal(data)
        assert result, f"Setup válido rechazado: {result.reason}"

    def test_regime_bullish_is_eligible(self):
        """Régimen BULLISH debe permitir búsqueda de LONG."""
        from crypto_regime import detect_regime, is_eligible_for_long
        data = _bullish_data()
        regime = detect_regime(data)
        assert regime == "BULLISH"
        assert is_eligible_for_long(regime)

    def test_regime_bearish_not_eligible(self):
        """Régimen BEARISH no debe ser elegible."""
        from crypto_regime import detect_regime, is_eligible_for_long
        data = _bullish_data()
        data["ema50"]  = data["price"] * 0.95   # EMA50 < EMA200
        data["ema200"] = data["price"] * 0.98
        data["price"]  = data["ema50"] * 0.99   # precio < EMA50
        regime = detect_regime(data)
        assert not is_eligible_for_long(regime)

    def test_regime_neutral_not_eligible(self):
        """Régimen NEUTRAL no debe ser elegible."""
        from crypto_regime import is_eligible_for_long
        assert not is_eligible_for_long("NEUTRAL")


# ─────────────────────────────────────────────────────────────────────────────
# TEST 7: No abre shorts
# ─────────────────────────────────────────────────────────────────────────────

class TestLongOnly:

    def test_no_short_regime(self):
        """Régimen BEARISH no genera LONG ni SHORT — simplemente no opera."""
        from crypto_regime import is_eligible_for_long
        # BEARISH → no elegible para LONG → sistema no abre nada
        assert not is_eligible_for_long("BEARISH")

    def test_no_short_in_universe(self):
        """El universo no incluye instrumentos inversos ni shorts."""
        from crypto_config import CRYPTO_UNIVERSE
        short_patterns = ["-SHORT", "_SHORT", "BEAR", "INVERSE", "3X"]
        for sym in CRYPTO_UNIVERSE:
            for pattern in short_patterns:
                assert pattern not in sym.upper(), \
                    f"Símbolo corto detectado en universo: {sym}"

    def test_evaluate_entry_only_returns_long_signal(self):
        """evaluate_entry_signal solo puede confirmar LONG — nunca SHORT."""
        from crypto_signals import evaluate_entry_signal
        # El módulo no tiene lógica de SHORT — solo pasa/no-pasa
        data = _bullish_data()
        result = evaluate_entry_signal(data)
        # Si pasa, es implícitamente LONG. Verificar que no hay campo "direction=SHORT"
        assert result.details.get("direction", "LONG") != "SHORT"

    def test_risk_manager_no_short_qty(self):
        """El cálculo de sizing solo produce cantidades positivas."""
        from crypto_risk_manager import calculate_position_size
        qty = calculate_position_size(
            capital=50_000, entry=3000, stop_loss=2940
        )
        assert qty > 0, "La cantidad debe ser positiva (LONG only)"


# ─────────────────────────────────────────────────────────────────────────────
# TEST 8: Límites de riesgo
# ─────────────────────────────────────────────────────────────────────────────

class TestRiskLimits:

    def test_max_positions_blocks_new_entry(self):
        """Al tener 3 posiciones abiertas, no debe abrirse una cuarta."""
        from crypto_risk_manager import validate_portfolio_risk
        ok, reason = validate_portfolio_risk(
            open_positions=3,
            current_total_risk_pct=0.015,
            new_risk_pct=0.005,
        )
        assert not ok
        assert "max_positions_reached" in reason

    def test_max_total_risk_blocks_entry(self):
        """Riesgo agregado > 2% debe bloquear nueva entrada."""
        from crypto_risk_manager import validate_portfolio_risk
        ok, reason = validate_portfolio_risk(
            open_positions=2,
            current_total_risk_pct=0.018,
            new_risk_pct=0.005,   # 0.018 + 0.005 = 0.023 > 0.02
        )
        assert not ok
        assert "max_total_risk_exceeded" in reason

    def test_risk_within_limits_passes(self):
        """Riesgo dentro de límites debe pasar."""
        from crypto_risk_manager import validate_portfolio_risk
        ok, reason = validate_portfolio_risk(
            open_positions=1,
            current_total_risk_pct=0.005,
            new_risk_pct=0.005,
        )
        assert ok

    def test_position_size_respects_max_risk(self):
        """El sizing nunca debe superar CRYPTO_MAX_RISK_TRADE."""
        from crypto_risk_manager import calculate_position_size
        from crypto_config import CRYPTO_MAX_RISK_TRADE

        capital   = 50_000.0
        entry     = 3000.0
        stop      = 2940.0    # riesgo = 60 / 3000 = 2% por unidad
        risk_unit = entry - stop

        # Con risk_pct = max, la pérdida máxima debe ser capital * MAX_RISK
        qty = calculate_position_size(capital, entry, stop, risk_pct=CRYPTO_MAX_RISK_TRADE)
        max_loss = qty * risk_unit
        expected_max = capital * CRYPTO_MAX_RISK_TRADE

        assert abs(max_loss - expected_max) < 1.0, \
            f"max_loss={max_loss:.2f} expected={expected_max:.2f}"

    def test_stop_loss_always_below_entry(self):
        """El stop loss siempre debe ser menor que el precio de entrada."""
        from crypto_risk_manager import calculate_stop_loss
        data = _bullish_data()
        stop = calculate_stop_loss(data)
        assert stop < data["price"], \
            f"SL={stop:.4f} debe ser < entry={data['price']:.4f}"

    def test_tp2_greater_than_tp1(self):
        """TP2 siempre debe ser mayor que TP1."""
        from crypto_risk_manager import calculate_take_profits
        tp = calculate_take_profits(entry=3000.0, stop_loss=2940.0)
        assert tp["tp2_price"] > tp["tp1_price"]

    def test_tp1_greater_than_entry(self):
        """TP1 debe ser mayor que el precio de entrada."""
        from crypto_risk_manager import calculate_take_profits
        tp = calculate_take_profits(entry=3000.0, stop_loss=2940.0)
        assert tp["tp1_price"] > 3000.0


# ─────────────────────────────────────────────────────────────────────────────
# Smoke tests adicionales
# ─────────────────────────────────────────────────────────────────────────────

class TestSmokeTests:

    def test_config_values_are_sane(self):
        """Verificar que los valores de config no sean absurdos."""
        from crypto_config import (
            CRYPTO_ATR_RATIO_MIN, CRYPTO_ATR_RATIO_MAX,
            CRYPTO_MAX_POSITIONS, CRYPTO_RISK_PER_TRADE,
            CRYPTO_MAX_RISK_TRADE, CRYPTO_MAX_TOTAL_RISK,
        )
        assert 0 < CRYPTO_ATR_RATIO_MIN < CRYPTO_ATR_RATIO_MAX < 1
        assert 1 <= CRYPTO_MAX_POSITIONS <= 5
        assert 0 < CRYPTO_RISK_PER_TRADE <= CRYPTO_MAX_RISK_TRADE
        assert CRYPTO_MAX_TOTAL_RISK >= CRYPTO_MAX_RISK_TRADE

    def test_regime_neutral_on_bad_data(self):
        """Datos inválidos deben producir NEUTRAL, no crash."""
        from crypto_regime import detect_regime
        regime = detect_regime({"price": 0, "ema50": 0, "ema200": 0, "adx": 0})
        assert regime == "NEUTRAL"

    def test_swing_low_detection(self):
        """El swing low debe ser menor que el precio actual."""
        import pandas as pd

        # Implementación inline para no depender del import de crypto_data
        def _detect_swing_low(low_series, lookback=10):
            if len(low_series) < lookback + 1:
                return float(low_series.min())
            window = low_series.iloc[-(lookback + 1):-1]
            return float(window.min())

        lows = pd.Series([100, 99, 98, 97, 98, 99, 100, 101, 102, 103, 104])
        swing = _detect_swing_low(lows, lookback=10)
        assert swing < 104   # debe encontrar el low, no el precio actual
        assert swing == 97.0  # el mínimo absoluto del período
