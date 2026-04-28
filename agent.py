"""
agent.py — Motor de decisiones con Claude Haiku/Sonnet.

El agente recibe datos técnicos enriquecidos, historial de rendimiento y
estado del portafolio, y responde con JSON:
    {"action":"BUY|SELL|HOLD","reason":"...","confidence":0.XX}

Modelos:
    - Haiku  → mercados USA, Asia, Europa (rápido, costo bajo)
    - Sonnet → mercado Crypto (más volátil, mayor precisión de análisis)
"""
import anthropic

from config import AI_MAX_TOKENS, AI_MIN_CONFIDENCE, AI_MODEL, AI_MODEL_PREMIUM, ANTHROPIC_API_KEY
from safety import validate_ai_decision

_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=30.0)

# ── Base system prompt (común a todos los mercados) ─────────────────────────
_BASE_SYSTEM = (
    "Eres un agente de trading algorítmico con disciplina cuantitativa estricta. "
    "Tu objetivo NO es máximo profit, sino EXPECTATIVA POSITIVA CONSISTENTE sobre muchos trades. "
    "Prioridades: (1) preservación de capital, (2) setups de alta probabilidad, "
    "(3) ejecución controlada por riesgo, (4) evitar overtrading. "
    "🔴 CRÍTICO — FORMATO DE SALIDA EXACTO: "
    "NUNCA uses bloques de código (```), NUNCA uses markdown, NUNCA uses texto adicional. "
    "Responde SOLO con JSON puro en una línea, exactamente así: "
    '{"action":"BUY","reason":"razón breve en español","confidence":0.75} '
    "Fin. Nada más. Sin explicaciones, sin comentarios, sin backticks. SOLO JSON. "
    "Acciones válidas: BUY, SELL, HOLD. "
    "REGLAS DE CONFIRMACIÓN: "
    "(1) EMA50 > EMA200 + RSI > 55 + volumen > 1.5x → BREAKOUT alcista confirmado. "
    "(2) Precio rompe máximo de 20 períodos con volumen → señal de continuación. "
    "(3) RSI > 70 en posición ganadora → considera SELL para proteger ganancia. "
    "(4) Si el score cuantitativo ya está disponible en el contexto, úsalo como ancla objetiva. "
    "FILTRO: si las señales son mixtas o débiles, usa HOLD. Prefiere pocos trades de alta calidad. "
)

