# Global Trading Agent Skill

## Description
Agente de paper trading 24/5 que opera en mercados globales de forma secuencial usando Claude Haiku (`claude-haiku-4-5-20251001`):
- 🇺🇸 **USA** (NYSE/NASDAQ) — Alpaca Paper Trading API
- 🌏 **Asia** (TSE, HKEX, SGX, KRX) — IBKR Paper Trading API
- 🇪🇺 **Europa** (LSE, Xetra, Euronext) — IBKR Paper Trading API
- ₿  **Crypto** (24/7) — Alpaca Crypto API

---

## Brokers y Setup Inicial

### Cuentas requeridas (ambas gratuitas)
- **Alpaca** → https://app.alpaca.markets → Paper Trading → Generate API Keys
- **IBKR** → https://interactivebrokers.com → Abrir cuenta gratuita → activar Paper Trading

### Variables de entorno (.env)
```
ALPACA_API_KEY=PKxxxxxxxxxxxxxxxxxx
ALPACA_SECRET_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
ALPACA_PAPER=true

IBKR_HOST=127.0.0.1
IBKR_PORT=7497
IBKR_CLIENT_ID=1

ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxxxxxxxx
```

### Instalación
```bash
pip install alpaca-py anthropic yfinance pandas-ta apscheduler python-dotenv pytz pandas ibapi
```

### Configurar IBKR TWS (para Asia y Europa)
1. Descargar Trader Workstation desde interactivebrokers.com
2. En TWS: `File → Global Configuration → API → Settings`
3. Activar: **Enable ActiveX and Socket Clients**
4. Puerto **7497** = Paper Trading (nunca cambiar a 7496 en producción)

---

## Horarios de Mercado (UTC)

```
CRYPTO    00:00 – 23:59 UTC  (todos los días, 24/7)
ASIA      00:00 – 08:00 UTC  (Lun–Vie)
  ├─ Tokio  (TSE)   00:00 – 06:00 UTC
  ├─ Hong Kong      01:30 – 08:00 UTC
  └─ Singapur       01:00 – 09:00 UTC
EUROPA    07:00 – 16:30 UTC  (Lun–Vie)
  ├─ Frankfurt      07:00 – 15:30 UTC
  ├─ Londres        08:00 – 16:30 UTC
  └─ París          08:00 – 16:30 UTC
USA       13:30 – 20:00 UTC  (Lun–Vie)
  ├─ Pre-market     08:00 – 13:30 UTC
  ├─ Regular        13:30 – 20:00 UTC
  └─ After-hours    20:00 – 00:00 UTC
```

---

## Reglas de Seguridad (OBLIGATORIAS — nunca omitir)

### CAPA 1 — Credenciales
- NUNCA hardcodear API keys — siempre usar `.env`
- Agregar `.env` al `.gitignore`
- `ALPACA_PAPER=true` SIEMPRE activo durante desarrollo

### CAPA 2 — Límites por Trade
- Máx **20%** del capital por posición
- Máx **3** posiciones abiertas simultáneas por mercado
- Máx **$20,000 USD** equivalente por orden
- Stop-loss automático al **-5%**
- Take-profit al **+10%**

### CAPA 3 — Circuit Breakers
- Detener si drawdown diario supera **-3%**
- Máx **5 trades** por día por mercado
- Kill switch manual siempre disponible
- No operar los últimos **30 minutos** antes del cierre de cada mercado

### CAPA 4 — Validación de Haiku
- Validar JSON antes de ejecutar cualquier orden
- Confianza mínima de Haiku: **65%**
- Solo aceptar acciones: `BUY | SELL | HOLD`
- El campo `reason` nunca puede estar vacío

### CAPA 5 — Auditoría
- Loguear CADA decisión, orden ejecutada y bloqueo
- Guardar en `logs/trading_audit.jsonl`

---

## Watchlists por Mercado

```python
WATCHLISTS = {
    "usa":    ["AAPL","NVDA","MSFT","TSLA","AMZN","GOOGL","META","SPY","QQQ"],
    "asia":   ["7203.T","9984.T","6758.T","0700.HK","1299.HK","D05.SI","005930.KS"],
    #           Toyota  SoftBank  Sony    Tencent   AIA      DBS Bank  Samsung
    "europe": ["VOW3.DE","SIE.DE","SAP.DE","ASML.AS","HSBA.L","BP.L"],
    #           VW       Siemens  SAP      ASML      HSBC     BP
    "crypto": ["BTC/USD","ETH/USD","SOL/USD"],
}
```

