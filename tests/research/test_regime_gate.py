"""Tests for the causal ADF/OU regime gate."""

import random
from decimal import Decimal

import pytest

from meanbb.data import Bar
from meanbb.indicators import calculate_bollinger
from meanbb.research import (
    MeanReversionConfig,
    RegimeGateReport,
    evaluate_regime_gate,
    regime_gate,
)
from meanbb.research.mean_reversion import MeanReversionAssessment
from meanbb.strategy import SignalAction
from meanbb.strategy.signals import evaluate_signal


def bar(epoch_seconds: int, close: str) -> Bar:
    price = Decimal(close)
    return Bar(
        symbol="1HZ75V",
        interval_ms=1_000,
        open_epoch_ms=epoch_seconds * 1_000,
        close_epoch_ms=(epoch_seconds + 1) * 1_000,
        open=price,
        high=price,
        low=price,
        close=price,
        tick_count=1,
        first_tick_epoch_ms=epoch_seconds * 1_000,
        last_tick_epoch_ms=epoch_seconds * 1_000,
        gap_before_bars=0,
    )


def walk_bars(count: int, seed: int = 7) -> list[Bar]:
    generator = random.Random(seed)
    price = Decimal("3000")
    bars: list[Bar] = []
    for index in range(count):
        price += Decimal(str(round(generator.gauss(0, 0.4), 2)))
        bars.append(bar(index, str(price)))
    return bars


def assessment(eligible: bool, *reasons: str) -> MeanReversionAssessment:
    return MeanReversionAssessment(
        eligible=eligible,
        reasons=reasons,
        observations=1,
        adf_statistic=None,
        adf_p_value=None,
        adf_used_lag=None,
        ar1_coefficient=None,
        half_life_seconds=None,
    )


def test_candidates_match_band_crossings() -> None:
    bars = walk_bars(600)
    report = evaluate_regime_gate(
        bars, config=MeanReversionConfig(window_size=200, adf_max_lag=3)
    )

    closes = [item.close for item in bars]
    expected: list[int] = []
    previous: Decimal | None = None
    threshold = Decimal("2")
    for index in range(len(bars)):
        bands = calculate_bollinger(closes[: index + 1], period=20)
        current = bands.z_score if bands is not None else None
        if (
            current is not None
            and previous is not None
            and (
                (previous > -threshold and current <= -threshold)
                or (previous < threshold and current >= threshold)
            )
        ):
            expected.append(index)
        previous = current

    assert list(report.candidate_bars) == expected


def test_candidates_match_signal_entry_actions() -> None:
    bars = walk_bars(400)
    report = evaluate_regime_gate(
        bars, config=MeanReversionConfig(window_size=200, adf_max_lag=3)
    )

    closes = [item.close for item in bars]
    entries: list[int] = []
    for index, item in enumerate(bars):
        bands = calculate_bollinger(closes[: index + 1], period=20)
        previous = calculate_bollinger(closes[:index], period=20)
        if bands is None or bands.z_score is None:
            continue
        signal = evaluate_signal(
            bar_close_epoch_ms=item.close_epoch_ms,
            bar_is_closed=True,
            previous_z_score=previous.z_score if previous is not None else None,
            current_z_score=bands.z_score,
            current_close=item.close,
            current_mean=bands.mean,
            regime_eligible=True,
            data_quality_healthy=True,
            enabled=True,
        )
        if signal.action in (SignalAction.ENTER_LONG, SignalAction.ENTER_SHORT):
            entries.append(index)

    assert list(report.candidate_bars) == entries


def test_flags_align_and_block_non_candidates() -> None:
    report = evaluate_regime_gate(walk_bars(300))

    assert isinstance(report, RegimeGateReport)
    assert len(report.flags) == 300
    assert set(report.candidate_bars) <= set(range(300))
    assert all(
        report.flags[index] is False
        for index in range(300)
        if index not in report.candidate_bars
    )
    assert set(report.eligible_bars) == {
        index for index, flag in enumerate(report.flags) if flag
    }


def test_constant_prices_have_no_candidate_crossings() -> None:
    bars = [bar(index, "3000") for index in range(80)]

    report = evaluate_regime_gate(bars)

    assert report.candidate_bars == ()
    assert report.eligible_bars == ()
    assert report.blocked_reason_counts == ()


def test_ineligible_candidates_are_blocked_and_counted(monkeypatch) -> None:
    monkeypatch.setattr(
        regime_gate,
        "assess_mean_reversion",
        lambda closes, config: assessment(False, "adf_unit_root_not_rejected"),
    )

    report = evaluate_regime_gate(
        walk_bars(400),
        config=MeanReversionConfig(window_size=200, adf_max_lag=3),
    )

    assert report.candidate_bars
    assert report.eligible_bars == ()
    assert report.flags.count(True) == 0
    assert dict(report.blocked_reason_counts)["adf_unit_root_not_rejected"] == len(
        report.candidate_bars
    )


def test_eligible_candidates_pass_the_gate(monkeypatch) -> None:
    monkeypatch.setattr(
        regime_gate,
        "assess_mean_reversion",
        lambda closes, config: assessment(True),
    )

    report = evaluate_regime_gate(
        walk_bars(400),
        config=MeanReversionConfig(window_size=200, adf_max_lag=3),
    )

    assert report.candidate_bars
    assert list(report.eligible_bars) == list(report.candidate_bars)
    assert all(report.flags[index] for index in report.candidate_bars)


def test_rejects_invalid_threshold_and_config() -> None:
    with pytest.raises(ValueError, match="entry_z_score"):
        evaluate_regime_gate(walk_bars(30), entry_z_score=Decimal("0"))
    with pytest.raises(ValueError, match="config"):
        evaluate_regime_gate(walk_bars(30), config=object())  # type: ignore[arg-type]
