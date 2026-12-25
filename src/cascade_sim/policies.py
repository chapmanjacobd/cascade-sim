"""Restoration scheduling policies."""

from __future__ import annotations

import random
from collections.abc import Sequence

from cascade_sim.model import (
    Evaluation,
    Network,
    SimState,
    available_jobs,
    evaluate,
    simulate,
)


class LargestServiceFirst:
    """Conventional triage: repair the asset with the largest service value."""

    name = "largest-service-first"

    def assign(
        self,
        net: Network,
        state: SimState,
        status: Evaluation,
        idle_crews: Sequence[int],
        banned: frozenset[int],
    ) -> dict[int, int]:
        del status
        candidates = sorted(
            available_jobs(net, state, banned),
            key=lambda i: (-net.nodes[i].service_value, net.nodes[i].id),
        )
        return {ci: candidates[k] for k, ci in enumerate(idle_crews[: len(candidates)])}


class RandomPolicy:
    """Uniform random repair choices; useful as a sanity-check baseline."""

    def __init__(self, seed: int = 0) -> None:
        self.name = f"random(seed={seed})"
        self._rng = random.Random(seed)

    def assign(
        self,
        net: Network,
        state: SimState,
        status: Evaluation,
        idle_crews: Sequence[int],
        banned: frozenset[int],
    ) -> dict[int, int]:
        del status
        candidates = available_jobs(net, state, banned)
        self._rng.shuffle(candidates)
        return {ci: candidates[k] for k, ci in enumerate(idle_crews[: len(candidates)])}


class DependencyGreedy:
    """One-step greedy choice using the dependency graph.

    Scores each candidate by the immediate service it restores (including
    cascading unlocks), divided by repair duration.  It sees dependencies but
    does not project future backup expiry or fuel exhaustion; that is the
    rollout's job.
    """

    name = "dependency-greedy"

    def assign(
        self,
        net: Network,
        state: SimState,
        status: Evaluation,
        idle_crews: Sequence[int],
        banned: frozenset[int],
    ) -> dict[int, int]:
        del status
        chosen: dict[int, int] = {}
        virtual = state.copy()
        baseline = evaluate(net, virtual)

        for ci in idle_crews:
            candidates = available_jobs(net, state, banned | frozenset(chosen.values()))
            if not candidates:
                break

            best_job = candidates[0]
            best_score = float("-inf")
            for job in candidates:
                trial = virtual.copy()
                trial.damaged[job] = False
                trial_eval = evaluate(net, trial)
                marginal = trial_eval.served_value - baseline.served_value
                score = marginal / max(1, net.nodes[job].repair_hours)
                if score > best_score + 1e-12:
                    best_score = score
                    best_job = job

            chosen[ci] = best_job
            virtual.damaged[best_job] = False
            baseline = evaluate(net, virtual)

        return chosen


class RolloutPolicy:
    """Simulate each candidate repair to the horizon and pick the best one.

    Only decisions at crew-freeing moments are evaluated, so committed crews
    make lookahead cheap compared with re-planning every hour.
    """

    def __init__(self, base: DependencyGreedy | None = None) -> None:
        self.base = base if base is not None else DependencyGreedy()
        self.name = f"rollout({self.base.name})"

    def assign(
        self,
        net: Network,
        state: SimState,
        status: Evaluation,
        idle_crews: Sequence[int],
        banned: frozenset[int],
    ) -> dict[int, int]:
        del status
        chosen: dict[int, int] = {}

        for ci in idle_crews:
            candidates = available_jobs(net, state, banned | frozenset(chosen.values()))
            if not candidates:
                break

            best_job = candidates[0]
            best_value = float("-inf")
            for job in candidates:
                forced = dict(chosen)
                forced[ci] = job
                result = simulate(
                    net,
                    self.base,
                    initial=state,
                    forced_first=forced,
                    record=False,
                )
                if result.total_served > best_value + 1e-9:
                    best_value = result.total_served
                    best_job = job

            chosen[ci] = best_job

        return chosen
