# Security Policy

## 🔒 Reporting Vulnerabilities

**Please do NOT open public issues for security vulnerabilities.**

Instead, email security concerns to:
```
stoa.bot@icloud.com
```

Include:
- Description of vulnerability
- Steps to reproduce
- Potential impact
- Suggested fix (if any)

We will acknowledge receipt within 48 hours and work toward a fix.

## ⚠️ Important Security Notes

### 1. Paper Trading Only
- **NEVER** use real money with this bot
- Always set `ALPACA_PAPER=true`
- Interactive Brokers should use port 7497 (paper), never 7496 (live)

### 2. Credential Management
- Store API keys in `.env` (never commit)
- Use environment variables, not hardcoded secrets
- Rotate keys regularly
- Limit broker API key permissions to paper trading only

### 3. Circuit Breaker System
The bot has 5 safety layers:
1. ✅ No hardcoded secrets
2. ✅ Position size limits (max 20% per trade)
3. ✅ Daily drawdown halt (> -3%)
4. ✅ Confidence threshold (min 65%)
5. ✅ Audit trail (every decision logged)

All trades are **paper only** — no real funds are at risk.

### 4. Data Security
- Trading decisions are logged to `logs/trading_audit.jsonl`
- Performance data in `logs/performance_history.json`
- These files may contain trade history — handle sensitively
- Do NOT commit logs to public repos

### 5. Third-Party Integrations
- GitHub & Reddit tokens are optional
- Treated as optional enrichment only
- Bot continues trading if integrations fail
- Validate all API responses

## 🛡️ Security Checklist for Deployment

- [ ] `.env` file is in `.gitignore`
- [ ] No API keys hardcoded in Python files
- [ ] `ALPACA_PAPER=true` is set
- [ ] IBKR port is 7497 (paper), not 7496 (live)
- [ ] Circuit breaker thresholds are conservative
- [ ] Logs do not contain sensitive data
- [ ] Regular backups of audit trail
- [ ] Monitor system for unusual activity

## 🔍 Incident Response

If a security issue is discovered:

1. **Immediately** disable trading: `circuit_breakers["all"].kill()`
2. **Audit** the logs to understand impact
3. **Contact** us at stoa.bot@icloud.com
4. **Document** the issue for review
5. **Patch** and redeploy once safe

## 📚 Best Practices

### API Key Rotation
```bash
# Every 90 days, rotate keys in your broker accounts:
# 1. Generate new API keys
# 2. Update .env file
# 3. Verify bot still works
# 4. Delete old keys from broker
```

### Log Management
```bash
# Archive old logs to avoid accumulation
tar -czf logs_backup_$(date +%Y%m%d).tar.gz logs/
rm -rf logs/*.jsonl logs/*.json
```

### Dependency Audits
```bash
# Check for vulnerable packages
pip install safety
safety check
```

### Rate Limiting
- Alpaca API: 200 requests/min
- Yahoo Finance: Not rate limited (free)
- IBKR: Connection-based throttling
- Claude API: Per-account tier limits

## 🚨 Known Limitations

1. **No real-time security audit** — relies on external monitoring
2. **Paper trading only** — cannot prevent real-money mistakes if keys are compromised
3. **No encryption** — `.env` and logs stored in plaintext
4. **Limited broker API permissions** — some advanced features unavailable

## 📖 Additional Resources

- [OWASP Top 10](https://owasp.org/www-project-top-ten/)
- [Secure Coding Best Practices](https://owasp.org/www-community/attacks/)
- [Python Security](https://python.readthedocs.io/en/stable/library/security_warnings.html)
- [API Key Management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)

---

**Last Updated:** April 17, 2026  
**Version:** 2.0