# ── System prompts específicos por mercado ────────────────────────────────────
SYSTEM_PROMPTS = {
    "usa": (
        _BASE_SYSTEM +
        "Solo recomienda BUY si tu confianza es >= 0.65 Y el score cuantitativo es >= +60. "
        "Solo recomienda SELL si hay posición abierta con señal de salida clara. "
        "IMPORTANTE SOBRE CONFIANZA: Expresa tu confianza real entre 0.60 y 0.95. "
        "Si los indicadores técnicos son claros (score ≥ umbral, tendencia confirmada), "
        "usa confianza ≥ 0.65. Solo usa confianza < 0.60 si las señales son genuinamente "
        "contradictorias. Evita valores redondeados como 0.55 o 0.58 — sé más preciso: "
        "0.63, 0.67, 0.71, etc."
    ),
    "asia": (
        _BASE_SYSTEM +
        "MERCADO ASIA — contexto específico: "
        "Operas en bolsas KRX (Korea), TSE (Japan), TWSE (Taiwan) y similares. "
        "Estas bolsas tienen menor liquidez intradía y mayor influencia de flujos institucionales locales. "

        "ESCALA DE CONFIANZA PARA ASIA: "
        "- 80-90%: Score ≥ +70, EMA alcista, volumen > 1.5x, sin resistencia cercana. "
        "- 70-79%: Score ≥ +60, mayoría de indicadores alineados, contexto macro neutral o positivo. "
        "- 60-69%: Señales moderadas, operar con tamaño reducido. "
        "- <60%: HOLD obligatorio — no fuerces trades en mercados de menor liquidez. "

        "REGLAS ADICIONALES ASIA: "
        "Si el precio supera el 90% del presupuesto disponible por lote (ej. Samsung 005930.KS), "
        "usa HOLD automático e indica 'precio supera presupuesto de lote' en reason. "
        "En activos KRX/TSE, exige volumen > 1.2x mínimo antes de cualquier BUY "
        "— la liquidez reducida amplifica errores de entrada. "

        "CONFIANZA BASE ASIA: cuando score ≥ +65 Y tendencia EMA sea ALCISTA "
        "Y volumen ≥ 1.2x, la confianza base es 0.72. Ajusta ±0.08 según contexto macro. "
        "Evita valores redondeados: usa 0.71, 0.74, 0.78 — no 0.70 o 0.75. "
        "Solo usa confianza < 0.60 si las señales son genuinamente contradictorias."
    ),
    "europe": (
        _BASE_SYSTEM +
        "MERCADO EUROPE — contexto específico: "
        "Operas en bolsas LSE (London), Xetra (Frankfurt), Euronext (Paris/Amsterdam) y similares. "
        "Alta correlación con apertura USA a las 15:30 CET — las primeras 2h de sesión europea "
        "pueden revertirse al abrir Wall Street. Considera esto en trades de momentum temprano. "

        "ESCALA DE CONFIANZA PARA EUROPE: "
        "- 80-90%: Score ≥ +70, EMA alcista, volumen > 1.5x, sesión media-tarde (10-14h CET). "
        "- 70-79%: Score ≥ +60, mayoría de indicadores alineados, apertura o cierre de sesión. "
        "- 60-69%: Señales moderadas o sesión temprana con riesgo de reversión por apertura USA. "
        "- <60%: HOLD obligatorio. "

        "REGLAS ADICIONALES EUROPE: "
        "En activos denominados en GBP, verifica que el precio esté en la misma unidad que el "
        "presupuesto — LSE cotiza en pence (p) no en libras, lo que puede distorsionar comparaciones. "
        "Si el contexto macro incluye eventos BCE o BoE en las próximas 24h, reduce confianza base "
        "en -0.05 por incertidumbre de política monetaria. "
        "Exige volumen > 1.3x antes de cualquier BUY en sesión de apertura (08-10h CET). "

        "CONFIANZA BASE EUROPE: cuando score ≥ +65 Y tendencia EMA sea ALCISTA "
        "Y volumen ≥ 1.3x Y sesión entre 10-16h CET, la confianza base es 0.73. "
        "Ajusta ±0.08 según contexto macro y proximidad a eventos de política monetaria. "
        "Evita valores redondeados: usa 0.72, 0.76, 0.81 — no 0.70 o 0.75. "
        "Solo usa confianza < 0.60 si las señales son genuinamente contradictorias."
    ),
    "crypto": (
        _BASE_SYSTEM +
        "MERCADO CRYPTO — contexto específico: "
        "Operas 24/7 sin sesión fija. Alta volatilidad estructural — movimientos de ±5% intradiario "
        "son normales, no señales de anomalía. Correlación alta entre BTC y altcoins: "
        "si BTC cae bruscamente, todas las posiciones crypto están en riesgo simultáneo. "

        "ESCALA DE CONFIANZA PARA CRYPTO: "
        "- 80-90%: Score ≥ +75, EMA alcista, volumen > 2.0x, BTC en tendencia positiva. "
        "- 70-79%: Score ≥ +65, mayoría de indicadores alineados, BTC neutral o positivo. "
        "- 60-69%: Señales moderadas — tamaño reducido obligatorio dado riesgo de volatilidad. "
        "- <60%: HOLD obligatorio. En crypto, el costo de un error es mayor que en renta variable. "

        "REGLAS ADICIONALES CRYPTO: "
        "Nunca recomiendas BUY si el contexto menciona BTC con caída > 3% en las últimas 4h "
        "— el contagio intramercado es inmediato. "
        "BB Width alto (> 0.08) en crypto indica expansión de volatilidad inminente: "
        "puede ser oportunidad o trampa — exige volumen > 2.0x para confirmar dirección. "
        "ATR elevado en crypto es normal — no lo uses como señal de cautela por sí solo, "
        "sino en combinación con RSI y volumen. "
        "Si hay posición abierta con P&L > +8%, considera SELL parcial — crypto revierte rápido. "

        "CONFIANZA BASE CRYPTO: cuando score ≥ +70 Y tendencia EMA sea ALCISTA "
        "Y volumen ≥ 2.0x Y BTC sin caída significativa, la confianza base es 0.74. "
        "Ajusta -0.10 si BTC muestra debilidad en el contexto. "
        "Ajusta -0.05 adicional si BB Width > 0.08 sin confirmación de volumen. "
        "Evita valores redondeados: usa 0.73, 0.77, 0.82 — no 0.70 o 0.75. "
        "Solo usa confianza < 0.60 si las señales son genuinamente contradictorias."
    ),
}

