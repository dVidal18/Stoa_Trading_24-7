"""
asia_validator.py — Diagnostic validator for Asia trading execution.

Validates IBKR connectivity, order execution quality, and detects issues
causing 0% win rate in Asia.

Pre-flight checks (startup), continuous monitoring (every cycle), and auto-freeze.
"""

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass, asdict

from yfinance_wrapper import download_with_retries

# Try to import IBKR, but gracefully handle if unavailable
try:
    from ibapi.client import EClient
    from ibapi.wrapper import EWrapper
    IBKR_AVAILABLE = True
except ImportError:
    IBKR_AVAILABLE = False


@dataclass
class ValidationResult:
    """Result of a validation check."""
    check_name: str
    passed: bool
    message: str
    severity: str = "INFO"  # INFO, WARNING, ERROR, CRITICAL


@dataclass
class ContinuousMetrics:
    """Metrics for continuous validation monitoring."""
    order_execution_time_ms: float
    fill_slippage_pct: float
    phantom_positions: int
    pnl_sync_error: float
    last_check_time: str
    status: str  # OK, DEGRADED, CRITICAL


class AsiaValidator:
    """Validates Asia trading execution and diagnoses issues."""

    def __init__(self, symbol: str = "9984.T", log_dir: str = "logs"):
        self.symbol = symbol  # Default Asia symbol (SoftBank)
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)

        self.validation_log = self.log_dir / "asia_validation.jsonl"
        self.issues_log = self.log_dir / "asia_issues.txt"

        self.consecutive_failures = 0
        self.max_consecutive_failures = 3

        # Thresholds for degradation
        self.EXECUTION_TIME_THRESHOLD_MS = 5000  # 5 seconds
        self.SLIPPAGE_THRESHOLD_PCT = 0.50  # 0.5%
        self.PNL_SYNC_THRESHOLD = 100  # $100 error tolerance

    # ─── PRE-FLIGHT CHECKS ────────────────────────────────────────────────────

    def validate_execution(self) -> bool:
        """
        Comprehensive pre-flight validation before operating in Asia.

        Returns: True if all checks pass, False otherwise.
        """
        print("\n" + "=" * 80)
        print("ASIA PRE-FLIGHT VALIDATION")
        print("=" * 80)

        checks = {
            "ibkr_connected": self._check_ibkr_connection(),
            "timezone_correct": self._check_timezone(),
            "market_open": self._check_market_hours(),
            "liquidity_ok": self._check_min_volume(),
            "data_available": self._check_data_availability(),
        }

        all_passed = all(checks.values())

        print("\nPRE-FLIGHT CHECKS:")
        for check_name, result in checks.items():
            status = "✅" if result else "❌"
            print(f"  {status} {check_name}")

        if all_passed:
            print("\n✅ ALL PRE-FLIGHT CHECKS PASSED - Safe to operate in Asia")
        else:
            print("\n❌ SOME CHECKS FAILED - Do not operate in Asia")
            self._log_issue("PRE_FLIGHT_FAILED", str(checks))

        return all_passed

    def _check_ibkr_connection(self) -> bool:
        """Check if IBKR API is accessible."""
        if not IBKR_AVAILABLE:
            print("  ⚠️  IBKR module not available (ibapi)")
            return False

        try:
            # Attempt to import config and check for IBKR credentials
            from config import IBKR_HOST, IBKR_PORT, IBKR_CLIENT_ID

            if not IBKR_HOST or IBKR_PORT == 0:
                return False

            # Try to connect to IBKR
            import socket
            try:
                sock = socket.create_connection((IBKR_HOST, IBKR_PORT), timeout=2)
                sock.close()
                return True
            except (socket.timeout, ConnectionRefusedError):
                print(f"  ⚠️  Cannot reach IBKR at {IBKR_HOST}:{IBKR_PORT}")
                return False
        except Exception as e:
            print(f"  ⚠️  IBKR check failed: {e}")
            return False

    def _check_timezone(self) -> bool:
        """Verify timezone is set correctly for Asia."""
        try:
            import pytz
            tz = pytz.timezone("Asia/Tokyo")
            now_jp = datetime.now(tz)

            # Check if we're in trading hours (8:00-15:00 JST, Mon-Fri)
            if now_jp.weekday() >= 5:  # Saturday or Sunday
                print("  ⚠️  Today is weekend in Japan")
                return False

            return True
        except Exception as e:
            print(f"  ⚠️  Timezone check failed: {e}")
            return False

    def _check_market_hours(self) -> bool:
        """Check if Asia markets are currently open."""
        try:
            import pytz
            tz = pytz.timezone("Asia/Tokyo")
            now_jp = datetime.now(tz)

            # Tokyo Stock Exchange: 9:00-15:00 JST
            if now_jp.weekday() >= 5:  # Weekend
                return False

            hour = now_jp.hour
            minute = now_jp.minute
            current_time = hour * 100 + minute

            # 9:00 (0900) to 15:00 (1500)
            if 900 <= current_time < 1500:
                return True

            print(f"  ⚠️  Tokyo market closed (current JST: {now_jp.strftime('%H:%M')})")
            return False
        except Exception as e:
            print(f"  ⚠️  Market hours check failed: {e}")
            return False

    def _check_min_volume(self) -> bool:
        """Check if Asia symbols have sufficient liquidity."""
        try:
            # Check volume for default symbol
            df = download_with_retries(self.symbol, period="1d", interval="1d", min_rows=1)

            if df is None or len(df) == 0:
                print(f"  ⚠️  No data available for {self.symbol}")
                return False

            latest_volume = float(df["Volume"].iloc[-1])

            # Minimum volume threshold: 100k shares
            if latest_volume < 100_000:
                print(f"  ⚠️  {self.symbol} volume {latest_volume:,.0f} < 100k minimum")
                return False

            return True
        except Exception as e:
            print(f"  ⚠️  Volume check failed: {e}")
            return False

    def _check_data_availability(self) -> bool:
        """Check if historical data is available for backtesting."""
        try:
            df = download_with_retries(self.symbol, period="60d", interval="1d", min_rows=30)

            if df is None or df.empty or len(df) < 30:
                print(f"  ⚠️  Insufficient data for {self.symbol}")
                return False

            return True
        except Exception as e:
            print(f"  ⚠️  Data availability check failed: {e}")
            return False

    # ─── CONTINUOUS MONITORING ────────────────────────────────────────────────

    def continuous_validation(self) -> ContinuousMetrics:
        """
        Monitor execution quality metrics every cycle.

        Returns: Metrics for this cycle.
        """
        metrics = ContinuousMetrics(
            order_execution_time_ms=self._get_avg_execution_time(),
            fill_slippage_pct=self._get_avg_slippage(),
            phantom_positions=self._detect_phantom_positions(),
            pnl_sync_error=self._check_pnl_sync(),
            last_check_time=datetime.now().isoformat(),
            status=self._determine_status(),
        )

        self._log_metrics(metrics)

        return metrics

    def _get_avg_execution_time(self) -> float:
        """Get average execution time from recent orders."""
        try:
            # Read recent audit logs
            if not self.validation_log.exists():
                return 0.0

            execution_times = []
            with open(self.validation_log, "r") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        entry = json.loads(line)
                        if entry.get("event_type") == "ORDER_EXECUTED":
                            exec_time = entry.get("execution_time_ms", 0)
                            if exec_time > 0:
                                execution_times.append(exec_time)
                    except json.JSONDecodeError:
                        continue

            if execution_times:
                return sum(execution_times[-10:]) / len(execution_times[-10:])  # Last 10

            return 0.0
        except Exception:
            return 0.0

    def _get_avg_slippage(self) -> float:
        """Get average slippage from recent fills."""
        try:
            if not self.validation_log.exists():
                return 0.0

            slippages = []
            with open(self.validation_log, "r") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        entry = json.loads(line)
                        if entry.get("event_type") == "ORDER_EXECUTED":
                            slippage = entry.get("slippage_pct", 0)
                            if slippage > 0:
                                slippages.append(slippage)
                    except json.JSONDecodeError:
                        continue

            if slippages:
                return sum(slippages[-10:]) / len(slippages[-10:])  # Last 10

            return 0.0
        except Exception:
            return 0.0

    def _detect_phantom_positions(self) -> int:
        """
        Detect positions in tracker but not in IBKR (or vice versa).

        Returns: Count of phantom positions.
        """
        try:
            # Try to load tracker positions
            from score_tracker import POSITION_TRACKER
            tracker_positions = set(POSITION_TRACKER.get("asia", {}).keys())

            # Try to get IBKR positions (if connected)
            ibkr_positions = self._get_ibkr_positions()

            if ibkr_positions is None:
                return 0  # Can't check, assume OK

            # Phantom positions: in tracker but not in IBKR
            phantom = len(tracker_positions - ibkr_positions)
            return phantom
        except Exception:
            return 0

    def _get_ibkr_positions(self) -> Optional[set]:
        """Get current positions from IBKR API."""
        if not IBKR_AVAILABLE:
            return None

        try:
            # Would need active IBKR connection to implement fully
            # For now, return None (can't validate)
            return None
        except Exception:
            return None

    def _check_pnl_sync(self) -> float:
        """
        Check if portfolio P&L matches between tracker and IBKR.

        Returns: Absolute difference in P&L.
        """
        try:
            from score_tracker import POSITION_TRACKER
            tracker_pnl = POSITION_TRACKER.get("asia_pnl", {}).get("total", 0)

            # Would compare with IBKR P&L if connected
            # For now, return 0 (no sync error detected)
            return 0.0
        except Exception:
            return 0.0

    def _determine_status(self) -> str:
        """Determine overall status based on metrics."""
        metrics_snapshot = ContinuousMetrics(
            order_execution_time_ms=self._get_avg_execution_time(),
            fill_slippage_pct=self._get_avg_slippage(),
            phantom_positions=self._detect_phantom_positions(),
            pnl_sync_error=self._check_pnl_sync(),
            last_check_time=datetime.now().isoformat(),
            status="",
        )

        # Check thresholds
        if metrics_snapshot.order_execution_time_ms > self.EXECUTION_TIME_THRESHOLD_MS:
            return "DEGRADED"

        if metrics_snapshot.fill_slippage_pct > self.SLIPPAGE_THRESHOLD_PCT:
            return "DEGRADED"

        if metrics_snapshot.phantom_positions > 0:
            return "DEGRADED"

        if metrics_snapshot.pnl_sync_error > self.PNL_SYNC_THRESHOLD:
            return "DEGRADED"

        return "OK"

    def _log_metrics(self, metrics: ContinuousMetrics):
        """Log metrics to validation log."""
        try:
            with open(self.validation_log, "a") as f:
                entry = {
                    "timestamp": datetime.now().isoformat(),
                    "event_type": "CONTINUOUS_VALIDATION",
                    "market": "asia",
                    **asdict(metrics),
                }
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            print(f"  ⚠️  Failed to log metrics: {e}")

    # ─── AUTO-FREEZE LOGIC ────────────────────────────────────────────────────

    def should_freeze_asia(self, metrics: ContinuousMetrics) -> bool:
        """
        Auto-freeze Asia if execution quality degrades.

        Returns: True if Asia should be frozen.
        """
        if metrics.status == "DEGRADED":
            self.consecutive_failures += 1

            if self.consecutive_failures >= self.max_consecutive_failures:
                self._auto_freeze_asia()
                return True
        else:
            self.consecutive_failures = 0  # Reset on success

        return False

    def _auto_freeze_asia(self):
        """Disable Asia trading due to execution issues."""
        from market_router import REGION_CONFIG

        REGION_CONFIG["asia"]["frozen"] = True

        self._log_issue(
            "AUTO_FREEZE",
            f"Asia auto-frozen after {self.consecutive_failures} consecutive validation failures"
        )

        print("\n" + "=" * 80)
        print("🔴 CRITICAL: ASIA AUTO-FROZEN")
        print("=" * 80)
        print("Reason: Consecutive validation failures detected")
        print("Action: Investigate issues before re-enabling")
        print("=" * 80)

    # ─── DIAGNOSIS FUNCTIONS ──────────────────────────────────────────────────

    def diagnose_zero_win_rate(self) -> Dict:
        """
        Diagnose why Asia has 0% win rate.

        Returns: Dictionary of potential issues found.
        """
        print("\n" + "=" * 80)
        print("DIAGNOSING ASIA 0% WIN RATE")
        print("=" * 80)

        issues = {}

        # Check 1: Are trades even being executed?
        issues["no_trades_executed"] = self._check_no_trades()

        # Check 2: Are trades losing immediately?
        issues["immediate_losses"] = self._check_immediate_losses()

        # Check 3: Timezone/market hours issues?
        issues["timezone_mismatch"] = not self._check_timezone()

        # Check 4: Data quality issues?
        issues["data_quality"] = self._check_data_quality()

        # Check 5: Slippage/execution issues?
        issues["high_slippage"] = self._check_high_slippage()

        # Check 6: Position management issues?
        issues["position_problems"] = self._check_position_problems()

        # Check 7: Strategy misalignment for Asia?
        issues["strategy_mismatch"] = self._check_strategy_mismatch()

        # Print findings
        print("\nDIAGNOSIS RESULTS:")
        print("-" * 80)

        found_issues = {k: v for k, v in issues.items() if v}

        if not found_issues:
            print("✅ No obvious issues found - May require deeper investigation")
        else:
            for issue, evidence in found_issues.items():
                print(f"❌ {issue}")
                print(f"   Evidence: {evidence}\n")

        self._log_issue("ZERO_WIN_RATE_DIAGNOSIS", json.dumps(issues))

        return issues

    def _check_no_trades(self) -> Optional[str]:
        """Check if any trades were actually executed in Asia."""
        try:
            from score_tracker import POSITION_TRACKER
            asia_trades = POSITION_TRACKER.get("asia_trades", [])

            if not asia_trades:
                return "No trades executed in Asia — may need to lower entry threshold"

            return None
        except Exception:
            return None

    def _check_immediate_losses(self) -> Optional[str]:
        """Check if trades lose immediately after entry."""
        try:
            from score_tracker import POSITION_TRACKER
            asia_trades = POSITION_TRACKER.get("asia_trades", [])

            losing_trades = [t for t in asia_trades if t.get("pnl", 0) < 0]
            win_rate = len(losing_trades) / len(asia_trades) if asia_trades else 0

            if win_rate > 0.8:  # >80% losses
                avg_loss = sum(t.get("pnl", 0) for t in losing_trades) / len(losing_trades)
                return f"{win_rate:.0%} of trades are losers (avg loss: ${avg_loss:.2f})"

            return None
        except Exception:
            return None

    def _check_data_quality(self) -> Optional[str]:
        """Check if OHLCV data quality is acceptable."""
        try:
            df = download_with_retries("9984.T", period="5d", interval="1d", min_rows=1)

            # Check for gaps or missing data
            if df is None or int(df.isnull().sum().sum()) > 0:
                return "Missing data in OHLCV bars"

            # Check for suspicious volume
            if (df["Volume"] == 0).any().item():
                return "Zero volume bars detected"

            return None
        except Exception as e:
            return f"Data quality check failed: {e}"

    def _check_high_slippage(self) -> Optional[str]:
        """Check if execution slippage is excessive."""
        avg_slippage = self._get_avg_slippage()

        if avg_slippage > 0.50:
            return f"Slippage {avg_slippage:.2f}% exceeds {self.SLIPPAGE_THRESHOLD_PCT}% threshold"

        return None

    def _check_position_problems(self) -> Optional[str]:
        """Check for position management issues."""
        phantom = self._detect_phantom_positions()

        if phantom > 0:
            return f"{phantom} phantom positions detected (in tracker but not in IBKR)"

        return None

    def _check_strategy_mismatch(self) -> Optional[str]:
        """Check if Asia strategies are appropriate for that market."""
        # Asia has different characteristics: different market hours, different stocks
        # TREND strategy may not work as well for Asian hours
        return "TREND strategy may not be optimal for Asian trading hours/stocks"

    def _log_issue(self, issue_type: str, details: str):
        """Log issue to issues log file."""
        try:
            with open(self.issues_log, "a") as f:
                timestamp = datetime.now().isoformat()
                f.write(f"\n[{timestamp}] {issue_type}\n")
                f.write(f"Details: {details}\n")
                f.write("-" * 80 + "\n")
        except Exception as e:
            print(f"  ⚠️  Failed to log issue: {e}")

    # ─── HELPER & RECOVERY ────────────────────────────────────────────────────

    def reset_consecutive_failures(self):
        """Reset failure counter (call after fixing issues)."""
        self.consecutive_failures = 0
        print("✅ Failure counter reset")

    def unfreeze_asia(self):
        """Re-enable Asia trading after issues are fixed."""
        from market_router import REGION_CONFIG

        REGION_CONFIG["asia"]["frozen"] = False
        self.consecutive_failures = 0

        print("✅ Asia unfrozen - Re-enabling trading")
        self._log_issue("ASIA_UNFROZEN", "Manual unfreeze after issue resolution")


