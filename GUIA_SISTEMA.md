# 📘 GUÍA COMPLETA — Sistema Stoa_trading_24

## 🎯 Qué ES el Sistema

**Stoa_trading_24** es un **agente de trading autónomo** que:
- ✅ Opera en **4 mercados**: USA, Asia, Europa, Crypto (24/5)
- ✅ Ejecuta órdenes de **compra/venta automáticas** basadas en análisis de IA
- ✅ Gestiona riesgo con **5 capas de circuit breakers**
- ✅ Mantiene un **registro de auditoría completo** en JSON
- ✅ Responde a comandos en **Telegram**
- ✅ Genera **reportes en PDF** con estadísticas

---

## 🚀 Flujo de Operación

### Cada 15 minutos:

```
1. SINCRONIZACIÓN (main_cycle)
   └─ Actualiza valores reales desde Alpaca/IBKR
   └─ Carga precios actuales de Yahoo Finance
   
2. ANÁLISIS POR MERCADO (cycle_usa, cycle_asia, cycle_crypto, etc.)
   ├─ Descarga datos OHLCV (últimos 200 días)
   ├─ Calcula indicadores técnicos:
   │  ├─ EMA: 20, 50, 200 (tendencia)
   │  ├─ RSI: momentum
   │  ├─ MACD: confirma reversiones
   │  ├─ ATR: volatilidad (para SL/TP dinámico)
   │  ├─ Bollinger Bands: extremos
   │  └─ Volume Trend: fuerza del movimiento
   │
   ├─ Genera SIGNAL SCORE (-150 a +150)
   │  ├─ +80 a +150: BUY (compra)
   │  ├─ -80 a -150: SHORT signal (venta, si hay posición)
   │  └─ -79 a +79: HOLD (no hace nada)
   │
   └─ EJECUTA DECISIÓN
      ├─ Si score > threshold: COMPRA
      ├─ Si score < -threshold + hay posición: VENDE (parcial)
      ├─ Si TP/SL alcanzado: EXIT automático
      └─ Si scale-out nivel: VENDE parcial

3. LOGGING
   └─ Registra cada decisión en trading_audit.jsonl
```

---

## 💰 CAPITAL Y PORTAFOLIO

```
USA:     $176,225 (Alpaca Paper Trading)
  ├─ Cash: $176,225
  ├─ Posiciones: 2 (AMD 45 shares, INTC 221 shares)
  └─ Valor: $22,500

ASIA:    $500,000 (IBKR Paper)
  ├─ Cash: $500,000
  └─ Posiciones: 0

EUROPA:  $500,000 (IBKR Paper)
  ├─ Cash: $500,000
  └─ Posiciones: 0

CRYPTO:  $58,000 (Alpaca Paper)
  ├─ Cash: $58,000
  └─ Posiciones: 0

FOREX:   $50,000 (Simulado)
  ├─ Cash: $50,000
  └─ Posiciones: 0

TOTAL:   $1,284,225
```

---

## 🎮 MODELOS DE IA

| Mercado | Modelo | Razón |
|---------|--------|-------|
| **USA/Equity** | Haiku 4.5 | Rápido, barato (~$0.001/llamada) |
| **Crypto** | Haiku 4.5 | Mismo (alta volatilidad, frecuentes análisis) |
| **Asia/Europa** | Haiku 4.5 | Mismo |
| **Premium** | Sonnet 4.6 | Reservado para análisis especiales |

**Tokens por análisis:** 300 máximo (muy compacto)

---

## 🛡️ SISTEMA DE RIESGO (5 CAPAS)

### Capa 1: Position Size Limit
```
Máximo por posición: 20% del capital del mercado
Máximo cash por orden: $20,000
Ejemplo: USA tiene $176k → máx $35,200 por posición
```

### Capa 2: Open Positions Limit
```
Máximo posiciones abiertas: 3 por mercado
Ejemplo: Si hay 3 BUY, sistema rechaza nuevas compras
```

### Capa 3: Confianza Mínima
```
Score mínimo para ejecutar: 65 (0-150 escala)
Si score es 64: RECHAZA orden aunque sea positivo
```

