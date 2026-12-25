"""Synthetic scenarios for the cascade simulator.

The topology is inspired by the coupled power/fuel failures observed after
Hurricane Sandy, but it is a small fictional network, not a utility model.
"""

from __future__ import annotations

from dataclasses import replace

from cascade_sim.model import Node, Scenario


def sandy_like(
    *,
    crews: int = 3,
    initial_fuel_stock: int = 72,
    horizon_hours: int = 168,
) -> Scenario:
    """Flooding knocks out coastal substations and fuel/water infrastructure.

    No fuel terminal is operational at t=0: the harbor terminal is damaged and
    the inland terminal is intact but has no power.  While both are down, gas
    stations cannot pump and repair crews live off a finite strategic reserve.
    """

    nodes = (
        Node(
            id="bulk_grid",
            name="Regional bulk grid",
            kind="bulk_grid",
        ),
        Node(
            id="sub_coastal",
            name="Coastal substation",
            kind="substation",
            requires={"power": ("bulk_grid",)},
            service_value=42,
            repair_hours=18,
        ),
        Node(
            id="sub_harbor",
            name="Harbor substation",
            kind="substation",
            requires={"power": ("bulk_grid",)},
            service_value=5,
            repair_hours=24,
        ),
        Node(
            id="sub_west",
            name="West substation",
            kind="substation",
            requires={"power": ("bulk_grid",)},
            service_value=75,
            repair_hours=20,
        ),
        Node(
            id="sub_east",
            name="East substation",
            kind="substation",
            requires={"power": ("bulk_grid",)},
            service_value=30,
        ),
        Node(
            id="sub_north",
            name="North substation",
            kind="substation",
            requires={"power": ("bulk_grid",)},
            service_value=20,
        ),
        Node(
            id="fuel_harbor",
            name="Harbor fuel terminal",
            kind="fuel_terminal",
            requires={"power": ("sub_coastal",)},
            repair_hours=12,
        ),
        Node(
            id="fuel_inland",
            name="Inland fuel terminal",
            kind="fuel_terminal",
            requires={"power": ("sub_harbor",)},
        ),
        Node(
            id="gas_coastal",
            name="Coastal gas station",
            kind="gas_station",
            requires={
                "power": ("sub_coastal",),
                "fuel": ("fuel_harbor", "fuel_inland"),
            },
            service_value=30,
            fuel_output=2,
        ),
        Node(
            id="gas_west",
            name="West gas station",
            kind="gas_station",
            requires={
                "power": ("sub_west",),
                "fuel": ("fuel_harbor", "fuel_inland"),
            },
            service_value=30,
            fuel_output=2,
        ),
        Node(
            id="gas_east",
            name="East gas station",
            kind="gas_station",
            requires={
                "power": ("sub_east",),
                "fuel": ("fuel_harbor", "fuel_inland"),
            },
            service_value=30,
            fuel_output=2,
        ),
        Node(
            id="gas_north",
            name="North gas station",
            kind="gas_station",
            requires={
                "power": ("sub_north",),
                "fuel": ("fuel_harbor", "fuel_inland"),
            },
            service_value=30,
            fuel_output=2,
        ),
        Node(
            id="water_coastal",
            name="Coastal water plant",
            kind="water_plant",
            requires={"power": ("sub_coastal",)},
            service_value=80,
            repair_hours=8,
        ),
        Node(
            id="water_east",
            name="East water plant",
            kind="water_plant",
            requires={"power": ("sub_east",)},
            service_value=80,
        ),
        Node(
            id="hosp_coastal",
            name="Coastal hospital",
            kind="hospital",
            requires={
                "power": ("sub_coastal",),
                "water": ("water_coastal",),
            },
            service_value=100,
            backup_hours=48,
        ),
        Node(
            id="hosp_west",
            name="West hospital",
            kind="hospital",
            requires={
                "power": ("sub_west",),
                "water": ("water_coastal",),
            },
            service_value=100,
            backup_hours=36,
        ),
        Node(
            id="hosp_harbor",
            name="Harbor hospital",
            kind="hospital",
            requires={
                "power": ("sub_harbor",),
                "water": ("water_coastal", "water_east"),
            },
            service_value=100,
            backup_hours=48,
        ),
        Node(
            id="hosp_east",
            name="East hospital",
            kind="hospital",
            requires={
                "power": ("sub_east",),
                "water": ("water_east",),
            },
            service_value=100,
            backup_hours=72,
        ),
        Node(
            id="telecom_coastal",
            name="Coastal telecom tower",
            kind="telecom",
            requires={"power": ("sub_coastal",)},
            service_value=50,
            backup_hours=24,
        ),
        Node(
            id="telecom_harbor",
            name="Harbor telecom tower",
            kind="telecom",
            requires={"power": ("sub_harbor",)},
            service_value=50,
            backup_hours=24,
        ),
        Node(
            id="shelter_coastal",
            name="Coastal shelter",
            kind="shelter",
            requires={
                "power": ("sub_coastal",),
                "water": ("water_coastal",),
            },
            service_value=40,
            backup_hours=12,
        ),
        Node(
            id="shelter_west",
            name="West shelter",
            kind="shelter",
            requires={
                "power": ("sub_west",),
                "water": ("water_coastal",),
            },
            service_value=40,
            backup_hours=12,
        ),
        Node(
            id="shelter_east",
            name="East shelter",
            kind="shelter",
            requires={
                "power": ("sub_east",),
                "water": ("water_east",),
            },
            service_value=40,
            backup_hours=12,
        ),
    )

    return Scenario(
        name="sandy-like",
        description=(
            "Coastal flooding damages three substations, a fuel terminal, and a "
            "water plant. The intact inland fuel terminal is unpowered, so fuel "
            "production and repair capacity depend on restoring the right "
            "substation first."
        ),
        nodes=nodes,
        initial_damage=frozenset(
            {
                "sub_coastal",
                "sub_harbor",
                "sub_west",
                "fuel_harbor",
                "water_coastal",
            }
        ),
        initial_fuel_stock=initial_fuel_stock,
        crews=crews,
        horizon_hours=horizon_hours,
    )


