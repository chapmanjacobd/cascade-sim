"""Metrics and human-readable reports for simulation runs."""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from cascade_sim.model import Network, SimulationResult


@dataclass(frozen=True, slots=True)
class RunMetrics:
    policy: str
    service_pct: float
    hours_to_90pct: int | None
    backup_failures: int
    fuel_starved_crew_hours: int
    final_fuel_stock: int
    restored_at_end_pct: float
    damaged_at_end: int


def backup_failure_events(net: Network, result: SimulationResult) -> list[tuple[int, str]]:
    """Find hours where a node dropped after its backup reserve ran out."""

    events: list[tuple[int, str]] = []
    if not result.snapshots:
        return events
    previous = result.snapshots[0].evaluation.operational
    for snapshot in result.snapshots[1:]:
        current = snapshot.evaluation.operational
        for i, node in enumerate(net.nodes):
            if (
                node.backup_hours > 0
                and previous[i]
                and not current[i]
                and not snapshot.damaged[i]
            ):
                events.append((snapshot.hour, node.id))
        previous = current
    return events


def repair_events(net: Network, result: SimulationResult) -> list[tuple[int, str]]:
    """Repairs completed during an hour become effective at the next hour."""

    events: list[tuple[int, str]] = []
    for snapshot in result.snapshots:
        for node_index in snapshot.completed:
            events.append((snapshot.hour + 1, net.node_ids[node_index]))
    return events


def hours_to_service_pct(result: SimulationResult, pct: float) -> int | None:
    """First hour at or above ``pct`` percent of nominal service."""

    threshold = pct / 100.0 * result.nominal_service
    for snapshot in result.snapshots:
        if snapshot.evaluation.served_value >= threshold:
            return snapshot.hour
    return None


def compute_metrics(net: Network, result: SimulationResult) -> RunMetrics:
    horizon = result.horizon
    ideal = result.nominal_service * horizon
    service_pct = 100.0 * result.total_served / ideal if ideal else 0.0

    hours_to_90 = hours_to_service_pct(result, 90.0)

    failures = backup_failure_events(net, result)
    starved = sum(snapshot.fuel_starved_crews for snapshot in result.snapshots)
    final_fuel = result.snapshots[-1].fuel_stock_after if result.snapshots else 0
    final_served = result.snapshots[-1].evaluation.served_value if result.snapshots else 0.0
    restored_pct = (
        100.0 * final_served / result.nominal_service if result.nominal_service else 0.0
    )
    damaged_at_end = sum(result.snapshots[-1].damaged) if result.snapshots else 0

    return RunMetrics(
        policy=result.policy_name,
        service_pct=service_pct,
        hours_to_90pct=hours_to_90,
        backup_failures=len(failures),
        fuel_starved_crew_hours=starved,
        final_fuel_stock=final_fuel,
        restored_at_end_pct=restored_pct,
        damaged_at_end=damaged_at_end,
    )


def format_summary(net: Network, results: list[SimulationResult]) -> str:
    rows = [compute_metrics(net, result) for result in results]
    headers = (
        "Policy",
        "Service delivered",
        "Hours to 90%",
        "Backup failures",
        "Fuel-starved crew-hrs",
        "Final fuel",
        "Restored at end",
    )
    table_rows: list[list[str]] = []
    for metrics in rows:
        table_rows.append(
            [
                metrics.policy,
                f"{metrics.service_pct:.1f}%",
                "never" if metrics.hours_to_90pct is None else str(metrics.hours_to_90pct),
                str(metrics.backup_failures),
                str(metrics.fuel_starved_crew_hours),
                str(metrics.final_fuel_stock),
                f"{metrics.restored_at_end_pct:.1f}%",
            ]
        )

    widths = [len(header) for header in headers]
    for row in table_rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt(row: list[str]) -> str:
        return "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()

    lines = [fmt(list(headers)), fmt(["-" * width for width in widths])]
    lines.extend(fmt(row) for row in table_rows)
    return "\n".join(lines)


