#!/usr/bin/env python3
"""
test_decision_engine.py — Demo & test of deterministic decision rules.

Escenarios de prueba:
  1. Strong LONG signal (score=95) + no position + capital available → BUY
  2. Strong SHORT signal (score=-85) + open position → SELL
  3. Weak signal (score=40) → HOLD
  4. Overbought protection → SELL to lock gains
  5. Position limit exceeded → HOLD
  6. Insufficient cash → HOLD
  7. Strategy-specific thresholds (TREND=78, MEAN_REVERSION=75, GAP=70)
  8. Backward compatibility (strategy_type=None → TREND)
"""
from decision_engine import apply_deterministic_rules, STRATEGY_CONFIGS
from scoring import calculate_signal_score


def test_scenario(name: str, score_result: dict, **kwargs):
    """Helper: print test result."""
    print(f"\n{'='*70}")
    print(f"🧪 {name}")
    print(f"{'='*70}")

    decision = apply_deterministic_rules(score_result=score_result, **kwargs)

    print(f"Score:      {score_result['total']}")
    print(f"Direction:  {score_result['direction']}")
    print(f"Action:     {decision['action']}")
    print(f"Confidence: {decision['confidence']:.0%}")
    print(f"Reason:     {decision['reason']}")
    print(f"Rule:       {decision['rule_applied']}")

    return decision


def main():
    print("\n" + "="*70)
    print("DECISION ENGINE TEST SUITE")
    print("="*70)

    # ── Scenario 1: Strong LONG signal ────────────────────────────────────────
    score_long = {
        "total": 95,
        "direction": "LONG",
        "breakdown": {
            "trend": 20,
            "momentum": 20,
            "volatility": 15,
            "breakout": 25,
            "volume": 10,
            "clarity": 5,
            "adx": 0,
        }
    }

    test_scenario(
        "Scenario 1: Strong LONG (score=95) + No Position + Capital Available",
        score_result=score_long,
        symbol="AAPL",
        market="usa",
        portfolio={
            "cash": 50000,
            "open_positions": 0,
            "positions_value": 0,
            "daily_pnl_pct": 0.0,
        },
        regime="BULL",
        has_open_position=False,
    )
    # Expected: BUY with ~0.93 confidence

    # ── Scenario 2: Strong SHORT signal with open position ────────────────────
    score_short = {
        "total": -85,
        "direction": "SHORT",
        "breakdown": {
            "trend": -20,
            "momentum": -20,
            "volatility": -15,
            "breakout": -25,
            "volume": -10,
            "clarity": -10,
            "adx": 0,
        }
    }

    test_scenario(
        "Scenario 2: Strong SHORT (score=-85) + Open Position",
        score_result=score_short,
        symbol="AAPL",
        market="usa",
        portfolio={
            "cash": 30000,
            "open_positions": 1,
            "positions_value": 20000,
            "daily_pnl_pct": 0.05,  # up 5%
        },
        regime="BEAR",
        has_open_position=True,
    )
    # Expected: SELL with confidence based on score distance from threshold

    # ── Scenario 3: Weak signal (neutral zone) ────────────────────────────────
    score_neutral = {
        "total": 30,
        "direction": "NEUTRAL",
        "breakdown": {
            "trend": 5,
            "momentum": 5,
            "volatility": 0,
            "breakout": 10,
            "volume": 5,
            "clarity": 5,
            "adx": 0,
        }
    }

    test_scenario(
        "Scenario 3: Weak Signal (score=30 in NEUTRAL zone)",
        score_result=score_neutral,
        symbol="MSFT",
        market="usa",
        portfolio={
            "cash": 50000,
            "open_positions": 0,
            "positions_value": 0,
            "daily_pnl_pct": 0.0,
        },
        regime="NEUTRAL",
        has_open_position=False,
    )
    # Expected: HOLD (score < threshold)

    # ── Scenario 4: Overbought protection ─────────────────────────────────────
    score_overbought = {
        "total": 85,
        "direction": "LONG",
        "breakdown": {
            "trend": 20,
            "momentum": 20,  # High momentum = RSI overbought
            "volatility": 10,
            "breakout": 20,
            "volume": 10,
            "clarity": 5,
            "adx": 0,
        }
    }

    test_scenario(
        "Scenario 4: Overbought Protection (RSI extremes with position)",
        score_result=score_overbought,
        symbol="TSLA",
        market="usa",
        portfolio={
            "cash": 40000,
            "open_positions": 1,
            "positions_value": 10000,
            "daily_pnl_pct": 0.08,  # up 8%
        },
        regime="STRONG_BULL",
        has_open_position=True,
    )
    # Expected: SELL with OVERBOUGHT_PROTECTION reason

    # ── Scenario 5: Position limit exceeded ───────────────────────────────────
    test_scenario(
        "Scenario 5: Max Positions Reached (3/3 open)",
        score_result=score_long,
        symbol="NVDA",
        market="usa",
        portfolio={
            "cash": 10000,
            "open_positions": 3,  # max = 3
            "positions_value": 40000,
            "daily_pnl_pct": 0.0,
        },
        regime="BULL",
        has_open_position=False,
    )
    # Expected: HOLD (MAX_POSITIONS_LIMIT)

    # ── Scenario 6: Insufficient cash ─────────────────────────────────────────
    test_scenario(
        "Scenario 6: Minimum Cash Threshold (5% < 10% required)",
        score_result=score_long,
        symbol="AMD",
        market="usa",
        portfolio={
            "cash": 2500,
            "open_positions": 2,
            "positions_value": 47500,
            "daily_pnl_pct": 0.0,
        },
        regime="BULL",
        has_open_position=False,
    )
    # Expected: HOLD (MIN_CASH_REQUIRED)

    # ── Scenario 7: Daily loss limit ──────────────────────────────────────────
    test_scenario(
        "Scenario 7: Daily Loss Limit Exceeded (-12% < -10% threshold)",
        score_result=score_long,
        symbol="META",
        market="usa",
        portfolio={
            "cash": 50000,
            "open_positions": 0,
            "positions_value": 0,
            "daily_pnl_pct": -0.12,  # down 12%
        },
        regime="BULL",
        has_open_position=False,
    )
    # Expected: HOLD (DAILY_LOSS_LIMIT)

    # ── Scenario 8: Moderate signal with low confidence ──────────────────────
    score_moderate = {
        "total": 75,
        "direction": "LONG",
        "breakdown": {
            "trend": 15,
            "momentum": 10,
            "volatility": 8,
            "breakout": 15,
            "volume": 8,
            "clarity": 4,
            "adx": 0,
        }
    }

    test_scenario(
        "Scenario 8: Moderate Signal (score=75, confidence at threshold)",
        score_result=score_moderate,
        symbol="GOOGL",
        market="usa",
        portfolio={
            "cash": 50000,
            "open_positions": 1,
            "positions_value": 50000,
            "daily_pnl_pct": 0.0,
        },
        regime="BULL",
        has_open_position=False,
    )
    # Expected: BUY with ~0.68 confidence (at minimum threshold)

    print("\n" + "="*70)
    print("✅ ALL TEST SCENARIOS COMPLETED")
    print("="*70)
    print("\nKey learnings:")
    print("  • Deterministic rules are transparent and testable")
    print("  • Score → Action mapping is explicit")
    print("  • Confidence automatically scaled from score distance")
    print("  • All rejection reasons are audit-logged")
    print()


