"""Demand-weighted service loss and per-service stable recovery."""

import math


def _windows(demand, on_time, width, minimum):
    total = sum(demand[:width])
    good = sum(on_time[:width])
    for start in range(len(demand) - width + 1):
        if start:
            end = start + width - 1
            total += demand[end] - demand[start - 1]
            good += on_time[end] - on_time[start - 1]
        yield total > 0 and good / total >= minimum


def score(scenario, tasks):
    """Score modeled results against arrivals and their original deadlines."""
    horizon = scenario.horizon_s
    width = scenario.stable_window_s
    demand = {service: [0] * horizon for service in scenario.services}
    on_time = {service: [0] * horizon for service in scenario.services}
    for row in tasks:
        key, tick = row["service"], row["arrival_s"]
        demand[key][tick] += 1
        if row["on_time"]:
            on_time[key][tick] += 1

    windows = zip(*(
        _windows(demand[service], on_time[service], width, scenario.stable_quality)
        for service in scenario.services
    ))
    stable = [all(batch) for batch in windows]
    last_fault = max((fault.at_s for fault in scenario.faults), default=0)
    stable_start = next((tick for tick in range(last_fault, len(stable)) if stable[tick]), None)
    lost = math.fsum(row["weight"] for row in tasks if not row["on_time"])
    total = math.fsum(row["weight"] for row in tasks)
    summary = {
        "scenario": scenario.name,
        "horizon_s": horizon,
        "total_tasks": len(tasks),
        "on_time_tasks": sum(row["on_time"] for row in tasks),
        "demand_weight": total,
        "loss_weight": lost,
        "loss_pct": 100.0 * lost / total,
        "recovery_origin_s": last_fault,
        "stable_recovery_s": None if stable_start is None else stable_start - last_fault,
        "terminal_service_stable": stable[-1],
    }
    curve = [{
        "arrival_s": tick,
        "demand_weight": math.fsum(bins[tick] * scenario.services[name].weight for name, bins in demand.items()),
        "on_time_weight": math.fsum(bins[tick] * scenario.services[name].weight for name, bins in on_time.items()),
    } for tick in range(horizon)]
    return summary, curve