def format_events(net: Network, result: SimulationResult) -> str:
    repairs = repair_events(net, result)
    failures = backup_failure_events(net, result)
    lines = [f"Timeline for {result.policy_name}"]
    lines.append("  Repairs completed (effective hour):")
    if repairs:
        for hour, node_id in repairs:
            lines.append(f"    h={hour:<4} {node_id}")
    else:
        lines.append("    none")
    lines.append("  Backup failures:")
    if failures:
        for hour, node_id in failures:
            lines.append(f"    h={hour:<4} {node_id}")
    else:
        lines.append("    none")

    lines.append("  Service level by hour:")
    lines.append("    hour  served  on-backup  fuel  damaged")
    every = max(1, result.horizon // 16)
    for snapshot in result.snapshots:
        if snapshot.hour % every != 0 and snapshot.hour != result.horizon - 1:
            continue
        served = (
            100.0 * snapshot.evaluation.served_value / result.nominal_service
            if result.nominal_service
            else 0.0
        )
        backup_count = sum(snapshot.evaluation.on_backup)
        damaged = sum(snapshot.damaged)
        lines.append(
            f"    {snapshot.hour:<5} {served:5.1f}%  {backup_count:<9} {snapshot.fuel_stock_after:<5} {damaged}"
        )
    return "\n".join(lines)


def _scenario_section(
    net: Network,
    results: list[SimulationResult],
    *,
    level: int = 1,
) -> list[str]:
    colors = ["#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf"]
    width, height = 960, 420
    left, right, top, bottom = 64, 24, 28, 52
    plot_w = width - left - right
    plot_h = height - top - bottom
    horizon = net.scenario.horizon_hours

    def x_pos(hour: int) -> float:
        return left + (plot_w * hour / max(1, horizon - 1))

    def y_pos(pct: float) -> float:
        return top + plot_h * (1.0 - pct / 100.0)

    title_tag = f"h{level}"
    sub_tag = f"h{level + 1}"
    parts: list[str] = [
        f"<{title_tag}>Dependency cascade simulation: {html.escape(net.scenario.name)}</{title_tag}>",
        f"<p>{html.escape(net.scenario.description)}</p>",
        (
            f"<p><strong>Nodes:</strong> {len(net.nodes)} &nbsp; "
            f"<strong>Crews:</strong> {net.scenario.crews} &nbsp; "
            f"<strong>Initial fuel:</strong> {net.scenario.initial_fuel_stock} &nbsp; "
            f"<strong>Horizon:</strong> {horizon} h</p>"
        ),
    ]

    parts.append(f"<{sub_tag}>Policy comparison</{sub_tag}>")
    parts.append("<table><thead><tr>")
    parts.append(
        "<th>Policy</th><th>Service delivered</th><th>Hours to 90%</th>"
        "<th>Backup failures</th><th>Fuel-starved crew-hrs</th>"
        "<th>Final fuel</th><th>Restored at end</th>"
    )
    parts.append("</tr></thead><tbody>")
    for result in results:
        metrics = compute_metrics(net, result)
        hours = "never" if metrics.hours_to_90pct is None else str(metrics.hours_to_90pct)
        parts.append(
            f"<tr><td>{html.escape(metrics.policy)}</td>"
            f"<td>{metrics.service_pct:.1f}%</td><td>{hours}</td>"
            f"<td>{metrics.backup_failures}</td>"
            f"<td>{metrics.fuel_starved_crew_hours}</td>"
            f"<td>{metrics.final_fuel_stock}</td>"
            f"<td>{metrics.restored_at_end_pct:.1f}%</td></tr>"
        )
    parts.append("</tbody></table>")

    parts.append(f"<{sub_tag}>Service delivered over time</{sub_tag}>")
    parts.append(
        f"<svg viewBox='0 0 {width} {height}' role='img' aria-label='Service restoration curves'>"
    )
    for pct in (0, 25, 50, 75, 90, 100):
        y = y_pos(float(pct))
        parts.append(
            f"<line x1='{left}' y1='{y:.1f}' x2='{width - right}' y2='{y:.1f}' "
            "stroke='#e6e6e6' stroke-width='1'/>"
        )
        parts.append(
            f"<text x='{left - 10}' y='{y + 4:.1f}' text-anchor='end' "
            f"font-size='12' fill='#555'>{pct}%</text>"
        )
    for hour in range(0, horizon + 1, max(24, horizon // 7)):
        x = x_pos(min(hour, horizon - 1))
        parts.append(
            f"<line x1='{x:.1f}' y1='{top}' x2='{x:.1f}' y2='{height - bottom}' "
            "stroke='#f0f0f0' stroke-width='1'/>"
        )
        parts.append(
            f"<text x='{x:.1f}' y='{height - bottom + 20}' text-anchor='middle' "
            f"font-size='12' fill='#555'>{hour}h</text>"
        )
    parts.append(
        f"<line x1='{left}' y1='{top}' x2='{left}' y2='{height - bottom}' stroke='#888'/>"
    )
    parts.append(
        f"<line x1='{left}' y1='{height - bottom}' x2='{width - right}' y2='{height - bottom}' stroke='#888'/>"
    )

    legend: list[str] = []
    for index, result in enumerate(results):
        color = colors[index % len(colors)]
        points = " ".join(
            f"{x_pos(snapshot.hour):.1f},{y_pos(100.0 * snapshot.evaluation.served_value / result.nominal_service):.1f}"
            for snapshot in result.snapshots
            if result.nominal_service
        )
        parts.append(
            f"<polyline fill='none' stroke='{color}' stroke-width='2.5' points='{points}'/>"
        )
        legend.append(
            f"<span><span class='swatch' style='background:{color}'></span>"
            f"{html.escape(result.policy_name)}</span>"
        )
    parts.append("</svg>")
    parts.append(f"<div class='legend'>{''.join(legend)}</div>")

    if results:
        best = max(results, key=lambda result: result.total_served)
        parts.append(f"<{sub_tag}>Events: {html.escape(best.policy_name)}</{sub_tag}>")
        repairs = repair_events(net, best)
        failures = backup_failure_events(net, best)
        parts.append("<p><strong>Repairs:</strong> ")
        parts.append(
            ", ".join(f"h={hour} {html.escape(node_id)}" for hour, node_id in repairs)
            or "none"
        )
        parts.append("</p><p><strong>Backup failures:</strong> ")
        parts.append(
            ", ".join(f"h={hour} {html.escape(node_id)}" for hour, node_id in failures)
            or "none"
        )
        parts.append("</p>")

    return parts


def write_report_html(
    path: Path,
    sections: Sequence[tuple[Network, list[SimulationResult]]],
) -> None:
    """Write one self-contained HTML report containing one or more scenarios."""

    parts: list[str] = [
        "<!doctype html>",
        "<html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<title>cascade-sim report</title>",
        "<style>",
        "body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:1040px;padding:0 1rem;color:#1b1b1b}",
        "table{border-collapse:collapse;width:100%;margin:1.5rem 0}",
        "th,td{border-bottom:1px solid #ddd;padding:.45rem .6rem;text-align:left}",
        "th{background:#f5f5f5}",
        "svg{max-width:100%;height:auto;border:1px solid #ddd;border-radius:8px}",
        "code{background:#f3f3f3;padding:.1rem .3rem;border-radius:4px}",
        ".legend{display:flex;gap:1rem;flex-wrap:wrap;margin:.75rem 0}",
        ".swatch{display:inline-block;width:.9rem;height:.9rem;border-radius:2px;margin-right:.35rem}",
        "nav a{margin-right:1rem}",
        "section{margin-bottom:4rem;padding-top:1rem;border-top:2px solid #ddd}",
        "</style></head><body>",
    ]

    if len(sections) > 1:
        links = []
        for net, _results in sections:
            slug = html.escape(net.scenario.name.replace(" ", "-"))
            links.append(f"<a href='#{slug}'>{html.escape(net.scenario.name)}</a>")
        parts.append(f"<nav>{''.join(links)}</nav>")

    for net, results in sections:
        slug = html.escape(net.scenario.name.replace(" ", "-"))
        parts.append(f"<section id='{slug}'>")
        parts.extend(_scenario_section(net, results, level=1))
        parts.append("</section>")

    parts.append("</body></html>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def write_html(path: Path, net: Network, results: list[SimulationResult]) -> None:
    write_report_html(path, [(net, results)])