### Capa 4: Daily Drawdown Circuit Breaker
```
Si portfolio cae > 10% en un día: HALTS ALL TRADING
Resetea automáticamente a UTC medianoche (00:00 UTC)
Ejemplo: Si USA tenía $176k y cae a $158k (-10%) → LOCKED
```

### Capa 5: Audit Trail
```
Cada decisión se registra en trading_audit.jsonl:
- Timestamp exacto
- Símbolo y mercado
- Acción (BUY/SELL/HOLD)
- Reason (por qué decidió)
- Score y confianza
```

---

## 📊 ESTRATEGIA DE ENTRY (Cuándo COMPRA)

### Requisitos para BUY:

```
1. SIGNAL SCORE > THRESHOLD
   └─ Threshold adaptativo basado en:
      ├─ Win rate reciente (últimas 10 operaciones)
      ├─ P&L reciente
      └─ Suben threshold si estrategia underperforms

2. TENDENCIA CONFIRMADA (EMA)
   ├─ EMA20 > EMA50 > EMA200: Tendencia ALCISTA
   ├─ EMA50 > EMA200: Tendencia moderada
   └─ Si emas invertidas: Rechaza BUY

3. MOMENTUM POSITIVO (RSI + MACD)
   ├─ RSI no debe estar en oversold extremo (<20)
   ├─ MACD positivo confirma tendencia
   └─ MACD histogram creciente = fuerza

4. VOLUME CHECK
   ├─ Volumen hoy > volumen promedio
   └─ Confirma que hay interés en el movimiento

5. POSICIÓN NO ABIERTA
   └─ No compra el mismo símbolo 2 veces
```

**Ejemplo: AMD fue BUY porque:**
- Score +87 > threshold (Tier B)
- EMA50 > EMA200 (alcista)
- RSI 70+ (momentum)
- Volumen alto
- No había posición anterior

---

## 📉 ESTRATEGIA DE EXIT

### Tipos de EXIT:

#### 1. **Take Profit (TP) Automático**
```
SWING Mode (conservador):
  TP: +10% (o ATR × 3 si volatilidad alta)
  
QUICK Mode (agresivo):
  TP: +4% (o ATR × 2)

Ejemplo: Si compró AMD @ $220.64
  SWING TP = $220.64 × 1.10 = $242.70
  Si alcanza ese precio → AUTO VENDE
```

#### 2. **Stop Loss (SL) Automático**
```
SWING Mode:
  SL: -5% (o ATR × 1.5 si volatilidad alta)
  
QUICK Mode:
  SL: -2% (o ATR × 1.5)

Ejemplo: AMD entrada @ $220.64
  SWING SL = $220.64 × 0.95 = $209.61
  Si cae a ese precio → AUTO VENDE (limita pérdida)
```

#### 3. **Trailing Stop (Sigue ganancia)**
```
Se activa cuando posición está en profit

SWING Mode:
  Activa @ +5% de ganancia
  Distancia: -3% desde máximo
  
Ejemplo: 
  - Compró @ $220.64
  - Sube a $231.67 (+5%)
  - Trailing activa, sigue el movimiento
  - Si cae 3% desde máximo → VENDE
```

#### 4. **Scale-Out (Venta Escalonada)**
```
En lugar de vender TODO de una vez,
vende PARCIALMENTE en niveles de profit:

SWING Mode:
  @+3%: Vende 25% de posición
  @+5%: Vende 25% más
  @+8%: Vende 25% más
  Queda 25% para trailing

Ejemplo INTC (221 shares):
  - Nivel +3%: Vende 55 shares
  - Nivel +5%: Vende 55 shares
  - Nivel +8%: Vende 55 shares
  - Quedan: 56 shares esperando más

QUICK Mode:
  @+2%: Vende 50%
  Queda 50% para trailing
```

