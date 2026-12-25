# cascade-sim

A small dependency-graph simulator for coupled infrastructure failure and restoration, inspired by the power/fuel/water cascade after Hurricane Sandy.

It is a prototype, not a utility planning model. Both included networks are synthetic; the `historical-sandy` scenario is a scaled proxy calibrated to published Sandy metrics.

## What it models

- **Nodes** are assets: substations, fuel terminals, gas stations, water plants, hospitals, telecom towers, and shelters.
- **Dependencies** are explicit. For example, a hospital needs power from a substation and water from a plant; gas stations need both power and fuel.
- **Cascades** are evaluated to a fixed point each hour. A node is operational only when every required input has an operational provider, unless its backup reserve has hours left.
- **Fuel coupling** is real in the simulation: repair crews consume fuel each hour, and only operational gas stations produce it. Flooded terminals plus unpowered stations can therefore starve restoration itself.
- **Restoration scheduling** compares four policies: random, largest-service-first (conventional triage), dependency-aware greedy, and rollout lookahead.

The `sandy-like` scenario starts with coastal substations, a fuel terminal, and a water plant damaged. The intact inland fuel terminal has no power, so no fuel is produced until the right substation is restored. Facilities with generators stay up on backup for a limited time; shelters expire quickly, hospitals later.

## Run it

Generate one report containing both the `sandy-like` and `historical-sandy` scenarios:

```sh
uv run python -m cascade_sim --compare-scenarios --html report.html
```

Run a single scenario instead:

