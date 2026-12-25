"""Core dependency-graph cascade and restoration simulator.

The model is deliberately small and transparent:

* Infrastructure assets are nodes.  An edge provider -> consumer exists when a
  consumer lists the provider under one of its required input types.
* A node is operational if it is not damaged and, for every required input type,
  at least one provider is operational.  Nodes with a backup reserve can ride
  through missing inputs for ``backup_hours`` hours.
* Repair crews are committed to one damaged node until its repair finishes.
  Work consumes fuel.  Operational gas stations produce fuel each hour, so
  power -> fuel -> repair capability is a real coupling rather than a reported
  metaphor.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Node:
    """A single infrastructure asset."""

    id: str
    name: str
    kind: str
    requires: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    service_value: float = 0.0
    repair_hours: int = 0
    backup_hours: int = 0
    fuel_output: int = 0


@dataclass(frozen=True, slots=True)
class Scenario:
    """A complete, immutable simulation scenario."""

    name: str
    description: str
    nodes: tuple[Node, ...]
    initial_damage: frozenset[str]
    initial_fuel_stock: int
    crews: int
    horizon_hours: int


class Network:
    """Validated, indexed view of a :class:`Scenario`."""

    def __init__(self, scenario: Scenario) -> None:
        if scenario.crews < 1:
            raise ValueError("crews must be at least 1")
        if scenario.horizon_hours < 1:
            raise ValueError("horizon_hours must be at least 1")
        if scenario.initial_fuel_stock < 0:
            raise ValueError("initial_fuel_stock must be non-negative")

        self.scenario = scenario
        self.nodes = scenario.nodes
        self.node_ids = tuple(node.id for node in self.nodes)
        self.index = {node.id: i for i, node in enumerate(self.nodes)}
        if len(self.index) != len(self.nodes):
            raise ValueError("node ids must be unique")

        unknown_damage = scenario.initial_damage - self.index.keys()
        if unknown_damage:
            raise ValueError(f"initial_damage references unknown nodes: {sorted(unknown_damage)}")

        for node in self.nodes:
            if node.repair_hours < 0:
                raise ValueError(f"{node.id}: repair_hours must be non-negative")
            if node.backup_hours < 0:
                raise ValueError(f"{node.id}: backup_hours must be non-negative")
            if node.fuel_output < 0:
                raise ValueError(f"{node.id}: fuel_output must be non-negative")
            for providers in node.requires.values():
                if not providers:
                    raise ValueError(f"{node.id}: each requirement needs at least one provider")
                for provider in providers:
                    if provider not in self.index:
                        raise ValueError(f"{node.id}: unknown provider {provider!r}")

        self.requirements: tuple[tuple[tuple[str, tuple[int, ...]], ...], ...] = tuple(
            tuple(
                (input_type, tuple(self.index[provider] for provider in providers))
                for input_type, providers in node.requires.items()
            )
            for node in self.nodes
        )
        self.nominal_service = sum(node.service_value for node in self.nodes)


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Derived operational state for one hour."""

    operational: tuple[bool, ...]
    supplied: tuple[bool, ...]
    on_backup: tuple[bool, ...]
    served_value: float
    backup_value: float
    fuel_production: int


@dataclass(slots=True)
class SimState:
    """Mutable simulation state; copy it before branching a rollout."""

    damaged: list[bool]
    backup_remaining: list[int]
    crew_job: list[int | None]
    crew_remaining: list[int]
    fuel_stock: int
    hour: int

    def copy(self) -> SimState:
        return SimState(
            damaged=self.damaged.copy(),
            backup_remaining=self.backup_remaining.copy(),
            crew_job=self.crew_job.copy(),
            crew_remaining=self.crew_remaining.copy(),
            fuel_stock=self.fuel_stock,
            hour=self.hour,
        )


@dataclass(frozen=True, slots=True)
class HourSnapshot:
    """Observable outcome of one simulated hour."""

    hour: int
    evaluation: Evaluation
    damaged: tuple[bool, ...]
    backup_remaining: tuple[int, ...]
    crew_job: tuple[int | None, ...]
    crew_remaining: tuple[int, ...]
    fuel_stock_before: int
    fuel_stock_after: int
    fuel_used: int
    fuel_starved_crews: int
    assignments: tuple[tuple[int, int], ...]
    completed: tuple[int, ...]


@dataclass(slots=True)
class SimulationResult:
    """Full output of one simulation run."""

    policy_name: str
    snapshots: list[HourSnapshot]
    total_served: float
    nominal_service: float
    horizon: int


class Policy(Protocol):
    """Assigns idle crews to damaged nodes at the start of an hour."""

    name: str

    def assign(
        self,
        net: Network,
        state: SimState,
        status: Evaluation,
        idle_crews: Sequence[int],
        banned: frozenset[int],
    ) -> dict[int, int]:
        """Return a mapping of crew index -> node index for this hour."""


def initial_state(net: Network) -> SimState:
    scenario = net.scenario
    return SimState(
        damaged=[node.id in scenario.initial_damage for node in net.nodes],
        backup_remaining=[node.backup_hours for node in net.nodes],
        crew_job=[None] * scenario.crews,
        crew_remaining=[0] * scenario.crews,
        fuel_stock=scenario.initial_fuel_stock,
        hour=0,
    )