def run_strategy_tests():
    """Test strategy-specific configurations."""
    print("\n" + "="*70)
    print("STRATEGY-SPECIFIC TESTS")
    print("="*70)

    portfolio_base = {
        "cash": 50000,
        "open_positions": 0,
        "positions_value": 0,
        "daily_pnl_pct": 0.0,
    }

    # Test 1: TREND strategy (threshold=78)
    print("\n✓ Test 1: TREND strategy (threshold=78)")
    score_78 = {"total": 78, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_78,
        symbol="AAPL",
        market="usa",
        portfolio=portfolio_base,
        regime="BULL",
        has_open_position=False,
        strategy_type="TREND",
    )
    assert result["action"] == "BUY", f"Expected BUY, got {result['action']}"
    assert result["strategy_used"] == "TREND"
    assert result["sl_multiplier"] == 1.5
    assert result["tp_multiplier"] == 3.0
    assert result["position_size_max"] == 0.20
    print(f"  ✅ Score=78 → {result['action']} (threshold met)")

    score_77 = {"total": 77, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_77,
        symbol="AAPL",
        market="usa",
        portfolio=portfolio_base,
        regime="BULL",
        has_open_position=False,
        strategy_type="TREND",
    )
    assert result["action"] == "HOLD", f"Expected HOLD, got {result['action']}"
    print(f"  ✅ Score=77 → {result['action']} (below threshold)")

    # Test 2: MEAN_REVERSION strategy (threshold=75)
    print("\n✓ Test 2: MEAN_REVERSION strategy (threshold=75)")
    score_75 = {"total": 75, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_75,
        symbol="MSFT",
        market="usa",
        portfolio=portfolio_base,
        regime="NEUTRAL",
        has_open_position=False,
        strategy_type="MEAN_REVERSION",
    )
    assert result["action"] == "BUY"
    assert result["strategy_used"] == "MEAN_REVERSION"
    assert result["sl_multiplier"] == 1.0
    assert result["tp_multiplier"] == 2.0
    assert result["position_size_max"] == 0.15
    print(f"  ✅ Score=75 → {result['action']} (threshold met)")

    score_74 = {"total": 74, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_74,
        symbol="MSFT",
        market="usa",
        portfolio=portfolio_base,
        regime="NEUTRAL",
        has_open_position=False,
        strategy_type="MEAN_REVERSION",
    )
    assert result["action"] == "HOLD"
    print(f"  ✅ Score=74 → {result['action']} (below threshold)")

    # Test 3: GAP strategy (threshold=70)
    print("\n✓ Test 3: GAP strategy (threshold=70)")
    score_70 = {"total": 70, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_70,
        symbol="TSLA",
        market="usa",
        portfolio=portfolio_base,
        regime="STRONG_BULL",
        has_open_position=False,
        strategy_type="GAP",
    )
    assert result["action"] == "BUY"
    assert result["strategy_used"] == "GAP"
    assert result["sl_multiplier"] == 1.0
    assert result["tp_multiplier"] == 1.5
    assert result["position_size_max"] == 0.15
    print(f"  ✅ Score=70 → {result['action']} (threshold met)")

    score_69 = {"total": 69, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_69,
        symbol="TSLA",
        market="usa",
        portfolio=portfolio_base,
        regime="STRONG_BULL",
        has_open_position=False,
        strategy_type="GAP",
    )
    assert result["action"] == "HOLD"
    print(f"  ✅ Score=69 → {result['action']} (below threshold)")

    # Test 4: Backward compatibility (strategy_type=None → TREND)
    print("\n✓ Test 4: Backward compatibility (strategy_type=None)")
    score_78_compat = {"total": 78, "direction": "LONG", "breakdown": {"momentum": 10}}
    result = apply_deterministic_rules(
        score_result=score_78_compat,
        symbol="NVDA",
        market="usa",
        portfolio=portfolio_base,
        regime="BULL",
        has_open_position=False,
        strategy_type=None,  # No strategy specified
    )
    assert result["action"] == "BUY"
    assert result["strategy_used"] == "TREND"  # Should default to TREND
    assert result["sl_multiplier"] == 1.5
    assert result["tp_multiplier"] == 3.0
    assert result["position_size_max"] == 0.20
    print(f"  ✅ strategy_type=None defaults to TREND")

    # Test 5: Position sizing max values
    print("\n✓ Test 5: Position sizing max per strategy")
    assert STRATEGY_CONFIGS["TREND"].position_size_max == 0.20
    assert STRATEGY_CONFIGS["MEAN_REVERSION"].position_size_max == 0.15
    assert STRATEGY_CONFIGS["GAP"].position_size_max == 0.15
    assert STRATEGY_CONFIGS[None].position_size_max == 0.20  # Default = TREND
    print(f"  ✅ TREND: 20%, MEAN_REVERSION: 15%, GAP: 15%")

    # Test 6: SL/TP multipliers
    print("\n✓ Test 6: SL/TP multipliers per strategy")
    assert STRATEGY_CONFIGS["TREND"].sl_multiplier == 1.5
    assert STRATEGY_CONFIGS["TREND"].tp_multiplier == 3.0
    assert STRATEGY_CONFIGS["MEAN_REVERSION"].sl_multiplier == 1.0
    assert STRATEGY_CONFIGS["MEAN_REVERSION"].tp_multiplier == 2.0
    assert STRATEGY_CONFIGS["GAP"].sl_multiplier == 1.0
    assert STRATEGY_CONFIGS["GAP"].tp_multiplier == 1.5
    print(f"  ✅ All multipliers correct")

    print("\n" + "="*70)
    print("✅ ALL STRATEGY TESTS PASSED")
    print("="*70)


if __name__ == "__main__":
    main()
    run_strategy_tests()