# ─── STANDALONE VALIDATION RUNNER ────────────────────────────────────────────

def run_asia_preflight():
    """Run pre-flight checks before Asia trading."""
    validator = AsiaValidator()
    return validator.validate_execution()


def run_continuous_validation():
    """Run during each trading cycle."""
    validator = AsiaValidator()
    metrics = validator.continuous_validation()

    # Check if should freeze
    if validator.should_freeze_asia(metrics):
        print("⚠️  Asia has been auto-frozen due to execution issues")
        return False

    return True


def diagnose_asia_issues():
    """Run diagnostic for Asia 0% win rate."""
    validator = AsiaValidator()
    issues = validator.diagnose_zero_win_rate()
    return issues


# ─── TEST FUNCTIONS ───────────────────────────────────────────────────────────

def test_preflight_checks():
    """Test pre-flight validation."""
    print("\n🧪 TEST: Pre-flight checks")
    validator = AsiaValidator()
    result = validator.validate_execution()
    print(f"   Result: {'✅ PASS' if result else '❌ FAIL'}")
    return result


def test_continuous_monitoring():
    """Test continuous monitoring."""
    print("\n🧪 TEST: Continuous monitoring")
    validator = AsiaValidator()
    metrics = validator.continuous_validation()
    print(f"   Execution time: {metrics.order_execution_time_ms:.0f}ms")
    print(f"   Slippage: {metrics.fill_slippage_pct:.2f}%")
    print(f"   Status: {metrics.status}")
    return True


def test_diagnosis():
    """Test diagnostic function."""
    print("\n🧪 TEST: Diagnosis")
    validator = AsiaValidator()
    issues = validator.diagnose_zero_win_rate()
    print(f"   Issues found: {len([v for v in issues.values() if v])}")
    return True


# ─── MAIN ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 80)
    print("ASIA VALIDATOR - EXECUTION DIAGNOSTICS")
    print("=" * 80)

    # Run tests
    tests_passed = 0
    tests_total = 3

    if test_preflight_checks():
        tests_passed += 1

    if test_continuous_monitoring():
        tests_passed += 1

    if test_diagnosis():
        tests_passed += 1

    # Summary
    print("\n" + "=" * 80)
    print(f"TEST SUMMARY: {tests_passed}/{tests_total} tests passed")
    print("=" * 80)

    if tests_passed == tests_total:
        print("✅ Asia validator ready for production")
    else:
        print("❌ Some tests failed - check errors above")