def historical_sandy(
    *,
    crews: int = 4,
    initial_fuel_stock: int = 240,
    horizon_hours: int = 336,
) -> Scenario:
    """A scaled, historically calibrated Sandy proxy.

    The repair durations and fuel constraints are anchored to published
    post-Sandy metrics:

    * Con Edison: about 1 million customers out; 50% restored in 3 days, 90%
      in 8 days, 95% in 10 days, all restorable customers in 13 days.
    * About 390,000 New York City customers lost power through wind-damaged
      overhead distribution (140 miles of cable, ~1,000 poles, ~900
      transformers).
    * 40 of 53 New York Harbor petroleum terminals were in flooded areas;
      pipelines stopped for 3-4 days and retail fuel remained constrained for
      weeks. Only about one-third of sampled stations were operating on
      Nov 2, rising to 72% by Nov 9.

    This is still a small synthetic topology: four effective repair crews,
    scaled service points, and no road/trucking logistics.  It is meant to
    show the shape of the cascade, not to reproduce utility dispatch exactly.
    """

    base_nodes = {node.id: node for node in sandy_like().nodes}
    replacements = {
        "sub_coastal": {"repair_hours": 96},
        "sub_harbor": {"repair_hours": 120},
        "sub_west": {"repair_hours": 192},
        "fuel_harbor": {"repair_hours": 216},
        "water_coastal": {"repair_hours": 36},
    }

    nodes: list[Node] = []
    for node in base_nodes.values():
        if node.id == "gas_east":
            node = replace(
                node,
                requires={
                    "power": ("sub_east",),
                    "fuel": ("fuel_reserve", "fuel_harbor", "fuel_inland"),
                },
            )
        elif node.id in replacements:
            node = replace(node, **replacements[node.id])
        nodes.append(node)

    nodes.extend(
        [
            Node(
                id="fuel_reserve",
                name="Emergency fleet fuel reserve",
                kind="fuel_terminal",
                requires={"power": ("sub_east",)},
            ),
            Node(
                id="overhead_wind",
                name="Wind-damaged overhead distribution",
                kind="overhead",
                requires={"power": ("bulk_grid",)},
                service_value=39,
                repair_hours=264,
            ),
        ]
    )

    return Scenario(
        name="historical-sandy",
        description=(
            "A historically calibrated Sandy proxy: ~1 million Con Edison "
            "customers out, flooded harbor fuel terminals, wind-damaged "
            "overhead distribution, and generator-backed critical facilities. "
            "Repair times and fuel limits are anchored to published Sandy "
            "restoration milestones; topology and service points are scaled."
        ),
        nodes=tuple(nodes),
        initial_damage=frozenset(
            {
                "sub_coastal",
                "sub_harbor",
                "sub_west",
                "fuel_harbor",
                "water_coastal",
                "overhead_wind",
            }
        ),
        initial_fuel_stock=initial_fuel_stock,
        crews=crews,
        horizon_hours=horizon_hours,
    )