def evaluate(net: Network, state: SimState) -> Evaluation:
    """Compute the least fixed point of the dependency graph for this hour."""

    count = len(net.nodes)
    operational = [False] * count

    changed = True
    while changed:
        changed = False
        for i in range(count):
            if operational[i] or state.damaged[i]:
                continue
            is_supplied = True
            for _input_type, providers in net.requirements[i]:
                if not any(operational[provider] for provider in providers):
                    is_supplied = False
                    break
            if is_supplied or state.backup_remaining[i] > 0:
                operational[i] = True
                changed = True

    supplied = [False] * count
    on_backup = [False] * count
    served_value = 0.0
    backup_value = 0.0
    fuel_production = 0

    for i, node in enumerate(net.nodes):
        if not operational[i]:
            continue
        is_supplied = True
        for _input_type, providers in net.requirements[i]:
            if not any(operational[provider] for provider in providers):
                is_supplied = False
                break
        supplied[i] = is_supplied
        on_backup[i] = not is_supplied
        served_value += node.service_value
        if not is_supplied:
            backup_value += node.service_value
        fuel_production += node.fuel_output

    return Evaluation(
        operational=tuple(operational),
        supplied=tuple(supplied),
        on_backup=tuple(on_backup),
        served_value=served_value,
        backup_value=backup_value,
        fuel_production=fuel_production,
    )


def available_jobs(net: Network, state: SimState, banned: frozenset[int] = frozenset()) -> list[int]:
    """Damaged, repairable nodes that are not already assigned or banned."""

    busy = {job for job in state.crew_job if job is not None}
    return [
        i
        for i, node in enumerate(net.nodes)
        if state.damaged[i]
        and node.repair_hours > 0
        and i not in busy
        and i not in banned
    ]


def run_hour(
    net: Network,
    state: SimState,
    policy: Policy | None,
    forced_assignments: Mapping[int, int] | None = None,
) -> HourSnapshot:
    """Advance the simulation by one hour, mutating ``state``."""

    status = evaluate(net, state)
    hour = state.hour
    fuel_before = state.fuel_stock
    pre_damaged = tuple(state.damaged)
    pre_backup = tuple(state.backup_remaining)
    pre_jobs = tuple(state.crew_job)
    pre_remaining = tuple(state.crew_remaining)

    crews = net.scenario.crews
    idle = [ci for ci in range(crews) if state.crew_job[ci] is None]
    busy = {job for job in state.crew_job if job is not None}
    banned = set(busy)
    chosen: dict[int, int] = {}

    if forced_assignments is not None:
        for ci, node in forced_assignments.items():
            if ci not in idle:
                raise ValueError(f"crew {ci} is not idle")
            if node in banned:
                raise ValueError(f"node {net.node_ids[node]} is already assigned")
            if not state.damaged[node] or net.nodes[node].repair_hours <= 0:
                raise ValueError(f"node {net.node_ids[node]} is not repairable")
            chosen[ci] = node
            banned.add(node)

    remaining_idle = [ci for ci in idle if ci not in chosen]
    if remaining_idle and policy is not None:
        proposed = policy.assign(net, state, status, remaining_idle, frozenset(banned))
        for ci, node in proposed.items():
            if ci not in remaining_idle:
                raise ValueError(f"policy assigned non-idle crew {ci}")
            if node in banned:
                raise ValueError(f"policy assigned node {net.node_ids[node]} twice or while busy")
            if not state.damaged[node] or net.nodes[node].repair_hours <= 0:
                raise ValueError(f"policy assigned non-repairable node {net.node_ids[node]}")
            chosen[ci] = node
            banned.add(node)

    for ci, node in chosen.items():
        state.crew_job[ci] = node
        state.crew_remaining[ci] = net.nodes[node].repair_hours

    fuel_used = 0
    starved = 0
    completed_crews: list[tuple[int, int]] = []
    for ci in range(crews):
        job = state.crew_job[ci]
        if job is None:
            continue
        if state.fuel_stock < 1:
            starved += 1
            continue
        state.fuel_stock -= 1
        fuel_used += 1
        state.crew_remaining[ci] -= 1
        if state.crew_remaining[ci] <= 0:
            completed_crews.append((ci, job))

    for i, on_backup in enumerate(status.on_backup):
        if on_backup:
            state.backup_remaining[i] = max(0, state.backup_remaining[i] - 1)

    completed: list[int] = []
    for ci, job in completed_crews:
        state.damaged[job] = False
        state.crew_job[ci] = None
        state.crew_remaining[ci] = 0
        completed.append(job)

    state.fuel_stock += status.fuel_production
    state.hour += 1

    return HourSnapshot(
        hour=hour,
        evaluation=status,
        damaged=pre_damaged,
        backup_remaining=pre_backup,
        crew_job=pre_jobs,
        crew_remaining=pre_remaining,
        fuel_stock_before=fuel_before,
        fuel_stock_after=state.fuel_stock,
        fuel_used=fuel_used,
        fuel_starved_crews=starved,
        assignments=tuple(sorted(chosen.items(), key=lambda item: net.node_ids[item[1]])),
        completed=tuple(sorted(completed, key=lambda i: net.node_ids[i])),
    )


def simulate(
    net: Network,
    policy: Policy | None,
    *,
    initial: SimState | None = None,
    forced_first: Mapping[int, int] | None = None,
    record: bool = True,
) -> SimulationResult:
    """Run from ``initial`` (or a fresh state) until the scenario horizon."""

    state = initial.copy() if initial is not None else initial_state(net)
    snapshots: list[HourSnapshot] = []
    total_served = 0.0
    first_hour = True
    horizon = net.scenario.horizon_hours

    while state.hour < horizon:
        forced = forced_first if first_hour else None
        snapshot = run_hour(net, state, policy, forced)
        total_served += snapshot.evaluation.served_value
        if record:
            snapshots.append(snapshot)
        first_hour = False

    return SimulationResult(
        policy_name=policy.name if policy is not None else "none",
        snapshots=snapshots,
        total_served=total_served,
        nominal_service=net.nominal_service,
        horizon=horizon,
    )
