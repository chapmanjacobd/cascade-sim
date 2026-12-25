from __future__ import annotations

import pytest

from cascade_sim.model import (
    Network,
    Node,
    Scenario,
    SimState,
    evaluate,
    initial_state,
    run_hour,
    simulate,
)
from cascade_sim.policies import DependencyGreedy, LargestServiceFirst, RolloutPolicy


def _scenario(
    nodes: tuple[Node, ...],
    *,
    damage: frozenset[str] = frozenset(),
    fuel: int = 100,
    crews: int = 1,
    horizon: int = 6,
) -> Scenario:
    return Scenario(
        name="test",
        description="test scenario",
        nodes=nodes,
        initial_damage=damage,
        initial_fuel_stock=fuel,
        crews=crews,
        horizon_hours=horizon,
    )


def test_backup_lasts_exactly_backup_hours() -> None:
    net = Network(
        _scenario(
            (
                Node("grid", "Grid", "bulk_grid"),
                Node("sub", "Substation", "substation", requires={"power": ("grid",)}),
                Node(
                    "hosp",
                    "Hospital",
                    "hospital",
                    requires={"power": ("sub",)},
                    service_value=100,
                    backup_hours=3,
                ),
            ),
            damage=frozenset({"sub"}),
            horizon=6,
        )
    )

    result = simulate(net, None)

    # spec: backup_hours=3 keeps the hospital up for hours 0, 1, and 2.
    assert [s.evaluation.operational[2] for s in result.snapshots] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]
    assert [s.backup_remaining[2] for s in result.snapshots] == [3, 2, 1, 0, 0, 0]
    assert result.total_served == 300.0


def test_repair_restores_supply_before_backup_expires() -> None:
    net = Network(
        _scenario(
            (
                Node("grid", "Grid", "bulk_grid"),
                Node(
                    "sub",
                    "Substation",
                    "substation",
                    requires={"power": ("grid",)},
                    repair_hours=1,
                ),
                Node(
                    "hosp",
                    "Hospital",
                    "hospital",
                    requires={"power": ("sub",)},
                    service_value=100,
                    backup_hours=2,
                ),
            ),
            damage=frozenset({"sub"}),
            horizon=4,
        )
    )
    policy = LargestServiceFirst()

    result = simulate(net, policy)

    assert [s.evaluation.operational[2] for s in result.snapshots] == [True, True, True, True]
    assert [s.evaluation.on_backup[2] for s in result.snapshots] == [True, False, False, False]
    assert result.total_served == 400.0


@pytest.mark.parametrize(
    ("fuel", "expected_repaired", "expected_served", "expected_starved"),
    [
        # One fuel unit advances the 2h repair once, then crews starve because
        # the gas station needs the substation's power before it can pump.
        (1, False, 0.0, 3),
        # Two fuel units finish the substation by the end of hour 1; power and
        # the gas station come online at hour 2, giving 15 points in hours 2-3.
        (2, True, 30.0, 0),
    ],
)
def test_fuel_shortage_can_stall_repairs(
    fuel: int,
    expected_repaired: bool,
    expected_served: float,
    expected_starved: int,
) -> None:
    net = Network(
        _scenario(
            (
                Node("grid", "Grid", "bulk_grid"),
                Node(
                    "sub",
                    "Substation",
                    "substation",
                    requires={"power": ("grid",)},
                    service_value=10,
                    repair_hours=2,
                ),
                Node(
                    "gas",
                    "Gas station",
                    "gas_station",
                    requires={"power": ("sub",)},
                    service_value=5,
                    fuel_output=2,
                ),
            ),
            damage=frozenset({"sub"}),
            fuel=fuel,
            horizon=4,
        )
    )

    result = simulate(net, LargestServiceFirst())

    assert (not result.snapshots[-1].damaged[1]) is expected_repaired
    assert result.total_served == expected_served
    assert sum(s.fuel_starved_crews for s in result.snapshots) == expected_starved
    assert [s.evaluation.served_value for s in result.snapshots] == (
        [0.0, 0.0, 0.0, 0.0] if not expected_repaired else [0.0, 0.0, 15.0, 15.0]
    )