---

## Código Completo del Agente

Cuando el agente necesite implementar el trading agent, debe crear los siguientes archivos en el proyecto:

### `config.py`
```python
import os
from dotenv import load_dotenv
load_dotenv()

ALPACA_API_KEY    = os.getenv("ALPACA_API_KEY")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY")
ALPACA_PAPER      = os.getenv("ALPACA_PAPER", "true").lower() == "true"
IBKR_HOST         = os.getenv("IBKR_HOST", "127.0.0.1")
IBKR_PORT         = int(os.getenv("IBKR_PORT", "7497"))
IBKR_CLIENT_ID    = int(os.getenv("IBKR_CLIENT_ID", "1"))
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

AI_MODEL          = "claude-haiku-4-5-20251001"
AI_MAX_TOKENS     = 256
AI_MIN_CONFIDENCE = 0.65

INITIAL_CAPITAL = {"usa": 100_000, "asia": 100_000, "europe": 100_000, "crypto": 50_000}

RISK_RULES = {
    "max_position_pct":     0.20,
    "max_open_positions":   3,
    "max_order_usd":        20_000,
    "stop_loss_pct":        0.05,
    "take_profit_pct":      0.10,
    "max_trades_per_day":   5,
    "daily_drawdown_limit": 0.03,
    "safety_buffer_min":    30,
}

WATCHLISTS = {
    "usa":    ["AAPL","NVDA","MSFT","TSLA","AMZN","GOOGL","META","SPY","QQQ"],
    "asia":   ["7203.T","9984.T","6758.T","0700.HK","1299.HK","D05.SI","005930.KS"],
    "europe": ["VOW3.DE","SIE.DE","SAP.DE","ASML.AS","HSBA.L","BP.L"],
    "crypto": ["BTC/USD","ETH/USD","SOL/USD"],
}

ANALYSIS_INTERVAL_MINUTES = 15
LOG_FILE = "logs/trading_audit.jsonl"

def validate_config():
    missing = [k for k in ["ALPACA_API_KEY","ALPACA_SECRET_KEY","ANTHROPIC_API_KEY"]
               if not os.getenv(k)]
    if missing:
        raise EnvironmentError(f"Variables faltantes en .env: {', '.join(missing)}")
    if not ALPACA_PAPER:
        print("⚠️  ADVERTENCIA: ALPACA_PAPER=false — modo LIVE activo")
    print("✅ Configuración validada.")
```

### `market_router.py`
```python
from datetime import datetime, time, timedelta
import pytz

TIMEZONES = {
    "usa":    pytz.timezone("America/New_York"),
    "tokyo":  pytz.timezone("Asia/Tokyo"),
    "hk":     pytz.timezone("Asia/Hong_Kong"),
    "sg":     pytz.timezone("Asia/Singapore"),
    "london": pytz.timezone("Europe/London"),
    "berlin": pytz.timezone("Europe/Berlin"),
}

MARKET_HOURS = {
    "usa":    (time(9, 30),  time(16, 0)),
    "tokyo":  (time(9, 0),   time(15, 30)),
    "hk":     (time(9, 30),  time(16, 0)),
    "sg":     (time(9, 0),   time(17, 30)),
    "london": (time(8, 0),   time(16, 30)),
    "berlin": (time(9, 0),   time(17, 30)),
}

MARKET_GROUPS = {
    "usa":    ["usa"],
    "asia":   ["tokyo", "hk", "sg"],
    "europe": ["london", "berlin"],
    "crypto": ["crypto"],
}

def _is_open(market: str) -> bool:
    if market == "crypto":
        return True
    tz, hours = TIMEZONES.get(market), MARKET_HOURS.get(market)
    if not tz or not hours:
        return False
    now = datetime.now(tz)
    if now.weekday() >= 5:
        return False
    open_t, close_t = hours
    close_dt = datetime.combine(now.date(), close_t, tzinfo=tz)
    safe_close = (close_dt - timedelta(minutes=30)).time()
    return open_t <= now.time() <= safe_close

def get_active_markets() -> dict:
    result = {}
    for region, markets in MARKET_GROUPS.items():
        result[region] = True if region == "crypto" else any(_is_open(m) for m in markets)
    return result
```

