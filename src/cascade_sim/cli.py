"""Command-line entry point for cascade-sim."""

from __future__ import annotations

import argparse
from pathlib import Path

from cascade_sim.model import (
    Network,
    Scenario,
    SimulationResult,
    evaluate,
    initial_state,
    simulate,
)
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
    write_report_html,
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
    parser.add_argument(
        "--compare-scenarios",
        action="store_true",
        help="run sandy-like and historical-sandy and include both in the HTML report",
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


def _build_scenarios(args: argparse.Namespace) -> list[Scenario]:
    if args.compare_scenarios:
        return [
            sandy_like(
                crews=3 if args.crews is None else args.crews,
                initial_fuel_stock=72 if args.fuel_stock is None else args.fuel_stock,
                horizon_hours=168 if args.horizon is None else args.horizon,
            ),
            historical_sandy(
                crews=4 if args.crews is None else args.crews,
                initial_fuel_stock=240 if args.fuel_stock is None else args.fuel_stock,
                horizon_hours=336 if args.horizon is None else args.horizon,
            ),
        ]
    if args.scenario == "historical-sandy":
        return [
            historical_sandy(
                crews=4 if args.crews is None else args.crews,
                initial_fuel_stock=240 if args.fuel_stock is None else args.fuel_stock,
                horizon_hours=336 if args.horizon is None else args.horizon,
            )
        ]
    return [
        sandy_like(
            crews=3 if args.crews is None else args.crews,
            initial_fuel_stock=72 if args.fuel_stock is None else args.fuel_stock,
            horizon_hours=168 if args.horizon is None else args.horizon,
        )
    ]


def _print_header(net: Network) -> None:
    scenario = net.scenario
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


def _run_policies(net: Network, seed: int, *, announce: bool) -> list[SimulationResult]:
    policies = [
        RandomPolicy(seed=seed),
        LargestServiceFirst(),
        DependencyGreedy(),
        RolloutPolicy(DependencyGreedy()),
    ]
    results: list[SimulationResult] = []
    for policy in policies:
        if announce:
            print(f"Running {policy.name} ...", flush=True)
        results.append(simulate(net, policy))
    return results


def _print_results(net: Network, results: list[SimulationResult]) -> None:
    print(format_summary(net, results))
    print()
    best = max(results, key=lambda result: result.total_served)
    print(format_events(net, best))
    metrics = compute_metrics(net, best)
    print(
        f"\nBest policy: {best.policy_name} "
        f"({metrics.service_pct:.1f}% of ideal service, {metrics.backup_failures} backup failures)"
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    scenarios = _build_scenarios(args)
    multi = len(scenarios) > 1
    sections: list[tuple[Network, list[SimulationResult]]] = []

    for scenario in scenarios:
        net = Network(scenario)
        _print_header(net)
        results = _run_policies(net, args.seed, announce=True)
        print()
        _print_results(net, results)
        if multi:
            print("\n" + "=" * 80 + "\n")
        sections.append((net, results))

    if args.html is not None:
        if multi:
            write_report_html(args.html, sections)
        else:
            net, results = sections[0]
            write_html(args.html, net, results)
        print(f"\nHTML report written to {args.html}")

    return 0
