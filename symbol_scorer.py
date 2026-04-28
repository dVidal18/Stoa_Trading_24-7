"""
symbol_scorer.py — Score compuesto por símbolo (técnico + fundamental + sentimiento).

Componentes:
  trend_score     : ±20  — alineación de tendencia (EMA50 vs EMA200)
  momentum_score  : ±20  — RSI(14) y aceleración
  sentiment_score : ±15  — polaridad Reddit + volumen de menciones (legacy)
  insider_score   : ±15  — ratio compras/ventas de insiders
  earnings_score  : ±10  — sorpresa de earnings vs consenso

Total: −80 a +80 (clampeado a −100/+100)
"""

try:
    from data_enrichment import get_aggregated_sentiment
    _aggregated_sentiment_available = True
except (ImportError, ModuleNotFoundError):
    _aggregated_sentiment_available = False


class SymbolScorer:

    # ── Sentiment ──────────────────────────────────────────────────────────────

    def sentiment_score(self, polarity: float, mention_volume_factor: float) -> int:
        """
        polarity: −1 a +1 (derivado de keywords en títulos Reddit)
        mention_volume_factor: 0 a 5 (upvotes normalizados)
        Rango: ±15
        """
        score = polarity * 10 + mention_volume_factor * 5
        return int(max(-15, min(15, score)))

    def aggregated_sentiment_score(self, symbol: str) -> int:
        """
        Multi-source sentiment aggregation (News + Options + Reddit + Analyst).

        Usa get_aggregated_sentiment() para combinar:
        - Reddit sentiment (polarity + mention volume)
        - Financial news sentiment (Finnhub)
        - Options market sentiment (put/call ratio)
        - Analyst rating changes (future)

        Rango: ±15 (mismo que sentiment_score para compatibilidad)
        """
        if not _aggregated_sentiment_available:
            # Fallback: return 0 if aggregation not available
            return 0

        try:
            score = get_aggregated_sentiment(symbol)
            return int(max(-15, min(15, score)))
        except Exception:
            return 0  # Fallback neutral if aggregation fails

    # ── Insider ────────────────────────────────────────────────────────────────

    def insider_score(self, buys: int, sells: int) -> int:
        """
        buys/sells: conteo de transacciones de insiders en los últimos 30 días.
        Rango: ±15
        """
        total = buys + sells
        if total == 0:
            return 0

        ratio = buys / total

        if ratio > 0.8:
            return 15
        elif ratio > 0.6:
            return 10
        elif ratio > 0.4:
            return 0
        elif ratio > 0.2:
            return -10
        else:
            return -15

    # ── Earnings Surprise ──────────────────────────────────────────────────────

    def earnings_score(self, actual_eps: float, expected_eps: float) -> int:
        """
        actual_eps / expected_eps: EPS reportado vs consenso.
        Para usar con beat_pct: actual_eps=1+beat_pct/100, expected_eps=1.0
        Rango: ±10
        """
        if expected_eps == 0:
            return 0

        surprise = (actual_eps - expected_eps) / abs(expected_eps)

        if surprise > 0.10:
            return 10
        elif surprise > 0.05:
            return 7
        elif surprise > 0:
            return 3
        elif surprise > -0.05:
            return -3
        elif surprise > -0.10:
            return -7
        else:
            return -10

    # ── Score compuesto ────────────────────────────────────────────────────────

    def total_score(
        self,
        trend_score:      int = 0,   # ±20 — EMA50 vs EMA200
        momentum_score:   int = 0,   # ±20 — RSI(14)
        sentiment_score:  int = 0,   # ±15 — Reddit polarity + menciones
        insider_score:    int = 0,   # ±15 — ratio compras/ventas insiders
        earnings_score:   int = 0,   # ±10 — EPS beat vs consenso
        volatility_score: int = 0,   # ±15 — vol_ratio (condición de volatilidad)
        breakout_score:   int = 0,   # ±25 — precio vs rango de 20 períodos
        volume_score:     int = 0,   # ±10 — confirmación de volumen direccional
        clarity_score:    int = 0,   # ±10 — dirección MACD histograma
        adx_score:        int = 0,   # +10/0/-20 — fuerza de tendencia ADX(14)
    ) -> int:
        """
        Combina los 10 componentes y clampea a ±150.

        Máximo teórico: ±150 (todos los componentes en el mismo extremo).
        Máximo alcanzable en práctica: ~±120 (señales perfectamente alineadas).
        """
        score = (
            trend_score
            + momentum_score
            + sentiment_score
            + insider_score
            + earnings_score
            + volatility_score
            + breakout_score
            + volume_score
            + clarity_score
            + adx_score
        )
        return int(max(-150, min(150, score)))
