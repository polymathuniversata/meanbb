from decimal import Decimal

import pytest

from meanbb.risk import RiskGuard, RiskInputs, RiskLimits, RiskResetError


def inputs(**overrides: object) -> RiskInputs:
    values: dict[str, object] = {
        "account_equity": Decimal("10000"),
        "day_start_equity": Decimal("10000"),
        "peak_equity": Decimal("10000"),
        "open_risk_amount": Decimal("0"),
        "proposed_risk_amount": Decimal("25"),
        "consecutive_losses": 0,
        "tick_age_ms": 100,
        "spread_points": Decimal("1"),
        "data_quality_healthy": True,
        "broker_state_known": True,
        "api_connected": True,
        "symbol_matches": True,
    }
    values.update(overrides)
    return RiskInputs(**values)  # type: ignore[arg-type]


def guard(limits: RiskLimits | None = None) -> RiskGuard:
    return RiskGuard(limits or RiskLimits(max_spread_points=Decimal("3")))


def test_approves_within_fixed_fractional_and_exposure_budget() -> None:
    risk_guard = guard()
    decision = risk_guard.evaluate(inputs())

    assert decision.approved
    assert decision.reasons == ()
    assert decision.allowed_risk_amount == Decimal("25.0000")
    assert not risk_guard.paused


def test_remaining_exposure_and_drawdown_headroom_cap_risk() -> None:
    limits = RiskLimits(
        risk_per_trade_fraction=Decimal("0.01"),
        max_open_exposure_fraction=Decimal("0.02"),
        max_daily_loss_fraction=Decimal("0.03"),
        max_drawdown_fraction=Decimal("0.05"),
        max_spread_points=Decimal("3"),
    )
    risk_guard = guard(limits)
    decision = risk_guard.evaluate(
        inputs(
            account_equity=Decimal("9800"),
            day_start_equity=Decimal("9900"),
            peak_equity=Decimal("10000"),
            open_risk_amount=Decimal("150"),
            proposed_risk_amount=Decimal("40"),
        )
    )

    assert decision.allowed_risk_amount == Decimal("46.00")
    assert decision.approved


def test_open_risk_consumes_daily_loss_and_drawdown_headroom() -> None:
    limits = RiskLimits(
        risk_per_trade_fraction=Decimal("0.01"),
        max_open_exposure_fraction=Decimal("0.05"),
        max_daily_loss_fraction=Decimal("0.01"),
        max_drawdown_fraction=Decimal("0.05"),
        max_spread_points=Decimal("3"),
    )
    decision = guard(limits).evaluate(
        inputs(
            open_risk_amount=Decimal("80"),
            proposed_risk_amount=Decimal("20"),
        )
    )

    assert decision.allowed_risk_amount == Decimal("20.00")
    assert decision.approved


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"api_connected": False}, "api_disconnected"),
        ({"data_quality_healthy": False}, "data_quality_unhealthy"),
        ({"broker_state_known": False}, "broker_state_unknown"),
        ({"symbol_matches": False}, "symbol_mismatch"),
        ({"tick_age_ms": None}, "tick_age_unknown"),
        ({"tick_age_ms": 5_001}, "stale_tick_stream"),
        ({"spread_points": None}, "spread_unknown"),
        ({"spread_points": Decimal("4")}, "spread_limit_exceeded"),
        ({"consecutive_losses": 5}, "consecutive_loss_limit"),
        (
            {"account_equity": Decimal("9899"), "day_start_equity": Decimal("10000")},
            "daily_loss_limit",
        ),
        (
            {"account_equity": Decimal("9499"), "peak_equity": Decimal("10000")},
            "max_drawdown_limit",
        ),
        ({"proposed_risk_amount": Decimal("26")}, "proposed_risk_exceeds_budget"),
    ],
)
def test_blocks_and_latches_every_risk_breach(
    overrides: dict[str, object], reason: str
) -> None:
    risk_guard = guard()
    decision = risk_guard.evaluate(inputs(**overrides))

    assert not decision.approved
    assert reason in decision.reasons
    assert risk_guard.paused
    assert reason in risk_guard.pause_reasons


def test_latched_pause_remains_until_explicit_successful_reset() -> None:
    risk_guard = guard()
    risk_guard.evaluate(inputs(api_connected=False))

    recovered = risk_guard.evaluate(inputs())
    assert not recovered.approved
    assert "risk_pause_latched" in recovered.reasons

    with pytest.raises(RiskResetError):
        risk_guard.reset(
            operator_acknowledged=True,
            broker_reconciled=False,
            data_quality_healthy=True,
        )
    with pytest.raises(RiskResetError):
        risk_guard.reset(
            operator_acknowledged=1,  # type: ignore[arg-type]
            broker_reconciled=True,
            data_quality_healthy=True,
        )
    assert risk_guard.paused

    risk_guard.reset(
        operator_acknowledged=True,
        broker_reconciled=True,
        data_quality_healthy=True,
    )
    assert not risk_guard.paused
    assert risk_guard.evaluate(inputs()).approved


def test_latched_reasons_accumulate_across_failures() -> None:
    risk_guard = guard()
    risk_guard.evaluate(inputs(api_connected=False))
    risk_guard.evaluate(inputs(symbol_matches=False))

    assert set(risk_guard.pause_reasons) == {"api_disconnected", "symbol_mismatch"}


def test_missing_spread_threshold_blocks_until_configured() -> None:
    risk_guard = RiskGuard()
    decision = risk_guard.evaluate(inputs())

    assert not decision.approved
    assert "spread_limit_unconfigured" in decision.reasons
    assert risk_guard.paused


def test_limits_reject_invalid_values() -> None:
    with pytest.raises(ValueError):
        RiskLimits(risk_per_trade_fraction=Decimal("0"))
    with pytest.raises(ValueError):
        RiskLimits(max_consecutive_losses=True)
    with pytest.raises(ValueError):
        RiskLimits(max_spread_points=Decimal("NaN"))


def test_inputs_reject_invalid_risk_or_flag_values() -> None:
    with pytest.raises(ValueError):
        inputs(account_equity=Decimal("NaN"))
    with pytest.raises(ValueError):
        inputs(open_risk_amount=Decimal("-1"))
    with pytest.raises(ValueError):
        inputs(proposed_risk_amount=Decimal("0"))
    with pytest.raises(ValueError):
        inputs(account_equity=Decimal("10001"), peak_equity=Decimal("10000"))
    with pytest.raises(ValueError):
        inputs(data_quality_healthy=1)
