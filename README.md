# STOA Global Trading Agent v2

**Multi-market AI trading bot** — Automated analysis and paper trading across US equities, Asia, Europe, and Crypto with Claude AI and optional enrichment via MCP integrations.

![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Status: Active](https://img.shields.io/badge/status-active-success)

## 🎯 Overview

STOA v2 is a **24/5 global trading system** that:

- ✅ Analyzes **4 independent markets** sequentially (USA, Asia, Europe, Crypto)
- ✅ Uses **Claude AI** (Haiku 4.5) for intelligent signal generation
- ✅ Executes on **paper trading accounts** (Alpaca, IBKR)
- ✅ Logs every decision in **audit trail** (JSON Lines format)
- ✅ Runs on a **15-minute cycle** via APScheduler
- ✅ Includes **5-layer circuit breaker** safety system
- ✅ Optional **MCP enrichment** (GitHub/Reddit sentiment)

## 📊 Key Features

### Market Coverage
| Market | Symbols | Broker | Hours |
|--------|---------|--------|-------|
| **USA** | SPY, QQQ, Tech/Finance | Alpaca | 09:30–16:00 EST |
| **Asia** | Toyota, SoftBank, TSMC | IBKR | 07:00–14:30 JST |
| **Europe** | Volkswagen, SAP, ASML | IBKR | 08:00–16:30 CET |
| **Crypto** | BTC-USD, ETH-USD, SOL-USD | Alpaca | 24/5 |

### Analysis Framework
- **Technical Indicators:** RSI, MACD, EMA, Bollinger Bands, ATR
- **Regime Detection:** Trend vs Mean-Reversion via EMA50/200
- **Confidence Scoring:** 0–100 scale from Claude + technical signals
- **Risk Management:** Position sizing, stop-loss, take-profit scaling
- **Audit Trail:** Every decision logged to `logs/trading_audit.jsonl`

## 🚀 Quick Start

### 1. Clone & Setup

```bash
git clone https://github.com/YOUR_USERNAME/stoa-trading-24.git
cd stoa-trading-24
python3 -m venv venv
source venv/bin/activate  # or: venv\Scripts\activate on Windows
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

> **Note:** IBKR API requires manual installation from [Interactive Brokers](https://interactivebrokers.com).  
> For USA/Crypto only: skip IBKR and use Alpaca alone.

### 3. Configure Credentials

Copy `.env.example` to `.env` and fill in your API keys:

```bash
cp .env.example .env
# Edit .env with your credentials:
# - ANTHROPIC_API_KEY (Claude API)
# - ALPACA_API_KEY / ALPACA_SECRET_KEY (Alpaca Paper Trading)
# - IBKR_HOST, IBKR_PORT, IBKR_CLIENT_ID (optional — for Asia/Europe)
# - GITHUB_TOKEN, REDDIT credentials (optional — for enrichment)
```

**⚠️ Security:** Never commit `.env` — it's in `.gitignore`.

### 4. Run a Single Cycle

```bash
python3 main_scheduler.py --once
```

Expected output:
```
[2026-04-17 14:30:00] 🤖 STOA Trading Agent Starting...
[2026-04-17 14:30:05] 📍 USA Market: Analyzing 20 symbols...
[2026-04-17 14:30:15]   ✅ AAPL: BUY (confidence: 0.78)
[2026-04-17 14:30:20] 📍 CRYPTO Market: Analyzing BTC, ETH...
[2026-04-17 14:31:00] ✅ Cycle complete | Decisions logged to logs/trading_audit.jsonl
```

### 5. Run Continuously (Every 15 Minutes)

```bash
python3 main_scheduler.py
```

Stop with `Ctrl+C`.

### 6. Monitor Real-Time Audit Trail

```bash
tail -f logs/trading_audit.jsonl | jq .
```

## 📁 Project Structure

```
stoa-trading-24/
├── main_scheduler.py              # Entry point — market router + scheduler
├── config.py                      # Centralized configuration
├── market_router.py               # Market sequencing logic
├── decision_engine.py             # Claude AI + signal scoring
├── symbol_scorer.py               # Technical indicator scoring
├── data_enrichment.py             # Optional MCP integrations
├── safety.py                      # 5-layer circuit breaker
├── 
├── logs/
│   ├── trading_audit.jsonl        # Audit trail (append-only)
│   ├── weekly_reports/            # Human-readable summaries
│   └── performance_history.json   # P&L tracking
├── 
├── dashboard/                     # (Optional) Streamlit monitoring
│   └── app.py
├── 
├── .env.example                   # Template for credentials
├── requirements.txt               # Python dependencies
├── GUIA_SISTEMA.md               # Detailed system guide (Spanish)
└── README.md                      # This file
```

## ⚙️ Configuration

All settings in `config.py`:

### Strategy Modes

```python
STRATEGY_MODE = "SWING"  # or "QUICK"

STRATEGY_PARAMS = {
    "SWING": {
        "take_profit_pct": 0.10,        # +10% target
        "stop_loss_pct": 0.05,          # -5% stop
        "atr_tp_mult": 3.0,             # 3x ATR for TP
        "atr_sl_mult": 1.5,             # 1.5x ATR for SL
    },
    "QUICK": {
        "take_profit_pct": 0.04,        # +4% target
        "stop_loss_pct": 0.02,          # -2% stop
        ...
    }
}
```

### Risk Rules

```python
RISK_RULES = {
    "max_position_pct": 0.20,           # Max 20% of capital per trade
    "max_open_positions": 3,            # Max 3 open per market
    "max_order_usd": 20_000,            # Max $20k per order
    "daily_drawdown_limit": 0.03,       # Circuit breaker at -3%
}
```

### Capital Allocation

```python
INITIAL_CAPITAL = {
    "usa": 140_000,         # Alpaca Paper
    "asia": 500_000,        # IBKR Paper
    "europe": 500_000,      # IBKR Paper
    "crypto": 58_000,       # Alpaca Paper
}
```

See `config.py` for all ~100+ configuration options.

## 🔒 Safety & Risk Management

### 5-Layer Circuit Breaker

| Layer | Rule | Action |
|-------|------|--------|
| **1** | No hardcoded secrets | Reject if `.env` missing |
| **2** | Position limits | Max 20% capital per trade |
| **3** | Daily drawdown > -3% | Halt trading for market |
| **4** | Confidence < 65% | Reject low-conviction signals |
| **5** | Audit trail | Log every decision |

### Emergency Controls

```python
from safety import circuit_breakers

# Manual kill switch
circuit_breakers["usa"].kill(reason="Manual halt")

# Check status
print(circuit_breakers["asia"].is_active())  # True/False
```

## 📊 Monitoring

### Real-Time Logs

```bash
# Watch all trading decisions
tail -f logs/trading_audit.jsonl | jq '.action, .symbol, .confidence'

# Filter by market
tail -f logs/trading_audit.jsonl | jq 'select(.market == "crypto")'

# Filter by event type
tail -f logs/trading_audit.jsonl | jq 'select(.event_type == "ORDER_EXECUTED")'
```

### Performance Tracking

```bash
# View historical P&L
cat logs/performance_history.json | jq '.summary'

# Weekly reports
ls -la logs/weekly_reports/
```

### Dashboard (Optional)

```bash
cd dashboard
streamlit run app.py --server.headless true
```

Opens at `http://localhost:8501`.

## 🧪 Testing

Run test suite:

```bash
python3 -m pytest test_decision_engine.py -v
```

Single-cycle validation:

```bash
python3 main_scheduler.py --once --symbol AAPL
```

## 🔧 Troubleshooting

### Issue: "ANTHROPIC_API_KEY faltante"
**Solution:** Create `.env` from `.env.example` and add your key:
```bash
cp .env.example .env
# Edit .env and add: ANTHROPIC_API_KEY=sk-ant-...
```

### Issue: "Alpaca keys not configured"
**Solution:** USA & Crypto will run in **simulated mode**. For live paper trading:
```bash
# Get keys from https://app.alpaca.markets → Paper Trading → API Keys
ALPACA_API_KEY=PKxxxxxx
ALPACA_SECRET_KEY=xxxxxx
```

### Issue: IBKR fails for Asia/Europe
**Solution:** IBKR is optional. If unavailable, trades fall back to simulation. To enable:
1. Download [Trader Workstation](https://www.interactivebrokers.com/en/trading/tws.php)
2. Enable API (TWS → Settings → API → Enable)
3. Configure port (7497=Paper, 7496=Live)

### Issue: "No module named 'ibapi'"
**Solution:** Install manually:
```bash
# Download from interactivebrokers.com/en/trading/tws.php
# Navigate to: IBController/IBController/Libs
pip install ibapi-10.19.2.tar.gz
```

## 📈 Performance Metrics

Tracked in `logs/performance_history.json`:

```json
{
  "timestamp": "2026-04-17T14:30:00Z",
  "market": "usa",
  "total_trades": 45,
  "win_rate": 0.62,
  "profit_loss": 2840.50,
  "max_drawdown": -0.08,
  "sharpe_ratio": 1.24
}
```

## 🤝 Contributing

1. Fork the repo
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Make changes and test: `python3 main_scheduler.py --once`
4. Commit: `git commit -m "Add: my feature"`
5. Push: `git push origin feature/my-feature`
6. Submit a Pull Request

## 📝 License

MIT License — See LICENSE file for details.

## 📧 Contact & Support

- **Issues:** [GitHub Issues](https://github.com/YOUR_USERNAME/stoa-trading-24/issues)
- **Discussions:** [GitHub Discussions](https://github.com/YOUR_USERNAME/stoa-trading-24/discussions)
- **Email:** *(configure in your fork)*

## 🔗 Related Projects

- **[STOA_TRADING](../STOA_TRADING/)** — v1 Agent (single-symbol, Opus)
- **[Claude AI](../Claude/)** — Alpha Vantage research agent
- **[Informe_web](../Informe_web/)** — PDF report generator
- **[MCP_INTEGRACIONES](../MCP_INTEGRACIONES/)** — Shared integrations

## 📚 Additional Resources

- **System Guide:** [GUIA_SISTEMA.md](./GUIA_SISTEMA.md) (Spanish)
- **Config Reference:** [config.py](./config.py)
- **Market Freeze Status:** [MARKET_FREEZE_STATUS.md](./MARKET_FREEZE_STATUS.md)

---

**Last Updated:** April 2026  
**Version:** 2.0 (24/5 Global)  
**Status:** ✅ Active
