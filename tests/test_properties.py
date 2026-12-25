from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from cascade_sim.model import Network, Node, Scenario, simulate
from cascade_sim.policies import RandomPolicy

SERVICE_NODES = ("sub", "gas", "hosp")


def _network(damaged: frozenset[str], fuel: int, crews: int, horizon: int) -> Network:
    nodes = (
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
            fuel_output=1,
            repair_hours=1,
        ),
        Node(
            "hosp",
            "Hospital",
            "hospital",
            requires={"power": ("sub",)},
            service_value=20,
            backup_hours=3,
            repair_hours=1,
        ),
    )
    scenario = Scenario(
        name="property",
        description="property test scenario",
        nodes=nodes,
        initial_damage=damaged,
        initial_fuel_stock=fuel,
        crews=crews,
        horizon_hours=horizon,
    )
    return Network(scenario)


@settings(max_examples=75, deadline=None)
@given(
    damaged=st.sets(st.sampled_from(SERVICE_NODES), max_size=3).map(frozenset),
    fuel=st.integers(min_value=0, max_value=12),
    crews=st.integers(min_value=1, max_value=3),
    horizon=st.integers(min_value=1, max_value=10),
)
def test_simulation_invariants(
    damaged: frozenset[str], fuel: int, crews: int, horizon: int
) -> None:
    net = _network(damaged, fuel, crews, horizon)
    result = simulate(net, RandomPolicy(seed=7))

    assert len(result.snapshots) == horizon
    assert result.total_served == sum(s.evaluation.served_value for s in result.snapshots)
    assert result.total_served <= net.nominal_service * horizon

    assert result.snapshots[0].damaged == tuple(
        node_id in damaged for node_id in net.node_ids
    )

    previous_damaged: tuple[bool, ...] | None = None
    for snapshot in result.snapshots:
        assert all(value >= 0 for value in snapshot.backup_remaining)
        assert snapshot.fuel_stock_before >= 0
        assert snapshot.fuel_stock_after >= 0
        assert 0.0 <= snapshot.evaluation.served_value <= net.nominal_service
        if previous_damaged is not None:
            # A node can be repaired, but a healthy node never becomes damaged.
            assert all(
                not is_damaged or was_damaged
                for was_damaged, is_damaged in zip(previous_damaged, snapshot.damaged)
            )
        previous_damaged = snapshot.damaged
