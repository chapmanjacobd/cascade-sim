# cascade-sim

A small dependency-graph simulator for coupled infrastructure failure and restoration, inspired by the power/fuel/water cascade after Hurricane Sandy.

It is a prototype, not a utility planning model. The included `sandy-like` network is synthetic.

## What it models

- **Nodes** are assets: substations, fuel terminals, gas stations, water plants, hospitals, telecom towers, and shelters.
- **Dependencies** are explicit. For example, a hospital needs power from a substation and water from a plant; gas stations need both power and fuel.
- **Cascades** are evaluated to a fixed point each hour. A node is operational only when every required input has an operational provider, unless its backup reserve has hours left.
- **Fuel coupling** is real in the simulation: repair crews consume fuel each hour, and only operational gas stations produce it. Flooded terminals plus unpowered stations can therefore starve restoration itself.
- **Restoration scheduling** compares four policies: random, largest-service-first (conventional triage), dependency-aware greedy, and rollout lookahead.

The `sandy-like` scenario starts with coastal substations, a fuel terminal, and a water plant damaged. The intact inland fuel terminal has no power, so no fuel is produced until the right substation is restored. Facilities with generators stay up on backup for a limited time; shelters expire quickly, hospitals later.

## Run it

```sh
uv run python -m cascade_sim --html report.html
```

Options:

```sh
uv run python -m cascade_sim --crews 3 --fuel-stock 72 --horizon 168 --seed 0
```

The CLI prints:

1. A policy comparison table (service delivered, hours to 90%, backup failures, fuel-starved crew-hours, final fuel, restoration at end).
2. A repair/backup-failure event log and sampled service timeline for the best policy.
3. Optionally, a self-contained offline HTML report with restoration curves.

## Example

On the default scenario, `largest-service-first` delays the small harbor substation that powers the intact inland fuel terminal. Crews run out of fuel before their repairs finish, restoration deadlocks around 74% service, and backup reserves eventually expire. `dependency-greedy` recovers to 100% but under-prioritizes water restoration; `rollout(dependency-greedy)` finds a schedule with slightly better total service-hours and zero fuel-starved crew-hours. Exact numbers are printed by the CLI and charted in the HTML report.

This is the key lesson the simulator is meant to make visible: a node with small direct service value can be the unlock for fuel production and therefore for the entire restoration effort.

## Layout

```
src/cascade_sim/
  model.py       # graph, backup/backup fixed point, crew/fuel simulation
  policies.py    # random, largest-first, dependency-greedy, rollout
  scenarios.py   # synthetic sandy-like network
  report.py      # metrics, text tables, HTML report
  cli.py         # command-line entry point
tests/
  test_model.py       # cascade, timing, fuel, and policy behavior
  test_properties.py  # hypothesis invariants
```

## Simplifications

- One crew per damaged site at a time; crews are committed until repair completes.
- Repair progress is one hour per crew-hour and consumes one fuel unit.
- Backup reserves do not recharge during the horizon.
- Fuel is a single pooled resource; there is no spatial routing or travel time.
- The network is small and deterministic (apart from the random baseline) so policies can be compared by hand.

Natural next steps: spatial road/crew travel, multiple crews per site, rechargeable/refuelable backups, probabilistic flood damage, an exact optimizer (MILP/CP-SAT), and richer scenario/hardening interventions.