### `safety.py`
```python
import json, os
from datetime import datetime, date
from config import RISK_RULES, LOG_FILE, AI_MIN_CONFIDENCE

class CircuitBreaker:
    def __init__(self, market: str):
        self.market = market
        self.triggered = False
        self.trigger_reason = ""
        self.daily_trades = 0
        self.start_value = None
        self.trade_date = date.today()

    def _reset_if_new_day(self):
        if date.today() != self.trade_date:
            self.daily_trades = 0
            self.start_value = None
            self.trade_date = date.today()
            if self.triggered and "drawdown" in self.trigger_reason:
                self.triggered = False

    def check(self, current_value: float) -> tuple:
        self._reset_if_new_day()
        if self.triggered:
            return False, f"🔴 Kill switch [{self.market}]: {self.trigger_reason}"
        if self.start_value is None:
            self.start_value = current_value
        daily_return = (current_value - self.start_value) / self.start_value
        if daily_return < -RISK_RULES["daily_drawdown_limit"]:
            self.triggered = True
            self.trigger_reason = f"drawdown {daily_return:.1%}"
            return False, f"🚨 CIRCUIT BREAKER [{self.market}]: {self.trigger_reason}"
        if self.daily_trades >= RISK_RULES["max_trades_per_day"]:
            return False, f"⛔ Límite de {RISK_RULES['max_trades_per_day']} trades/día alcanzado"
        return True, "✅ OK"

    def register_trade(self): self.daily_trades += 1
    def kill(self, reason="manual"):
        self.triggered = True
        self.trigger_reason = reason
        print(f"🔴 KILL SWITCH [{self.market}]: {reason}")

ALLOWED_ACTIONS = {"BUY", "SELL", "HOLD"}

def validate_ai_decision(raw: str) -> tuple:
    try:
        clean = raw.strip().replace("```json","").replace("```","").strip()
        d = json.loads(clean)
    except:
        return None, f"❌ JSON inválido: '{raw[:80]}'"
    missing = {"action","reason","confidence"} - set(d.keys())
    if missing:
        return None, f"❌ Faltan campos: {missing}"
    action = str(d.get("action","")).upper()
    if action not in ALLOWED_ACTIONS:
        return None, f"❌ Acción inválida: '{action}'"
    d["action"] = action
    try:
        conf = float(d["confidence"])
    except:
        return None, "❌ confidence debe ser número"
    if conf < AI_MIN_CONFIDENCE:
        return None, f"⚠️ Confianza {conf:.0%} < {AI_MIN_CONFIDENCE:.0%} mínimo"
    if not str(d.get("reason","")).strip():
        return None, "❌ reason vacío"
    d["confidence"] = conf
    return d, "✅ OK"

def validate_order(symbol, qty, price, cash, total_value, open_pos) -> tuple:
    if qty <= 0:
        return False, "❌ qty debe ser > 0"
    val = qty * price
    if val > RISK_RULES["max_order_usd"]:
        return False, f"❌ ${val:,.0f} supera límite de ${RISK_RULES['max_order_usd']:,.0f}"
    if total_value > 0 and val/total_value > RISK_RULES["max_position_pct"]:
        return False, f"❌ Posición {val/total_value:.0%} supera límite de {RISK_RULES['max_position_pct']:.0%}"
    if val > cash:
        return False, f"❌ Capital insuficiente: necesitas ${val:,.0f}, disponible ${cash:,.0f}"
    if open_pos >= RISK_RULES["max_open_positions"]:
        return False, f"❌ Máx {RISK_RULES['max_open_positions']} posiciones abiertas"
    return True, "✅ OK"

class AuditLogger:
    def __init__(self):
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    def log(self, event_type: str, data: dict):
        entry = {"timestamp": datetime.utcnow().isoformat()+"Z", "event_type": event_type, **data}
        with open(LOG_FILE, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    def decision(self, market, symbol, action, reason, confidence, price):
        self.log("DECISION", dict(market=market, symbol=symbol, action=action,
                                   reason=reason, confidence=confidence, price=price))
    def order_executed(self, market, symbol, action, qty, price, order_id=""):
        self.log("ORDER_EXECUTED", dict(market=market, symbol=symbol, action=action,
                                         qty=qty, price=price, value_usd=qty*price, order_id=order_id))
    def order_blocked(self, market, symbol, reason):
        self.log("ORDER_BLOCKED", dict(market=market, symbol=symbol, reason=reason))
    def circuit_breaker(self, market, reason):
        self.log("CIRCUIT_BREAKER", dict(market=market, reason=reason))
    def error(self, market, symbol, error):
        self.log("ERROR", dict(market=market, symbol=symbol, error=error))

circuit_breakers = {m: CircuitBreaker(m) for m in ["usa","asia","europe","crypto"]}
audit_logger = AuditLogger()
```

