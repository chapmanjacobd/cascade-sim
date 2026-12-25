from __future__ import annotations

from cascade_sim.model import Network, simulate
from cascade_sim.policies import DependencyGreedy, RolloutPolicy
from cascade_sim.report import hours_to_service_pct
from cascade_sim.scenarios import historical_sandy


def test_historical_proxy_hits_sandy_restoration_milestones() -> None:
    net = Network(historical_sandy())

    result = simulate(net, RolloutPolicy(DependencyGreedy()))

    initial_served = result.snapshots[0].evaluation.served_value
    initial_outage_pct = 100.0 * (net.nominal_service - initial_served) / net.nominal_service

    # Historical anchor: ~1 million of Con Edison's ~3.3 million customers out (~30%).
    assert 29.0 <= initial_outage_pct <= 31.0

    # Historical anchor: 90% restored within 8 days; all restorable within 13 days.
    hours_to_90 = hours_to_service_pct(result, 90.0)
    hours_to_100 = hours_to_service_pct(result, 100.0)
    assert hours_to_90 is not None
    assert hours_to_90 <= 8 * 24
    assert hours_to_100 is not None
    assert hours_to_100 <= 13 * 24
    assert result.snapshots[-1].evaluation.served_value == net.nominal_service