#### 5. **Time Stop (Timeout por tipo)**
```
SWING Mode: Máx 48 horas sin resolver
QUICK Mode: Máx 12 horas sin resolver
Crypto SWING: Máx 96 horas (más volatilidad)

Si se excede: AUTO VENDE a precio mercado
(Evita posiciones "dormidas")
```

#### 6. **SHORT Signal SELL**
```
Si el IA genera score < -80 Y hay posición:
  → Vende la posición existente
  → Registra como SHORT signal (sin abrir short real)
  
Nota: Sistema es LONG-ONLY
      No abre posiciones cortas reales
```

---

## 🔄 ESCENARIO REAL: AMD

```
2026-04-06 14:08:45 UTC
├─ DECISION: BUY 45 shares @ $220.64
│  └─ Reason: Score +87, EMA50>EMA200, RSI bullish
│
├─ ENTRY SETUP:
│  ├─ Mode: SWING
│  ├─ TP: $242.70 (+10%)
│  ├─ SL: $209.61 (-5%)
│  ├─ ATR: Usado para ajuste dinámico
│  └─ Trailing: Activa @ +5%
│
2026-04-07 (HOY)
├─ SUBE a $229.06 (+3.8%)
├─ NO alcanza ningún nivel scale-out (+3% = $227.26)
│  └─ Casi, pero no es exacto
├─ Trailing stop NO activado aún (+5% = $231.67)
└─ RESULTADO: Posición ABIERTA esperando más movimiento

PRÓXIMAS SALIDAS POSIBLES:
├─ Si sube a $231.67 (+5%): Trailing activa
├─ Si sube a $235.87 (+7%): Posible scale-out si existe nivel
├─ Si cae a $209.61 (-5%): Stop Loss automático
└─ En 48h si no se resuelve: Time Stop (exit forzado)
```

---

## 🔔 SEÑALES DE IA (Signal Score)

### Cálculo de Score (escala -150 a +150):

```
Base Score = 100 × (Rentabilidad técnica esperada)

Modificadores:
├─ RSI momentum: ±30 puntos
├─ MACD confirmación: ±20 puntos
├─ ATR volatilidad: ±15 puntos
├─ Volume trend: ±10 puntos
├─ EMA trend: ±15 puntos
└─ Circunstancias macro: ±20 puntos

Ejemplo AMD:
├─ Base: +65
├─ RSI (bullish): +20
├─ MACD (positive): +10
├─ Volume (strong): +5
├─ EMA (alcista): +8
└─ Total: +87 ✅ BUY (> threshold 60)
```

### Niveles de Confianza:

```
TIER A (80-150): Muy alta confianza
  └─ Posición de tamaño 1.0x
  └─ Ejemplo: AMD @ +87

TIER B (60-79): Alta confianza
  └─ Posición de tamaño 0.5x
  
TIER C (45-59): Mediana confianza
  └─ Posición de tamaño 0.25x

RECHAZA < 45: Confianza insuficiente
```

---

## 📅 HORARIOS DE OPERACIÓN

```
USA:     09:30 - 16:00 EST
         (Mercado abierto lunes-viernes)
         
ASIA:    18:00 - 04:00 EST (siguiente día)
         (Japón, Hong Kong, Shanghai)
         
EUROPA:  08:00 - 16:30 EST
         (Londres, Frankfurt)
         
CRYPTO:  24/7 (siempre abierto)

FOREX:   01:00 - 17:00 EST
         (Solapamiento Londres + NYC)
```

Cada 15 minutos se ejecuta un ciclo si el mercado está abierto.

---

## ❌ QUÉ NO HACE EL SISTEMA

```
❌ NO abre posiciones SHORT (solo long-only)
❌ NO usa apalancamiento (solo capital disponible)
❌ NO opera en fin de semana
❌ NO ignora stop losses
❌ NO cancela circuit breakers automáticamente
❌ NO modifica thresholds en tiempo real sin recalcular
❌ NO usa AI para predicción de precio (solo análisis técnico)
❌ NO hace backtesting en vivo
❌ NO comunica con otros sistemas/brokers
❌ NO ejecuta órdenes si mercado está cerrado
```

---

## 📡 COMANDOS TELEGRAM