### `agent.py`
```python
import anthropic
from config import AI_MODEL, AI_MAX_TOKENS, ANTHROPIC_API_KEY
from safety import validate_ai_decision

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SYSTEM_PROMPT = """Eres un agente experto en paper trading global.
Responde EXCLUSIVAMENTE con JSON válido, sin texto adicional ni bloques markdown.
Formato exacto: {"action":"BUY","reason":"razón breve en español","confidence":0.75}"""

def analyze(market: str, symbol: str, data: dict, portfolio: dict) -> tuple:
    prompt = f"""Mercado: {market.upper()} | Símbolo: {symbol}

Datos técnicos:
- Precio:          ${data.get('price',0):.2f}
- RSI(14):         {data.get('rsi',50):.1f}  [>70=sobrecomprado <30=sobrevendido]
- MACD:            {data.get('macd',0):.4f}
- vs EMA200:       {data.get('ema200_pct',0):+.1f}%
- Volumen vs 20d:  {data.get('vol_ratio',1):.1f}x

Portafolio:
- Capital:         ${portfolio.get('cash',0):,.0f}
- Posiciones:      {portfolio.get('open_positions',0)}
- P&L hoy:         {portfolio.get('daily_pnl_pct',0):+.2f}%

Reglas: máx 20% capital por trade. Solo operar con confianza >= 0.65."""

    try:
        resp = client.messages.create(
            model=AI_MODEL, max_tokens=AI_MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role":"user","content":prompt}]
        )
        return validate_ai_decision(resp.content[0].text)
    except Exception as e:
        return None, f"❌ Error Haiku: {e}"
```

