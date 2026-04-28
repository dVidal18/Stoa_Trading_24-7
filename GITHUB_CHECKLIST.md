# GitHub Upload Checklist ✅

Use this checklist before pushing to GitHub:

## 📋 Pre-Upload Verification

### Security & Secrets
- [ ] `.env` file is NOT in the repository
- [ ] No hardcoded API keys in Python files
- [ ] `.env.example` exists and is complete
- [ ] All secrets are in `config.py` with `os.getenv()`
- [ ] `.gitignore` is configured properly
- [ ] No AWS keys, tokens, or credentials anywhere

### Documentation
- [ ] `README.md` is complete and accurate
- [ ] `CONTRIBUTING.md` exists with clear guidelines
- [ ] `SECURITY.md` explains vulnerability reporting
- [ ] `LICENSE` file is included (MIT)
- [ ] `GUIA_SISTEMA.md` is present (Spanish guide)
- [ ] All code has docstrings where needed

### Code Quality
- [ ] No debug print statements
- [ ] No commented-out code blocks
- [ ] Type hints are used (Python 3.9+ compatible)
- [ ] `config.py` is comprehensive and documented
- [ ] Error handling is appropriate
- [ ] No TODO or FIXME comments without issues

### Configuration Files
- [ ] `setup.py` is present with metadata
- [ ] `requirements.txt` is up-to-date and pinned versions
- [ ] `pyrightconfig.json` or similar type checking config exists
- [ ] No `.vscode/` or `.idea/` directories

### Testing & Validation
- [ ] Ran `python3 main_scheduler.py --once` successfully
- [ ] Checked `logs/trading_audit.jsonl` for format
- [ ] Tested with a few different symbols
- [ ] Circuit breaker is working
- [ ] Configuration validation passes

### GitHub Templates
- [ ] `.github/ISSUE_TEMPLATE/bug_report.md` exists
- [ ] `.github/ISSUE_TEMPLATE/feature_request.md` exists
- [ ] `.github/pull_request_template.md` exists

### Repository Setup
- [ ] Repository name: `stoa-trading-24` (or similar)
- [ ] Description: "Multi-market AI trading bot"
- [ ] Topics: `trading`, `ai`, `claude`, `alpaca`, `crypto`
- [ ] Public/Private: Public (unless sensitive)
- [ ] License: MIT

## 📁 Directory Structure Check

```
stoa-trading-24/
├── ✅ .gitignore
├── ✅ .env.example
├── ✅ README.md
├── ✅ CONTRIBUTING.md
├── ✅ SECURITY.md
├── ✅ LICENSE
├── ✅ setup.py
├── ✅ requirements.txt
├── ✅ GUIA_SISTEMA.md
├── ✅ config.py
├── ✅ main_scheduler.py
├── ✅ decision_engine.py
├── ✅ market_router.py
├── ✅ symbol_scorer.py
├── ✅ safety.py
├── ✅ data_enrichment.py
├── ✅ logs/ (directory exists, with .gitignore to exclude real logs)
├── ✅ dashboard/ (if included)
├── ✅ .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md
│   │   └── feature_request.md
│   └── pull_request_template.md
└── ✅ pyrightconfig.json
```

## 🔐 Final Security Review

```bash
# Check for secrets in filenames
find . -type f -name "*secret*" -o -name "*key*" -o -name "*credential*"

# Check for .env references
grep -r "\.env" --include="*.py" .

# Verify .env is ignored
git check-ignore .env

# Check for TODO/FIXME without issues
grep -r "TODO\|FIXME" --include="*.py" . | grep -v "#"

# Verify no hardcoded credentials
grep -r "sk-ant-\|ALPACA_\|IBKR_" --include="*.py" . | grep -v "os.getenv\|config\.\|#"
```

## 📤 Git Commands for Upload

```bash
# Initialize git (if not done)
git init
git config user.name "Your Name"
git config user.email "your.email@example.com"

# Add all files
git add .

# Verify what will be committed
git status
git diff --cached

# Create first commit
git commit -m "Initial commit: STOA Trading Agent v2"

# Add remote
git remote add origin https://github.com/yourusername/stoa-trading-24.git

# Push to GitHub
git branch -M main
git push -u origin main
```

## ✨ Post-Upload Tasks

- [ ] Verify files appear on GitHub
- [ ] Test README displays correctly
- [ ] Add repository topics (trading, ai, claude, etc.)
- [ ] Enable GitHub Pages (if desired)
- [ ] Set up GitHub Actions (if desired)
- [ ] Create first issue for testing
- [ ] Announce on social media / forums

## 🚀 Optional Enhancements

- [ ] Add GitHub Actions for CI/CD
- [ ] Set up Dependabot for dependency updates
- [ ] Create a CHANGELOG.md
- [ ] Add code of conduct
- [ ] Create discussion forum
- [ ] Set up project board

---

**Status:** Ready to upload ✅
**Last Checked:** April 17, 2026
