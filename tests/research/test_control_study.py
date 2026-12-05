from decimal import Decimal

import pytest

from meanbb.backtest import BacktestConfig
from meanbb.data import Bar
from meanbb.research import (
    MeanReversionConfig,
    evaluate_regime_gate,
    run_control_study,
    shuffle_returns,
    simulate_ou_bars,
    simulate_random_walk_bars,
)


def _returns(bars: tuple[Bar, ...]) -> list[Decimal]:
    return [
        current.close / previous.close
        for previous, current in zip(bars, bars[1:], strict=False)
    ]


def flat_bars(count: int) -> tuple[Bar, ...]:
    return tuple(
        Bar(
            symbol="TEST",
            interval_ms=1_000,
            open_epoch_ms=index * 1_000,
            close_epoch_ms=(index + 1) * 1_000,
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            tick_count=1,
            first_tick_epoch_ms=index * 1_000,
            last_tick_epoch_ms=index * 1_000,
            gap_before_bars=0,
        )
        for index in range(count)
    )


def test_ou_controls_are_deterministic_and_meet_the_gate_contract() -> None:
    kwargs = {
        "count": 2_000,
        "half_life_seconds": Decimal("30"),
        "start_price": Decimal("3000"),
        "stationary_std_points": Decimal("2"),
        "seed": 7,
    }
    bars = simulate_ou_bars(**kwargs)

    assert bars == simulate_ou_bars(**kwargs)
    assert len(bars) == 2_000
    assert all(bar.is_closed and bar.gap_before_bars == 0 for bar in bars)
    gate = evaluate_regime_gate(
        bars,
        config=MeanReversionConfig(window_size=1_000),
        entry_z_score=Decimal("1.5"),
    )

    assert gate.candidate_bars
    assert set(gate.eligible_bars) <= set(gate.candidate_bars)
    assert all(gate.flags[index] for index in gate.eligible_bars)
    assert len(gate.flags) == len(bars)


def test_shuffled_returns_preserve_marginals_and_time_grid() -> None:
    source = simulate_random_walk_bars(
        count=300,
        start_price=Decimal("3000"),
        step_std_points=Decimal("1"),
        seed=11,
    )
    shuffled = shuffle_returns(source, seed=5)

    assert shuffled == shuffle_returns(source, seed=5)
    assert [bar.close_epoch_ms for bar in shuffled] == [
        bar.close_epoch_ms for bar in source
    ]
    assert [bar.close for bar in shuffled] != [bar.close for bar in source]
    assert all(bar.is_closed and bar.close > 0 for bar in shuffled)
    for expected, actual in zip(
        sorted(_returns(source)),
        sorted(_returns(shuffled)),
        strict=True,
    ):
        assert abs(actual - expected) <= abs(expected) * Decimal("1e-20")


def test_control_study_reports_synthetic_and_shuffled_arms() -> None:
    bars = simulate_ou_bars(
        count=1_500,
        half_life_seconds=Decimal("30"),
        start_price=Decimal("3000"),
        stationary_std_points=Decimal("2"),
        seed=3,
    )
    config = BacktestConfig(bollinger_period=20, entry_z_score=Decimal("1.5"))
    gate_config = MeanReversionConfig(window_size=500)

    study = run_control_study(
        bars,
        config=config,
        gate_config=gate_config,
        shuffles=2,
        seed=9,
    )

    assert study == run_control_study(
        bars,
        config=config,
        gate_config=gate_config,
        shuffles=2,
        seed=9,
    )
    assert [arm.name for arm in study.arms] == [
        "observed",
        "ou_half_life_30s",
        "ou_half_life_120s",
        "random_walk",
    ]
    for arm in study.arms:
        assert arm.eligible_entry_bars <= arm.candidate_entry_bars
        assert arm.candidate_entry_bars >= 1
    assert study.shuffle_null.shuffle_count == 2
    assert study.observed_expectancy_percentile is not None
    assert 0 <= study.observed_expectancy_percentile <= 1


def test_ungated_control_study_trades_when_the_gate_blocks_every_crossing() -> None:
    bars = simulate_ou_bars(
        count=1_200,
        half_life_seconds=Decimal("30"),
        start_price=Decimal("3000"),
        stationary_std_points=Decimal("2"),
        seed=3,
    )
    config = BacktestConfig(bollinger_period=20, entry_z_score=Decimal("1.5"))
    blocking_gate = MeanReversionConfig(
        window_size=400,
        minimum_half_life_seconds=Decimal("1000000"),
        maximum_half_life_seconds=Decimal("2000000"),
    )

    gated = run_control_study(
        bars, config=config, gate_config=blocking_gate, shuffles=2, seed=9
    )
    ungated = run_control_study(
        bars,
        config=config,
        gate_config=blocking_gate,
        gate_enabled=False,
        shuffles=2,
        seed=9,
    )

    assert gated.gate_enabled is True
    assert gated.arms[0].candidate_entry_bars > 0
    assert gated.arms[0].eligible_entry_bars == 0
    assert gated.arms[0].trade_count == 0
    assert gated.observed_expectancy_percentile is None

    assert ungated.gate_enabled is False
    assert ungated.arms[0].candidate_entry_bars == gated.arms[0].candidate_entry_bars
    assert ungated.arms[0].eligible_entry_bars == 0
    assert ungated.arms[0].trade_count > 0
    assert ungated.arms[0].expectancy_points is not None
    assert ungated.observed_expectancy_percentile is not None
    assert 0 <= ungated.observed_expectancy_percentile <= 1


def test_control_study_rejects_a_series_without_variation() -> None:
    with pytest.raises(ValueError, match="variation"):
        run_control_study(flat_bars(40), shuffles=1)


def test_control_study_rejects_non_closed_bars() -> None:
    bars = list(flat_bars(5))
    object.__setattr__(bars[0], "is_closed", False)

    with pytest.raises(ValueError, match="closed"):
        run_control_study(bars, shuffles=1)
