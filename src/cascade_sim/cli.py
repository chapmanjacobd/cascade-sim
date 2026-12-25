"""Command-line entry point for cascade-sim."""

from __future__ import annotations

import argparse
from pathlib import Path

from cascade_sim.model import Network, evaluate, initial_state, simulate
from cascade_sim.policies import (
    DependencyGreedy,
    LargestServiceFirst,
    RandomPolicy,
    RolloutPolicy,
)
from cascade_sim.report import (
    compute_metrics,
    format_events,
    format_summary,
    write_html,
)
from cascade_sim.scenarios import historical_sandy, sandy_like


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cascade-sim",
        description="Simulate cascading infrastructure failures and compare restoration policies.",
    )
    parser.add_argument(
        "--scenario",
        default="sandy-like",
        choices=("sandy-like", "historical-sandy"),
    )
    parser.add_argument("--crews", type=int, default=None, help="number of repair crews")
    parser.add_argument(
        "--fuel-stock",
        type=int,
        default=None,
        help="initial strategic fuel reserve in crew-hours",
    )
    parser.add_argument("--horizon", type=int, default=None, help="simulation horizon in hours")
    parser.add_argument("--seed", type=int, default=0, help="seed for the random baseline")
    parser.add_argument("--html", type=Path, help="write a self-contained HTML report")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.scenario == "historical-sandy":
        scenario = historical_sandy(
            crews=4 if args.crews is None else args.crews,
            initial_fuel_stock=240 if args.fuel_stock is None else args.fuel_stock,
            horizon_hours=336 if args.horizon is None else args.horizon,
        )
    else:
        scenario = sandy_like(
            crews=3 if args.crews is None else args.crews,
            initial_fuel_stock=72 if args.fuel_stock is None else args.fuel_stock,
            horizon_hours=168 if args.horizon is None else args.horizon,
        )
    net = Network(scenario)

    initial = initial_state(net)
    initial_eval = evaluate(net, initial)
    initial_pct = 100.0 * initial_eval.served_value / net.nominal_service
    print(f"Scenario: {scenario.name}")
    print(scenario.description)
    print(
        f"Nodes: {len(net.nodes)}  Crews: {scenario.crews}  "
        f"Initial fuel: {scenario.initial_fuel_stock}  Horizon: {scenario.horizon_hours}h"
    )
    print(
        f"Initial damage: {', '.join(sorted(scenario.initial_damage))}  "
        f"Initial service: {initial_pct:.1f}%  "
        f"Backup-dependent: {sum(initial_eval.on_backup)} nodes"
    )
    print()

    policies = [
        RandomPolicy(seed=args.seed),
        LargestServiceFirst(),
        DependencyGreedy(),
        RolloutPolicy(DependencyGreedy()),
    ]
    results = []
    for policy in policies:
        print(f"Running {policy.name} ...", flush=True)
        result = simulate(net, policy)
        results.append(result)
    print()

    print(format_summary(net, results))
    print()

    best = max(results, key=lambda result: result.total_served)
    print(format_events(net, best))
    metrics = compute_metrics(net, best)
    print(
        f"\nBest policy: {best.policy_name} "
        f"({metrics.service_pct:.1f}% of ideal service, {metrics.backup_failures} backup failures)"
    )

    if args.html is not None:
        write_html(args.html, net, results)
        print(f"HTML report written to {args.html}")

    return 0
