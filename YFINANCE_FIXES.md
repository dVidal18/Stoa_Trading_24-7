# yfinance Fixes — Robust Data Fetching with Retries & Caching

## Problem
yfinance API was returning invalid JSON (markdown code blocks instead of data), causing:
- All backtests to fail (0 bars downloaded)
- Warnings about invalid JSON in logs
- Rate limiting (429 errors)
- Temporary service degradation

## Solution: Resilient Wrapper

Created `yfinance_wrapper.py` with:

### 1. **Automatic Retries**
- Exponential backoff: 1s → 2s → 4s
- Configurable max retries (default: 3)
- Logging for each attempt

### 2. **Rate Limiting**
- 0.5s delay between requests (per symbol)
- Prevents throttling from Yahoo Finance API

### 3. **Data Validation**
- Checks for minimum rows (configurable)
- Validates OHLCV columns present
- Detects NaN corruption (> 10% NaN = invalid)
- Structure validation for multi-level columns

### 4. **Intelligent Fallback**
- Pickle cache in `logs/yfinance_cache/`
- If fetch fails, uses last successful data
- Never returns None if cached data exists
- Auto-saves successful downloads

### 5. **Comprehensive Logging**
- Per-attempt logs with timestamps
- Cache hit/miss tracking
- Error categorization (JSON decode, network, structure)

## Files Updated

| File | Changes |
|------|---------|
| `analysis/data_fetcher.py` | `fetch_data()`, `fetch_vix()` use wrapper |
| `backtester.py` | `download_data()` uses wrapper |
| `forex_scorer.py` | `_get_d1_context()` uses wrapper |
| `crypto_data.py` | `fetch_crypto_data()` uses wrapper |
| `main_scheduler.py` | `fetch_data()`, `fetch_vix()` use wrapper |
| `asia_validator.py` | All `yf.download()` calls use wrapper |

## Usage

### Basic
```python
from yfinance_wrapper import download_with_retries

df = download_with_retries("AAPL", period="1y", interval="1h", min_rows=30)
if df is not None:
    print(f"Downloaded {len(df)} rows")
```

### With Custom Parameters
```python
df = download_with_retries(
    "BTC-USD",
    period="2y",
    interval="1d",
    min_rows=250,
    max_retries=5
)
```

### Clear Cache
```python
from yfinance_wrapper import clear_cache

clear_cache("AAPL")  # Clear specific symbol
clear_cache()         # Clear all
```

## Testing

### Test wrapper directly
```bash
python3 -c "from yfinance_wrapper import download_with_retries; df = download_with_retries('AAPL', period='1y', interval='1h'); print(f'✅ Downloaded {len(df)} rows' if df is not None else '❌ Failed')"
```

### Test backtester
```bash
python3 backtester.py --symbol AAPL --period 1y
```

### Monitor cache
```bash
ls -lh logs/yfinance_cache/
```

## Benefits

| Before | After |
|--------|-------|
| ❌ Fails on network error | ✅ Retries up to 3x with backoff |
| ❌ Invalid JSON crashes | ✅ Validates structure before returning |
| ❌ Rate limited (429 errors) | ✅ Smart rate limiting per symbol |
| ❌ No fallback | ✅ Uses cached data if available |
| ❌ Silent failures | ✅ Comprehensive logging |

## Monitoring

### Check logs
```bash
tail -f logs/scheduler.log | grep -i yfinance
```

### Count cache hits/misses
```bash
grep -c "Using cached data" logs/scheduler.log
grep -c "Downloaded" logs/scheduler.log
```

## Future Improvements

- [ ] Implement Redis caching (instead of pickle)
- [ ] Add metrics dashboard for cache hit rate
- [ ] Support alternative data sources (Alpha Vantage fallback)
- [ ] Async batch downloads for multiple symbols
- [ ] Webhook notifications on persistent failures