```sh
uv run python -m cascade_sim --scenario historical-sandy --html report-historical.html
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

On the default `sandy-like` scenario, `largest-service-first` delays the small harbor substation that powers the intact inland fuel terminal. Crews run out of fuel before their repairs finish, restoration deadlocks around 74% service, and backup reserves eventually expire. `dependency-greedy` recovers to 100% but under-prioritizes water restoration; `rollout(dependency-greedy)` finds a schedule with slightly better total service-hours and zero fuel-starved crew-hours. Exact numbers are printed by the CLI and charted in the HTML report.

This is the key lesson the simulator is meant to make visible: a node with small direct service value can be the unlock for fuel production and therefore for the entire restoration effort.

## Historical Sandy comparison

`historical-sandy` is a deliberately small proxy. Repair durations and fuel constraints are anchored to published post-Sandy measurements, while the topology, crew count, and service points are scaled.

### How historical settings map to the scenario

| Historical setting | Published Sandy evidence | Scenario encoding |
|---|---|---|
| Electric outage | About 1 million Con Edison customers lost power; NYC had 800,000 customers out (more than 2 million people). 50% restored in 3 days, 90% in 8 days, 95% in 10 days, all restorable customers in 13 days. | Initial outage is 29.8% of nominal service points. Flooded substations repair over 96-192 h; wind-damaged overhead distribution repairs over 264 h. |
| Overhead wind damage | 140 miles of overhead cable, ~1,000 poles, ~900 transformers; 390,000 NYC customers affected; repair took almost two weeks. | One aggregate `overhead_wind` node worth 39 service points (~10k customers per point) with a 264 h repair time. |
| Fuel terminals | 40 of 53 New York Harbor terminals were flooded; all NY-metro terminals were fully out for 3 days and only 79% operational at day 10; refineries were down for weeks. | Harbor terminal is damaged (216 h repair); the intact inland terminal stays unpowered until the harbor substation is restored at 120 h. |
| Retail fuel | EIA metro sample: 33% of stations operating Nov 2 (~day 3), 72% by Nov 9 (~day 10). NYC point-in-time reports were worse: under 20% selling fuel at any time in the first week. NYC rationing ran Nov 8/9-Nov 23; ~30% of stations were still not operating on Nov 18. | Gas stations require both power and fuel. Only one of four has an emergency fleet reserve at t=0 (25%); 75% are open by day 5 and 100% by day 8. |
| Utility crews and fuel priority | Nearly 3,800 mutual-aid overhead and underground workers; the City ran a priority fueling program for utility and emergency vehicles. | Four effective repair crews and a 240 crew-hour strategic reserve, replenished by the one operating station until the inland terminal is powered. |
| Hospital backup failures | Five acute-care hospitals and one psychiatric hospital closed; about 2,000 patients were evacuated. Flooded basements took out generator fuel pumps at NYU Langone and Bellevue despite backup generators. | Hospitals have 36-48 h backup; telecom 24 h; shelters 12 h. Backup reserves are not refueled during the horizon. |

### Actual Sandy vs simulated outcome

Simulated numbers below use the best policy, `rollout(dependency-greedy)`, on `historical-sandy` (horizon 336 h = 14 days).

| Indicator | Actual Sandy | Simulated historical proxy |
|---|---|---|
| Peak electric outage | ~1.0 million Con Edison customers (~30% of its customer base); 800,000 NYC customers / >2M people | 29.8% of nominal service offline at hour 0 (70.2% served) |
| 90% electric restoration | 90% of customers within 8 days (Nov 7) | 90% of nominal service at 192 h (8.0 days) |
| 95% electric restoration | 95% of customers within 10 days (Nov 9) | 95% reached at 192 h (8.0 days; about two days early) |
| All restorable customers | 13 days (Nov 12), excluding ~16,300 customers who could not accept service until their own equipment was repaired | 100% of modeled service at 301 h (12.5 days) |
| Grid repair milestones | Manhattan networks mostly 4-5 days; outer-borough overhead almost two weeks; some customer-side outages lasted weeks | Water plant 1.5 days, coastal substation 4 days, harbor substation 5 days, west substation 8 days, overhead 12.5 days |
| Fuel supply | All NY-metro terminals out 3 days; terminal outflows still 61% of pre-storm >9 days after landfall; Bayway refinery offline weeks; some terminals shut beyond Nov 26 | One station operating from hour 0; main fuel production resumes at 120 h (5 days) when the inland terminal is powered; harbor terminal repaired at 314 h (13.1 days) |
| Retail fuel availability | 33% operating Nov 2 (~day 3) rising to 72% Nov 9 (~day 10) in the EIA metro sample; under 20% selling at any given time in NYC in week one; rationing through Nov 23 | 25% at hour 0, 75% by day 5, 100% by day 8; model does not capture trucking, terminal throughput, or rationing |
| Critical facilities | 6 hospitals closed; ~2,000 patients evacuated; generator fuel pumps flooded in basements | 7 backup failures: shelters at 12 h, telecom at 24 h, three hospitals at 36-48 h; service bottoms at 27% before recovering |
| Long tail | Some Rockaways/LIPA customers averaged ~14 days, with customer-side repairs lasting weeks | Horizon ends at 14 days; no customer-side equipment or contractor tail |

### What matches and what does not

- **Matches:** the initial outage share (~30%), the 8-day 90% milestone, the ~13-day all-restorable tail, the order in which backups fail, and the fact that fuel terminals/power—not just damaged wires—drive the recovery timeline.
- **Diverges:** the simulated service curve is not a customer outage curve. It counts hospitals and water plants as service points, so it dips sharply at 2-3 days when backup reserves expire, whereas actual utility customer outages generally improved monotonically. The proxy is also too optimistic about retail fuel recovery after the main terminal returns because it lacks tanker-truck logistics, terminal throughput limits, and rationing, and it omits customer-side electrical repairs that caused weeks-long outages in the Rockaways and Staten Island.
- **Policy result on the historical proxy:** rollout delivers 73.8% of ideal service-hours and finishes 100% restored; largest-service-first (71.7%) and random (69.2%) recover more slowly; dependency-greedy (53.9%) starves crews because it delays the harbor substation. In the real event, mutual aid and priority fueling for utility fleets prevented a complete restoration stall.

### Sources

- [Con Edison report to the NYS Public Service Commission on Sandy restoration (Dec 11, 2012)](https://documents.dps.ny.gov/public/Common/ViewDoc.aspx?DocRefId=%7B510CEFCD-53A9-4AFF-B4CD-0D69C464CC12%7D)
- [NYC Special Initiative for Rebuilding and Resiliency, Chapter 1: Sandy and Its Impacts](https://www.nyc.gov/html/sirr/downloads/pdf/final_report/Ch_1_SandyImpacts_FINAL_singles.pdf)
- [NYC SIRR Chapter 6: Utilities](https://www.nyc.gov/html/sirr/downloads/pdf/final_report/Ch_6_Utilities_FINAL_singles.pdf)
- [NYC SIRR Chapter 7: Liquid Fuels](https://www.nyc.gov/assets/sirr/downloads/pdf/Ch_7_Liquid_Fuels_FINAL_singles.pdf)
- [NYC SIRR Chapter 8: Healthcare](https://www.nyc.gov/html/sirr/downloads/pdf/final_report/Ch_8_Healthcare_FINAL_singles.pdf)
- [U.S. DOE: Comparing the Impacts of Northeast Hurricanes on Energy Infrastructure (Apr 2013)](https://www.energy.gov/ceser/articles/comparing-impacts-northeast-hurricanes-energy-infrastructure-april-2013)
- [EIA: Daily gasoline availability survey for metro New York (Nov 2012)](https://www.eia.gov/todayinEnergy/detail.php?id=8650)
- [CBS News: What caused generators to fail at NYC hospitals? (Nov 2, 2012)](https://www.cbsnews.com/news/what-caused-generators-to-fail-at-nyc-hospitals/)

## Layout

```
src/cascade_sim/
  model.py       # graph, backup/backup fixed point, crew/fuel simulation
  policies.py    # random, largest-first, dependency-greedy, rollout
  scenarios.py   # synthetic sandy-like network and historical-sandy proxy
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
- Fuel is a single pooled resource; there is no spatial routing, tanker logistics, or travel time.
- The historical proxy is a small calibrated network, not a reconstruction of Con Edison's actual topology.
- The network is small and deterministic (apart from the random baseline) so policies can be compared by hand.

Natural next steps: spatial road/crew travel, multiple crews per site, rechargeable/refuelable backups, probabilistic flood damage, an exact optimizer (MILP/CP-SAT), and richer scenario/hardening interventions.