```
/estado          → Muestra portfolio (consulta Alpaca en tiempo real)
/posiciones      → Lista símbolos abiertos
/mercados        → Muestra qué mercados están activos
/ayuda           → Lista de comandos
/stop [mkt]      → Kill switch para un mercado (o todos)
```

---

## 📊 ARCHIVOS DE ESTADO

```
logs/portfolio_state.json
├─ Cash por mercado
├─ Posiciones abiertas
├─ Valor de posiciones
└─ Metadata (entrada, setup_type)
└─ Se actualiza: EN CADA ORDEN + ciclo main_cycle

logs/trading_audit.jsonl
├─ Línea por decisión (JSON)
├─ Timestamp, símbolo, acción, reason, score
├─ Se usa para: reportes PDF, auditoría, feedback ML
└─ Se actualiza: EN CADA EVENTO

logs/performance_history.json
├─ Histórico de trades cerrados
├─ P&L %, fechas entry/exit
├─ Win rate calculado aquí
└─ Se actualiza: AL CERRAR POSICIÓN
```

---

## 🔧 CONFIGURACIÓN CRÍTICA (config.py)

```python
# Modelos
AI_MODEL = "claude-haiku-4-5-20251001"
AI_MAX_TOKENS = 300
AI_MIN_CONFIDENCE = 0.60  # 60% mínimo para ejecutar

# Tresholds
SIGNAL_SCORE_LONG_THRESHOLD = 80
SIGNAL_SCORE_SHORT_THRESHOLD = -80

# Capital
INITIAL_CAPITAL = {
    "usa": 176_225,
    "asia": 500_000,
    "europe": 500_000,
    "crypto": 58_000,
    "forex": 50_000,
}

# Riesgo
RISK_RULES = {
    "max_position_pct": 0.20,          # 20% del capital
    "max_open_positions": 3,            # 3 máximo
    "max_order_usd": 20_000,            # $20k máximo
    "risk_per_trade_pct": 0.01,         # 1% riesgo
}

# Scale-out
SCALE_OUT_LEVELS = {
    "SWING": [
        {"pnl_pct": 0.03, "close_pct": 0.25},  # +3% vende 25%
        {"pnl_pct": 0.05, "close_pct": 0.25},  # +5% vende 25%
        {"pnl_pct": 0.08, "close_pct": 0.25},  # +8% vende 25%
    ],
}
```

---

## 🚀 CÓMO INICIAR

```bash
# Loop infinito (cada 15 minutos)
python3 main_scheduler.py

# Una sola vez (debug/test)
python3 main_scheduler.py --once

# Monitorear logs en tiempo real
tail -f logs/trading_audit.jsonl | jq .
```

---

## 📈 PRÓXIMAS MEJORAS (no implementadas)

- [ ] Correlación multi-mercado
- [ ] ML sentiment classifier para Reddit/GitHub
- [ ] Integración de datos fundamentales (earnings, dividends)
- [ ] Backtesting module
- [ ] Email delivery de reportes
- [ ] Real money broker (con límites de seguridad)

---

## 🎓 RESUMEN EJECUTIVO

| Aspecto | Configuración |
|--------|-----------------|
| **Modelo IA** | Haiku 4.5 (rápido, barato) |
| **Mercados** | 4 (USA, Asia, Europa, Crypto) |
| **Capital** | $1.28M paper trading |
| **Riesgo Max** | 20% por posición, 3 posiciones max |
| **Entry** | Score > 80, tendencia confirmada |
| **Exit** | TP +10%, SL -5%, Scale-out @+3%/+5%/+8%, Trailing, Time stop |
| **Frecuencia** | Cada 15 minutos |
| **Horario** | 24/5 (USA 09:30-16:00, Crypto 24/7, etc.) |
| **Auditoría** | JSON Lines (trading_audit.jsonl) |
| **Reportes** | PDF diarios desde logs |

**Conclusión:** Sistema de trading CONSERVADOR, long-only, con múltiples capas de protección, operando en paper trading con propósito educativo/experimental.
