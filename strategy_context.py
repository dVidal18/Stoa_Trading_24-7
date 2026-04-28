"""
strategy_context.py — Detección automática de estrategia óptima.

Módulo que detecta qué estrategia usar basándose en indicadores técnicos:
  • GAP: Brecha significativa (> 2%)
  • TREND: Tendencia clara (ADX > 25)
  • MEAN_REVERSION: Mercado lateral (ADX < 20)

IMPORTANTE:
  - No es perfecto (imposible saber qué estrategia va a funcionar)
  - Es HEURÍSTICA, no ciencia exacta
  - Puede cambiar símbolo a símbolo y ciclo a ciclo
  - Default TREND si ambiguo (conservador)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class TechnicalIndicators:
    """Contenedor de indicadores técnicos.

    Atributos:
        ema50: Media móvil exponencial 50 períodos
        ema200: Media móvil exponencial 200 períodos
        rsi: Relative Strength Index (0-100)
        adx: Average Directional Index (0-100)
        macd_hist: MACD histograma
        bb_upper: Bollinger Band superior
        bb_lower: Bollinger Band inferior
        bb_middle: Bollinger Band media
        vol_ratio: Relación de volumen actual vs promedio
        price: Precio actual
        high_20: Máximo de últimos 20 períodos
        low_20: Mínimo de últimos 20 períodos
        prev_close: Cierre anterior
    """

    ema50: float
    ema200: float
    rsi: float
    adx: float
    macd_hist: float
    bb_upper: float
    bb_lower: float
    bb_middle: float
    vol_ratio: float
    price: float
    high_20: float
    low_20: float
    prev_close: float

    @property
    def ema_alignment(self) -> str:
        """Retorna 'ABOVE', 'BELOW', o 'CROSSING' según EMA50 vs EMA200."""
        if self.ema200 == 0:
            return "NEUTRAL"
        ratio = (self.ema50 - self.ema200) / self.ema200
        if ratio > 0.002:
            return "ABOVE"
        elif ratio < -0.002:
            return "BELOW"
        else:
            return "CROSSING"

    @property
    def rsi_regime(self) -> str:
        """Retorna régimen de RSI: 'OVERSOLD', 'OVERBOUGHT', 'NEUTRAL'."""
        if self.rsi < 30:
            return "OVERSOLD"
        elif self.rsi > 70:
            return "OVERBOUGHT"
        else:
            return "NEUTRAL"

    @property
    def bb_position(self) -> str:
        """Retorna posición en Bollinger Bands: 'UPPER', 'LOWER', 'MIDDLE'."""
        if self.bb_upper == self.bb_lower:
            return "NEUTRAL"
        bb_range = self.bb_upper - self.bb_lower
        if bb_range == 0:
            return "NEUTRAL"
        position = (self.price - self.bb_lower) / bb_range
        if position > 0.75:
            return "UPPER"
        elif position < 0.25:
            return "LOWER"
        else:
            return "MIDDLE"


class StrategyDetector:
    """Detecta automáticamente la estrategia óptima basada en contexto técnico."""

    # Thresholds de detección
    ADX_TREND_THRESHOLD = 25  # ADX >= 25 = tendencia clara
    ADX_WEAK_THRESHOLD = 20  # ADX < 20 = sin tendencia (mean reversion)
    GAP_THRESHOLD = 2.0  # Gap > 2% es significativo
    VOLUME_SPIKE_THRESHOLD = 1.5  # Vol ratio > 1.5 = spike

    @staticmethod
    def detect(
        indicators: TechnicalIndicators,
        price_change_percent: float,
        gap_size: float,
    ) -> str:
        """
        Detecta estrategia óptima basada en condiciones técnicas.

        Args:
            indicators: Indicadores técnicos (ema50, ema200, rsi, adx, etc)
            price_change_percent: (open - prev_close) / prev_close * 100
            gap_size: abs(price_change_percent) — magnitud del gap

        Returns:
            "TREND" | "MEAN_REVERSION" | "GAP"

        Lógica de prioridad:
            1. GAP: gap_size > 2.0% (prioridad alta)
            2. TREND: ADX > 25 (tendencia clara)
            3. MEAN_REVERSION: ADX < 20 (sin tendencia)
            4. Default: TREND (ambiguo)
        """
        # ── PASO 1: Detectar gap (highest priority) ────────────────────────────
        if gap_size > StrategyDetector.GAP_THRESHOLD:
            # Gap significativo: usar estrategia GAP
            return "GAP"

        # ── PASO 2: Detectar trend vs range (ADX) ─────────────────────────────
        # ADX > 25 = tendencia clara → TREND
        if indicators.adx >= StrategyDetector.ADX_TREND_THRESHOLD:
            return "TREND"

        # ADX < 20 = sin tendencia, mercado lateral → MEAN_REVERSION
        if indicators.adx < StrategyDetector.ADX_WEAK_THRESHOLD:
            return "MEAN_REVERSION"

        # ── PASO 3: Zona ambigua (ADX 20-25) → Default TREND (conservador) ───
        # 20 <= ADX < 25 = ambiguo, pero TREND es más conservador
        return "TREND"

    @staticmethod
    def detect_from_dict(
        data: dict,
        symbol: str = "",
    ) -> str:
        """
        Versión alternativa que acepta dict de indicadores (compatible con scoring.py).

        Args:
            data: Dict con keys: ema50, ema200, rsi, adx, price, etc
            symbol: Ticker (info, no usada en detección)

        Returns:
            "TREND" | "MEAN_REVERSION" | "GAP"
        """
        # Extraer y validar indicadores
        ema50 = data.get("ema50", 0.0)
        ema200 = data.get("ema200", 0.0)
        prev_close = data.get("prev_close", 0.0)
        price = data.get("price", 0.0)

        # Calcular gap_size
        if prev_close > 0:
            gap_size = abs((price - prev_close) / prev_close * 100)
        else:
            gap_size = 0.0

        # Construir TechnicalIndicators
        indicators = TechnicalIndicators(
            ema50=ema50 or 0.0,
            ema200=ema200 or 0.0,
            rsi=data.get("rsi", 50.0),
            adx=data.get("adx", 20.0),
            macd_hist=data.get("macd_hist", 0.0),
            bb_upper=data.get("bb_upper", price),
            bb_lower=data.get("bb_lower", price),
            bb_middle=data.get("bb_middle", price),
            vol_ratio=data.get("vol_ratio", 1.0),
            price=price,
            high_20=data.get("high_20", price),
            low_20=data.get("low_20", price),
            prev_close=prev_close,
        )

        # Calcular price_change_percent (info, no usada)
        if prev_close > 0:
            price_change_pct = (price - prev_close) / prev_close * 100
        else:
            price_change_pct = 0.0

        return StrategyDetector.detect(
            indicators=indicators,
            price_change_percent=price_change_pct,
            gap_size=gap_size,
        )


# ── Tests ──────────────────────────────────────────────────────────────────


def test_detect_gap_over_2pct():
    """Test: gap > 2% → GAP strategy."""
    indicators = TechnicalIndicators(
        ema50=100.0,
        ema200=100.0,
        rsi=50.0,
        adx=15.0,  # Bajo
        macd_hist=0.0,
        bb_upper=102.0,
        bb_lower=98.0,
        bb_middle=100.0,
        vol_ratio=2.5,  # Alto
        price=102.5,
        high_20=102.0,
        low_20=98.0,
        prev_close=100.0,
    )

    strategy = StrategyDetector.detect(
        indicators=indicators,
        price_change_percent=2.5,
        gap_size=2.5,  # > 2%
    )

    assert strategy == "GAP", f"Expected GAP, got {strategy}"
    print("✅ test_detect_gap_over_2pct: PASSED")


def test_detect_trend_with_high_adx():
    """Test: ADX > 25 → TREND strategy."""
    indicators = TechnicalIndicators(
        ema50=105.0,  # > ema200 (trend)
        ema200=100.0,
        rsi=55.0,
        adx=30.0,  # > 25 (strong trend)
        macd_hist=0.5,
        bb_upper=102.0,
        bb_lower=98.0,
        bb_middle=100.0,
        vol_ratio=1.5,
        price=103.0,
        high_20=102.0,
        low_20=98.0,
        prev_close=101.0,
    )

    strategy = StrategyDetector.detect(
        indicators=indicators,
        price_change_percent=1.98,
        gap_size=1.98,  # < 2%
    )

    assert strategy == "TREND", f"Expected TREND, got {strategy}"
    print("✅ test_detect_trend_with_high_adx: PASSED")


def test_detect_mean_reversion_with_low_adx():
    """Test: ADX < 20 → MEAN_REVERSION strategy."""
    indicators = TechnicalIndicators(
        ema50=100.0,
        ema200=100.0,  # Cruzando
        rsi=25.0,  # Oversold
        adx=15.0,  # < 20 (no trend)
        macd_hist=-0.2,
        bb_upper=102.0,
        bb_lower=98.0,
        bb_middle=100.0,
        vol_ratio=0.8,  # Bajo
        price=98.5,  # Cerca de BB lower
        high_20=102.0,
        low_20=98.0,
        prev_close=100.0,
    )

    strategy = StrategyDetector.detect(
        indicators=indicators,
        price_change_percent=-1.5,
        gap_size=1.5,  # < 2%
    )

    assert strategy == "MEAN_REVERSION", f"Expected MEAN_REVERSION, got {strategy}"
    print("✅ test_detect_mean_reversion_with_low_adx: PASSED")


def test_default_to_trend_when_ambiguous():
    """Test: ADX 20-25 (ambiguo) → default TREND."""
    indicators = TechnicalIndicators(
        ema50=101.0,
        ema200=100.0,
        rsi=50.0,
        adx=22.0,  # Entre 20-25 (ambiguo)
        macd_hist=0.1,
        bb_upper=102.0,
        bb_lower=98.0,
        bb_middle=100.0,
        vol_ratio=1.2,
        price=101.0,
        high_20=102.0,
        low_20=98.0,
        prev_close=100.0,
    )

    strategy = StrategyDetector.detect(
        indicators=indicators,
        price_change_percent=1.0,
        gap_size=1.0,  # < 2%
    )

    assert strategy == "TREND", f"Expected TREND (default), got {strategy}"
    print("✅ test_default_to_trend_when_ambiguous: PASSED")


def test_detect_from_dict_compatibility():
    """Test: detect_from_dict() funciona como detect()."""
    data = {
        "ema50": 105.0,
        "ema200": 100.0,
        "rsi": 55.0,
        "adx": 30.0,
        "macd_hist": 0.5,
        "bb_upper": 102.0,
        "bb_lower": 98.0,
        "bb_middle": 100.0,
        "vol_ratio": 1.5,
        "price": 103.0,
        "high_20": 102.0,
        "low_20": 98.0,
        "prev_close": 101.0,
    }

    strategy = StrategyDetector.detect_from_dict(data, symbol="AAPL")
    assert strategy == "TREND", f"Expected TREND, got {strategy}"
    print("✅ test_detect_from_dict_compatibility: PASSED")


def test_ema_alignment_property():
    """Test: TechnicalIndicators.ema_alignment property."""
    # ABOVE
    ind = TechnicalIndicators(
        ema50=105.0,
        ema200=100.0,
        rsi=50.0,
        adx=20.0,
        macd_hist=0.0,
        bb_upper=105.0,
        bb_lower=100.0,
        bb_middle=102.5,
        vol_ratio=1.0,
        price=104.0,
        high_20=105.0,
        low_20=100.0,
        prev_close=103.0,
    )
    assert ind.ema_alignment == "ABOVE"

    # BELOW
    ind.ema50 = 95.0
    assert ind.ema_alignment == "BELOW"

    # CROSSING
    ind.ema50 = 100.1
    assert ind.ema_alignment == "CROSSING"

    print("✅ test_ema_alignment_property: PASSED")


def test_rsi_regime_property():
    """Test: TechnicalIndicators.rsi_regime property."""
    ind = TechnicalIndicators(
        ema50=100.0,
        ema200=100.0,
        rsi=25.0,  # Oversold
        adx=20.0,
        macd_hist=0.0,
        bb_upper=105.0,
        bb_lower=95.0,
        bb_middle=100.0,
        vol_ratio=1.0,
        price=100.0,
        high_20=105.0,
        low_20=95.0,
        prev_close=100.0,
    )

    assert ind.rsi_regime == "OVERSOLD"

    ind.rsi = 75.0
    assert ind.rsi_regime == "OVERBOUGHT"

    ind.rsi = 50.0
    assert ind.rsi_regime == "NEUTRAL"

    print("✅ test_rsi_regime_property: PASSED")


def test_bb_position_property():
    """Test: TechnicalIndicators.bb_position property."""
    ind = TechnicalIndicators(
        ema50=100.0,
        ema200=100.0,
        rsi=50.0,
        adx=20.0,
        macd_hist=0.0,
        bb_upper=105.0,
        bb_lower=95.0,
        bb_middle=100.0,
        vol_ratio=1.0,
        price=104.0,  # Cerca de upper (80%)
        high_20=105.0,
        low_20=95.0,
        prev_close=100.0,
    )

    assert ind.bb_position == "UPPER"

    ind.price = 96.0  # Cerca de lower
    assert ind.bb_position == "LOWER"

    ind.price = 100.0  # Medio
    assert ind.bb_position == "MIDDLE"

    print("✅ test_bb_position_property: PASSED")


if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("STRATEGY CONTEXT DETECTION TESTS")
    print("=" * 70 + "\n")

    test_detect_gap_over_2pct()
    test_detect_trend_with_high_adx()
    test_detect_mean_reversion_with_low_adx()
    test_default_to_trend_when_ambiguous()
    test_detect_from_dict_compatibility()
    test_ema_alignment_property()
    test_rsi_regime_property()
    test_bb_position_property()

    print("\n" + "=" * 70)
    print("✅ ALL STRATEGY DETECTION TESTS PASSED")
    print("=" * 70 + "\n")
