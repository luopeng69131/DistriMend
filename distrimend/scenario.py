"""Read and validate the public JSON scenario and contact CSV formats."""

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple


@dataclass(frozen=True)
class Contact:
    start_s: int
    end_s: int
    bytes_per_s: int


@dataclass(frozen=True)
class Component:
    node: str
    work_s: int


@dataclass(frozen=True)
class Service:
    stages: Tuple[str, ...]
    interval_s: int
    deadline_s: int
    weight: float
    start_s: int
    stop_s: int


@dataclass(frozen=True)
class Fault:
    component: str
    at_s: int


@dataclass(frozen=True)
class InterSatellite:
    bytes_per_s: int
    payload_bytes: int
    delay_s: int


@dataclass(frozen=True)
class Maintenance:
    poll_interval_s: int = 3
    analysis_s: int = 1
    observation_bytes: int = 48
    repair_duration_s: int = 5
    command_bytes: int = 96


@dataclass(frozen=True)
class Scenario:
    name: str
    horizon_s: int
    stable_window_s: int
    stable_quality: float
    nodes: Dict[str, int]
    components: Dict[str, Component]
    services: Dict[str, Service]
    inter_satellite: InterSatellite
    maintenance: Maintenance
    faults: Tuple[Fault, ...]
    contacts: Tuple[Contact, ...]


def _fields(value, name, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"{name}: missing fields {sorted(missing)}, unknown fields {sorted(extra)}")
    return value


def _integer(value, name, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def _positive(value, name):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return float(value)


def _mapping(value, name):
    if not isinstance(value, dict) or not value or any(not key.strip() for key in value):
        raise ValueError(f"{name} must be a nonempty mapping with nonempty identifiers")
    return value


def _rows(value, name):
    if not isinstance(value, list):
        raise ValueError(f"{name} must be an array")
    return value


def _contact(row):
    fields = ("start_s", "end_s", "bytes_per_s")
    _fields(row, "contact", fields)
    return Contact(*(_integer(row[key], key, int(key != "start_s")) for key in fields))


def _contacts(raw, directory, horizon):
    if "contacts" in raw and "contacts_csv" in raw:
        raise ValueError("Specify contacts or contacts_csv")
    if "contacts_csv" in raw:
        path = raw["contacts_csv"]
        if not isinstance(path, str) or not path.strip():
            raise ValueError("contacts_csv must name a CSV file")
        with (directory / path).open(encoding="utf-8", newline="") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames != ["start_s", "end_s", "bytes_per_s"]:
                raise ValueError("contact CSV header must be start_s,end_s,bytes_per_s")
            rows = []
            for row in reader:
                try:
                    rows.append({key: int(value) for key, value in row.items()})
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"contact CSV line {reader.line_num} needs three integers") from exc
    else:
        rows = _rows(raw.get("contacts", []), "contacts")
    contacts = sorted(map(_contact, rows), key=lambda entry: entry.start_s)
    end = 0
    for contact in contacts:
        if not end <= contact.start_s < contact.end_s <= horizon:
            raise ValueError("contacts must be nonoverlapping intervals within the horizon")
        end = contact.end_s
    return tuple(contacts)


def load_scenario(path) -> Scenario:
    """Load a scenario from JSON, resolving relative CSV paths beside it."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = _fields(
        data, "scenario",
        ("name", "horizon_s", "nodes", "components", "services", "inter_satellite"),
        ("stable_window_s", "stable_quality", "maintenance", "faults", "contacts", "contacts_csv"),
    )
    name = raw["name"]
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a nonempty string")
    horizon = _integer(raw["horizon_s"], "horizon_s")
    window = _integer(raw.get("stable_window_s", min(10, horizon)), "stable_window_s")
    quality = _positive(raw.get("stable_quality", 0.95), "stable_quality")
    if window > horizon or quality > 1:
        raise ValueError("stable_window_s must fit the horizon and stable_quality must be <= 1")
    nodes = {node: _integer(slots, f"{node} slots") for node, slots in _mapping(raw["nodes"], "nodes").items()}
    components = {}
    for key, row in _mapping(raw["components"], "components").items():
        _fields(row, f"component {key}", ("node", "work_s"))
        node = row["node"]
        if not isinstance(node, str) or node not in nodes:
            raise ValueError(f"{key} must be placed on a configured node")
        components[key] = Component(node, _integer(row["work_s"], f"{key} work_s"))

    services = {}
    for key, row in _mapping(raw["services"], "services").items():
        _fields(row, f"service {key}", ("stages", "interval_s", "deadline_s"), ("weight", "start_s", "stop_s"))
        stages = _rows(row["stages"], f"{key} stages")
        if not stages or any(not isinstance(stage, str) or stage not in components for stage in stages):
            raise ValueError(f"{key} needs a route of configured components")
        start = _integer(row.get("start_s", 0), f"{key} start_s", 0)
        stop = _integer(row.get("stop_s", horizon), f"{key} stop_s")
        if not start < stop <= horizon:
            raise ValueError(f"{key} arrivals must be inside the horizon")
        services[key] = Service(
            tuple(stages), _integer(row["interval_s"], f"{key} interval_s"),
            _integer(row["deadline_s"], f"{key} deadline_s"),
            _positive(row.get("weight", 1), f"{key} weight"), start, stop,
        )

    faults = set()
    for row in _rows(raw.get("faults", []), "faults"):
        _fields(row, "fault", ("component", "at_s"))
        component = row["component"]
        at = _integer(row["at_s"], "fault at_s", 0)
        if not isinstance(component, str) or component not in components or at >= horizon:
            raise ValueError("each fault must target a configured component inside the horizon")
        fault = Fault(component, at)
        if fault in faults:
            raise ValueError(f"duplicate fault for {component} at {at}")
        faults.add(fault)

    link = _fields(raw["inter_satellite"], "inter_satellite", ("bytes_per_s", "payload_bytes", "delay_s"))
    inter_satellite = InterSatellite(
        _integer(link["bytes_per_s"], "inter_satellite bytes_per_s"),
        _integer(link["payload_bytes"], "inter_satellite payload_bytes", 0),
        _integer(link["delay_s"], "inter_satellite delay_s", 0),
    )
    maintenance = _fields(
        raw.get("maintenance", {}), "maintenance", (), Maintenance.__dataclass_fields__,
    )
    return Scenario(
        name, horizon, window, quality, nodes, components, services, inter_satellite,
        Maintenance(**{
            key: _integer(value, f"maintenance {key}", int(key != "analysis_s"))
            for key, value in maintenance.items()
        }),
        tuple(sorted(faults, key=lambda fault: (fault.at_s, fault.component))),
        _contacts(raw, path.parent, horizon),
    )