def test_dependency_greedy_beats_largest_service_first() -> None:
    net = Network(
        _scenario(
            (
                Node("grid", "Grid", "bulk_grid"),
                Node(
                    "x",
                    "Direct load",
                    "load",
                    requires={"power": ("grid",)},
                    service_value=10,
                    repair_hours=1,
                ),
                Node(
                    "b",
                    "Prerequisite",
                    "substation",
                    requires={"power": ("grid",)},
                    repair_hours=1,
                ),
                Node(
                    "c",
                    "Dependent load",
                    "load",
                    requires={"power": ("b",)},
                    service_value=100,
                ),
            ),
            damage=frozenset({"x", "b"}),
            horizon=3,
        )
    )

    largest = simulate(net, LargestServiceFirst())
    greedy = simulate(net, DependencyGreedy())

    # Hand-worked: largest repairs x then b => 0 + 10 + 110 = 120.
    assert largest.total_served == 120.0
    # Dependencies repair b then x => 0 + 100 + 110 = 210.
    assert greedy.total_served == 210.0


def test_rollout_anticipates_backup_expiry() -> None:
    net = Network(
        _scenario(
            (
                Node("grid", "Grid", "bulk_grid"),
                Node(
                    "x",
                    "Direct load",
                    "load",
                    requires={"power": ("grid",)},
                    service_value=30,
                    repair_hours=1,
                ),
                Node(
                    "y",
                    "Hospital feeder",
                    "substation",
                    requires={"power": ("grid",)},
                    repair_hours=3,
                ),
                Node(
                    "hosp",
                    "Hospital",
                    "hospital",
                    requires={"power": ("y",)},
                    service_value=100,
                    backup_hours=2,
                ),
            ),
            damage=frozenset({"x", "y"}),
            horizon=4,
        )
    )

    greedy = simulate(net, DependencyGreedy())
    rollout = simulate(net, RolloutPolicy(DependencyGreedy()))

    # Hand-worked: greedy chases the immediate 30-point load, so the hospital
    # drops at hours 2-3 and total service is 100 + 130 + 30 + 30 = 290.
    assert greedy.total_served == 290.0
    # Rollout repairs the feeder first, losing the hospital only at hour 2:
    # 100 + 100 + 0 + 100 = 300.
    assert rollout.total_served == 300.0
    assert [s.evaluation.operational[3] for s in rollout.snapshots] == [
        True,
        True,
        False,
        True,
    ]


def test_run_hour_completes_repair_at_end_of_hour() -> None:
    net = Network(
        _scenario(
            (
                Node("grid", "Grid", "bulk_grid"),
                Node(
                    "sub",
                    "Substation",
                    "substation",
                    requires={"power": ("grid",)},
                    service_value=10,
                    repair_hours=1,
                ),
            ),
            damage=frozenset({"sub"}),
            horizon=2,
        )
    )
    state: SimState = initial_state(net)

    first = run_hour(net, state, LargestServiceFirst())

    # During hour 0 the repair is still in progress, so service is still 0.
    assert first.evaluation.served_value == 0.0
    assert first.completed == (1,)
    assert state.hour == 1

    second = run_hour(net, state, LargestServiceFirst())

    assert second.evaluation.served_value == 10.0
    assert state.fuel_stock == 100 - 1


def test_evaluate_handles_dependency_cycle_without_backup() -> None:
    net = Network(
        _scenario(
            (
                Node(
                    "a",
                    "A",
                    "load",
                    requires={"input": ("b",)},
                    service_value=10,
                ),
                Node(
                    "b",
                    "B",
                    "load",
                    requires={"input": ("a",)},
                    service_value=10,
                ),
            ),
        )
    )
    state = initial_state(net)

    status = evaluate(net, state)

    assert status.operational == (False, False)
    assert status.served_value == 0.0