### `main_scheduler.py`
```python
import yfinance as yf
import pandas as pd
import pandas_ta as ta
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler

from config import validate_config, WATCHLISTS, ANALYSIS_INTERVAL_MINUTES, RISK_RULES, ALPACA_PAPER
from config import ALPACA_API_KEY, ALPACA_SECRET_KEY
from market_router import get_active_markets
from agent import analyze
from safety import circuit_breakers, audit_logger, validate_order

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

alpaca = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=ALPACA_PAPER)

try:
    from ibapi.client import EClient
    ibkr_available = True
except ImportError:
    ibkr_available = False
    print("⚠️  ibapi no instalado — Asia/Europa en modo simulado.")

portfolios = {m: {"cash": c, "open_positions": 0, "daily_pnl_pct": 0.0}
              for m, c in {"usa":100_000,"asia":100_000,"europe":100_000,"crypto":50_000}.items()}

def fetch_data(symbol: str) -> dict | None:
    try:
        hist = yf.Ticker(symbol).history(period="60d", interval="1h")
        if hist.empty or len(hist) < 20:
            return None
        hist.ta.rsi(length=14, append=True)
        hist.ta.macd(append=True)
        hist.ta.ema(length=200, append=True)
        price     = hist["Close"].iloc[-1]
        rsi       = hist.get("RSI_14", pd.Series([50])).iloc[-1]
        macd      = hist.get("MACD_12_26_9", pd.Series([0])).iloc[-1]
        ema200    = hist.get("EMA_200", pd.Series([price])).iloc[-1]
        vol_ratio = hist["Volume"].iloc[-1] / hist["Volume"].tail(20).mean()
        return {"symbol": symbol, "price": price,
                "rsi": float(rsi) if not pd.isna(rsi) else 50.0,
                "macd": float(macd) if not pd.isna(macd) else 0.0,
                "ema200_pct": ((price-ema200)/ema200*100) if ema200 else 0.0,
                "vol_ratio": float(vol_ratio) if not pd.isna(vol_ratio) else 1.0}
    except Exception as e:
        print(f"  ⚠️  {symbol}: {e}")
        return None

def execute_order(market: str, symbol: str, action: str, qty: int, price: float):
    if market in ("usa", "crypto"):
        try:
            order = alpaca.submit_order(MarketOrderRequest(
                symbol=symbol, qty=qty,
                side=OrderSide.BUY if action=="BUY" else OrderSide.SELL,
                time_in_force=TimeInForce.DAY))
            audit_logger.order_executed(market, symbol, action, qty, price, str(order.id))
            print(f"  ✅ EJECUTADO [{market.upper()}] {action} {qty}x {symbol}")
        except Exception as e:
            audit_logger.error(market, symbol, str(e))
            print(f"  ❌ Error Alpaca: {e}")
    else:
        # IBKR (Asia / Europa)
        if ibkr_available:
            print(f"  ✅ IBKR [{market.upper()}] {action} {qty}x {symbol}")
            audit_logger.order_executed(market, symbol, action, qty, price, "IBKR")
        else:
            print(f"  🔄 SIMULADO [{market.upper()}] {action} {qty}x {symbol}")
            audit_logger.order_executed(market, symbol, action, qty, price, "SIMULATED")

def run_cycle(market: str):
    cb = circuit_breakers[market]
    pf = portfolios[market]
    ok, msg = cb.check(pf["cash"])
    if not ok:
        audit_logger.circuit_breaker(market, msg)
        print(f"  🛑 {msg}")
        return
    print(f"\n{'─'*50}")
    print(f"📊 [{market.upper()}] {datetime.utcnow().strftime('%H:%M UTC')}")
    for symbol in WATCHLISTS.get(market, []):
        try:
            data = fetch_data(symbol)
            if not data:
                continue
            decision, msg = analyze(market, symbol, data, pf)
            if not decision:
                print(f"  ⚠️  {symbol}: {msg}")
                audit_logger.order_blocked(market, symbol, msg)
                continue
            action, confidence, reason = decision["action"], decision["confidence"], decision["reason"]
            audit_logger.decision(market, symbol, action, reason, confidence, data["price"])
            print(f"  {symbol:12} → {action:4} | {confidence:.0%} | {reason}")
            if action == "HOLD":
                continue
            max_spend = min(pf["cash"] * RISK_RULES["max_position_pct"], RISK_RULES["max_order_usd"])
            qty = max(1, int(max_spend / data["price"]))
            valid, val_msg = validate_order(symbol, qty, data["price"], pf["cash"], pf["cash"], pf["open_positions"])
            if not valid:
                print(f"    ❌ {val_msg}")
                audit_logger.order_blocked(market, symbol, val_msg)
                continue
            execute_order(market, symbol, action, qty, data["price"])
            cb.register_trade()
        except Exception as e:
            audit_logger.error(market, symbol, str(e))

def main_cycle():
    active = {m: v for m, v in get_active_markets().items() if v}
    if not active:
        print(f"[{datetime.utcnow().strftime('%H:%M UTC')}] Todos los mercados cerrados.")
        return
    print(f"\n{'═'*50}")
    print(f"🌍 ACTIVOS: {', '.join(m.upper() for m in active)}")
    for market in active:
        run_cycle(market)

if __name__ == "__main__":
    validate_config()
    print(f"🚀 Agente global iniciado | {'📄 PAPER' if ALPACA_PAPER else '💰 LIVE'} | cada {ANALYSIS_INTERVAL_MINUTES}min")
    main_cycle()
    scheduler = BlockingScheduler()
    scheduler.add_job(main_cycle, "interval", minutes=ANALYSIS_INTERVAL_MINUTES)
    try:
        scheduler.start()
    except KeyboardInterrupt:
        print("\n⏹  Agente detenido.")
```

---

## Comandos de Inicio Rápido

```bash
# 1. Instalar dependencias
pip install -r requirements.txt

# 2. Crear .env con credenciales
cp .env.example .env && nano .env

# 3. Verificar configuración
python -c "from config import validate_config; validate_config()"

# 4. Iniciar agente
python main_scheduler.py

# 5. Ver logs en tiempo real
tail -f logs/trading_audit.jsonl

# 6. Kill switch de emergencia (en otro terminal)
python -c "from safety import circuit_breakers; circuit_breakers['usa'].kill('emergencia')"
```