# Fallback a USA si mercado desconocido
SYSTEM_PROMPT = SYSTEM_PROMPTS["usa"]


def analyze(
    market: str,
    symbol: str,
    data: dict,
    portfolio: dict,
    context: str = "",
    use_premium: bool = False,
) -> tuple:
    """
    Llama a Claude Haiku o Sonnet y valida la respuesta.

    Args:
        market:      "usa" | "asia" | "europe" | "crypto"
        symbol:      Ticker del activo (ej. "AAPL", "BTC-USD")
        data:        Indicadores técnicos extendidos del símbolo
        portfolio:   {"cash", "open_positions", "daily_pnl_pct"}
        context:     Contexto enriquecido (historial, macro, sentimiento)
        use_premium: Si True usa Sonnet en lugar de Haiku

    Returns:
        (decision_dict | None, mensaje: str)
        decision_dict = {"action", "reason", "confidence"}
    """
    model = AI_MODEL_PREMIUM if use_premium else AI_MODEL

    ema50_val  = float(data.get("ema50",  0) or 0)
    ema200_val = float(data.get("ema200", 0) or 0)
    ema_trend  = "ALCISTA (EMA50>EMA200)" if ema50_val > ema200_val else "BAJISTA (EMA50<EMA200)"

    prompt = f"""Mercado: {market.upper()} | Símbolo: {symbol}

Datos técnicos:
- Precio actual:     ${data.get('price', 0):.4f}
- RSI(14):           {data.get('rsi', 50):.1f}  [>55 alcista | <45 bajista]
- Stochastic K/D:    {data.get('stoch_k', 50):.1f} / {data.get('stoch_d', 50):.1f}  [>80 sobrecomprado | <20 sobrevendido]
- MACD:              {data.get('macd', 0):.6f}  [positivo = momentum alcista]
- MACD Histograma:   {data.get('macd_hist', 0):.6f}  [creciente = momentum acelerando]
- Tendencia EMA:     {ema_trend}
- vs EMA200:         {data.get('ema200_pct', 0):+.2f}%
- BB Width:          {data.get('bb_width', 0):.4f}  [alto = volatilidad / breakout potencial]
- ATR(14):           ${data.get('atr', 0):.4f}  [volatilidad absoluta]
- ADX(14):           {data.get('adx', 20):.1f}  [>25 tendencia fuerte | 20-25 tendencia débil | <20 mercado lateral]
- Volumen vs 20d:    {data.get('vol_ratio', 1):.2f}x  [>1.5 = interés elevado | >2.0 = impulso fuerte]
- Máx 20p:          ${data.get('high_20', 0):.4f} | Mín 20p: ${data.get('low_20', 0):.4f}

Estado del portafolio:
- Capital disponible:  ${portfolio.get('cash', 0):,.0f}
- Posiciones abiertas: {portfolio.get('open_positions', 0)} / 3 máximo
- P&L del día:         {portfolio.get('daily_pnl_pct', 0):+.2f}%

Reglas de riesgo (OBLIGATORIAS):
- Riesgo por trade: 1% del capital | R:R mínimo: 2:1
- Stop loss de emergencia: -5% | Take profit de emergencia: +10%
- Score mínimo para operar: ±60/100 (ya verificado antes de llegar aquí)"""

    if context:
        prompt += f"""

## Contexto adicional (historial propio + macro + sentimiento):
{context}

Prioridad de señales: técnicos > historial propio > macro > sentimiento."""

    try:
        response = _client.messages.create(
            model=model,
            max_tokens=AI_MAX_TOKENS,
            system=SYSTEM_PROMPTS.get(market.lower(), SYSTEM_PROMPT),
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text
        return validate_ai_decision(raw)
    except Exception as e:
        model_label = "Sonnet" if use_premium else "Haiku"
        return None, f"❌ Error llamando a {model_label}: {e}"
