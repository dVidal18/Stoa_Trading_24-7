# Contributing to STOA Trading Agent v2

Thank you for your interest in contributing! This guide will help you get started.

## 📋 Code of Conduct

- Be respectful and inclusive
- Report issues responsibly
- Focus on code quality and safety

## 🔄 Development Workflow

### 1. Setup Development Environment

```bash
git clone https://github.com/yourusername/stoa-trading-24.git
cd stoa-trading-24
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Create a Feature Branch

```bash
git checkout -b feature/your-feature-name
# or bugfix/issue-number
```

### 3. Make Changes

- Edit files as needed
- Follow the existing code style
- Add comments for complex logic
- Test thoroughly before submitting

### 4. Test Your Changes

**Single cycle test:**
```bash
python3 main_scheduler.py --once
```

**Test specific symbol:**
```bash
python3 main_scheduler.py --once --symbol AAPL
```

**Run test suite:**
```bash
python3 -m pytest test_*.py -v
```

**Check logs:**
```bash
tail -f logs/trading_audit.jsonl | jq .
```

### 5. Commit & Push

```bash
git add .
git commit -m "Add: description of change"
git push origin feature/your-feature-name
```

### 6. Submit Pull Request

- Link related issues: `Fixes #123`
- Describe what was changed and why
- Include testing results
- Request review from maintainers

## 📝 Code Style

### Python

- Use **snake_case** for functions and variables
- Use **PascalCase** for classes
- Add docstrings to functions:

```python
def analyze_symbol(symbol: str, confidence_threshold: float = 0.65) -> dict:
    """
    Analyze a single symbol using Claude AI and technical indicators.
    
    Args:
        symbol: Stock symbol (e.g., "AAPL")
        confidence_threshold: Minimum confidence to trigger signal (0.0-1.0)
    
    Returns:
        Decision dict with keys: action, confidence, reason, target_price
    """
    # Implementation
    pass
```

### Comments

```python
# Use for complex business logic
# Explain WHY, not WHAT (code explains itself)

# ❌ Bad
price = price * 1.05  # Multiply by 1.05

# ✅ Good
price = price * 1.05  # Apply 5% profit target per STRATEGY_PARAMS["SWING"]
```

### Type Hints

Use type hints for clarity (Python 3.9+ compatible):

```python
from typing import Dict, List, Optional

def score_signals(
    indicators: Dict[str, float],
    regime: str = "NEUTRAL"
) -> Optional[float]:
    """..."""
    pass
```

## 🔒 Security Considerations

### Never:
- ❌ Commit `.env` files or credentials
- ❌ Hardcode API keys in code
- ❌ Log sensitive data to files
- ❌ Use plain HTTP for external APIs

### Always:
- ✅ Use environment variables for secrets
- ✅ Validate user input (CLI args, config)
- ✅ Log decisions for audit trail
- ✅ Test with paper trading only

## 📊 What to Contribute

### High Priority
- [ ] Bug fixes (safety, performance)
- [ ] New technical indicators
- [ ] Risk management improvements
- [ ] Documentation improvements
- [ ] Test coverage

### Medium Priority
- [ ] New market support
- [ ] Alternative brokers/APIs
- [ ] Enhanced logging
- [ ] Dashboard improvements

### Lower Priority
- [ ] UI cosmetics
- [ ] Minor optimizations
- [ ] Code refactoring (style-only)

## 🧪 Testing Checklist

Before submitting a PR:

- [ ] Ran `python3 main_scheduler.py --once` successfully
- [ ] Checked `logs/trading_audit.jsonl` for errors
- [ ] Validated configuration with `config.validate_config()`
- [ ] No new warnings or exceptions
- [ ] Changes don't break existing functionality
- [ ] Circuit breaker still blocks bad trades
- [ ] Credentials are not exposed

## 🐛 Reporting Issues

Use GitHub Issues with:

**Title:** Clear, specific description  
**Labels:** bug, feature-request, documentation, question  
**Body:**

```markdown
## Description
What's the issue?

## Steps to Reproduce
1. Run ...
2. Expected ...
3. Got ...

## Logs
```
tail -f logs/trading_audit.jsonl
```

## Environment
- Python version: 3.9+
- OS: macOS/Linux/Windows
- Key dependencies: anthropic, alpaca-py, yfinance
```

## 📚 Resources

- **Main README:** [README.md](./README.md)
- **System Guide:** [GUIA_SISTEMA.md](./GUIA_SISTEMA.md)
- **Config Reference:** [config.py](./config.py)
- **Safety Module:** [safety.py](./safety.py)

## 🎓 Learning Resources

- [Claude API Docs](https://docs.anthropic.com)
- [Alpaca Trading Docs](https://docs.alpaca.markets)
- [Interactive Brokers API](https://www.interactivebrokers.com/en/trading/tws.php)
- [Technical Analysis Library](https://github.com/bukosabino/ta)

## 💡 Tips for Contributors

1. **Read existing code first** — understand patterns before changing
2. **Test conservatively** — use `--once` flag, never real money
3. **Keep commits focused** — one feature per PR
4. **Write clear messages** — future maintainers will thank you
5. **Ask questions** — open a Discussion if unsure

---

**Thank you for contributing!** 🚀
