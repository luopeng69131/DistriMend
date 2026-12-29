"""Deterministic service, transport, and onboard repair simulation."""

import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .method import Observation, RepairAction, RepairPolicy
from .metrics import score
from .scenario import Scenario


@dataclass
class SimulationResult:
    summary: dict
    events: list
    tasks: list
    service_curve: list

    def write(self, directory):
        """Write one JSON summary and three CSV traces."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "summary.json").write_text(
            json.dumps(self.summary, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
        tables = (
            ("events.csv", self.events, ("time_s", "event", "subject", "detail")),
            ("tasks.csv", self.tasks, (
                "task_id", "service", "arrival_s", "due_s", "weight", "finished_s", "status", "on_time",
            )),
            ("service_curve.csv", self.service_curve, ("arrival_s", "demand_weight", "on_time_weight")),
        )
        for name, rows, columns in tables:
            with (directory / name).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)


@dataclass
class _Task:
    key: int
    service: str
    arrival: int
    due: int
    stage: int = 0
    state: str = "ready"
    attempt: int = 0
    finished: Optional[int] = None


@dataclass
class _Transfer:
    kind: str
    remaining: int
    value: object


class _Simulation:
    def __init__(self, scenario, policy):
        self.scenario = scenario
        self.policy = policy
        self.now = 0
        self.events = []
        self.future = defaultdict(list)
        self.tasks = []
        self.active = {}
        self.busy = dict.fromkeys(scenario.nodes, 0)
        self.link_free = defaultdict(int)
        self.version = dict.fromkeys(scenario.components, 0)
        self.status = dict.fromkeys(scenario.components, "healthy")
        self.contacts_starting = {entry.start_s: entry for entry in scenario.contacts}
        self.contacts_ending = {entry.end_s: entry for entry in scenario.contacts}
        self.contact = None
        self.transfer = None
        self.pending_action = None
        self.next_poll_at = 0
        self.service_misses = set()
        self.service_completed = dict.fromkeys(scenario.services, 0)
        self.faults = defaultdict(list)
        for fault in scenario.faults:
            self.faults[fault.at_s].append(fault.component)

    def log(self, event, subject, **detail):
        self.events.append(dict(
            time_s=self.now, event=event, subject=subject,
            detail=json.dumps(detail, separators=(",", ":"), sort_keys=True),
        ))

    def later(self, elapsed, callback, *args):
        self.future[self.now + elapsed].append((callback, args))

    def component(self, task):
        return self.scenario.services[task.service].stages[task.stage]

    def apply_fault(self, component):
        self.status[component] = "faulted"
        self.version[component] += 1
        node = self.scenario.components[component].node
        for task in self.active.values():
            if task.state == "running" and self.component(task) == component:
                self.busy[node] -= 1
                task.attempt += 1
                task.state = "ready"
        self.log("fault", component, version=self.version[component])

    def arrivals(self):
        for name, service in self.scenario.services.items():
            if service.start_s <= self.now < service.stop_s and (self.now - service.start_s) % service.interval_s == 0:
                task = _Task(len(self.tasks), name, self.now, self.now + service.deadline_s)
                self.tasks.append(task)
                self.active[task.key] = task

    def complete_stage(self, task, attempt):
        if task.state != "running" or task.attempt != attempt:
            return
        component = self.component(task)
        source = self.scenario.components[component].node
        self.busy[source] -= 1
        path = self.scenario.services[task.service].stages
        if task.stage == len(path) - 1:
            task.state = "completed"
            task.finished = self.now
            self.service_completed[task.service] += 1
            del self.active[task.key]
        else:
            task.stage += 1
            target = self.scenario.components[path[task.stage]].node
            task.state = "ready" if source == target else "waiting_link"

    @staticmethod
    def receive_intermediate(task):
        if task.state == "in_transit":
            task.state = "ready"

    def expire(self):
        for task in list(self.active.values()):
            if task.due > self.now:
                continue
            if task.state == "running":
                self.busy[self.scenario.components[self.component(task)].node] -= 1
            task.state = "deadline_missed"
            self.service_misses.add(task.service)
            del self.active[task.key]

    def dispatch(self):
        link = self.scenario.inter_satellite
        serialization = (link.payload_bytes + link.bytes_per_s - 1) // link.bytes_per_s
        for task in sorted(self.active.values(), key=lambda item: (item.due, item.key)):
            component = self.component(task)
            stage = self.scenario.components[component]
            if task.state == "waiting_link":
                previous = self.scenario.services[task.service].stages[task.stage - 1]
                pair = (self.scenario.components[previous].node, stage.node)
                if self.link_free[pair] > self.now:
                    continue
                self.link_free[pair] = self.now + serialization
                delay = serialization + link.delay_s
                if delay:
                    task.state = "in_transit"
                    self.later(delay, self.receive_intermediate, task)
                else:
                    task.state = "ready"
            if task.state == "ready" and self.status[component] == "healthy":
                if self.busy[stage.node] < self.scenario.nodes[stage.node]:
                    task.state = "running"
                    self.busy[stage.node] += 1
                    self.later(stage.work_s, self.complete_stage, task, task.attempt)

    def sample_evidence(self):
        blocked = {
            task.service for task in self.active.values()
            if task.state == "ready" and self.status[self.component(task)] != "healthy"
        }
        observed_stalls = blocked | self.service_misses
        affected = tuple(name for name in self.scenario.services if name in observed_stalls)
        if not affected:
            affected = tuple(self.scenario.services)
        scope = tuple(dict.fromkeys(self.policy.scope(affected)))
        if any(name not in self.scenario.components for name in scope):
            raise ValueError("The policy requested an unknown component")
        observations = {
            name: Observation(name, self.status[name], self.version[name], self.now) for name in scope
        }
        self.log("evidence_sampled", "ground", components=scope, affected=affected,
                 blocked=sorted(blocked), completed=self.service_completed)
        self.service_misses.clear()
        return _Transfer(
            "evidence", max(1, len(observations)) * self.scenario.maintenance.observation_bytes,
            (observations, affected),
        )

    def deliver(self):
        transfer = self.transfer
        self.transfer = None
        if transfer.kind == "evidence":
            observations, affected = transfer.value
            self.log("evidence_received", "ground", components=tuple(observations), affected=affected)
            action = self.policy.choose(observations, affected, self.now)
            if action is not None:
                if (
                    not isinstance(action, RepairAction)
                    or action.component not in self.scenario.components
                    or type(action.expected_version) is not int or action.expected_version < 0
                    or type(action.duration_s) is not int or action.duration_s <= 0
                    or type(action.size_bytes) is not int or action.size_bytes <= 0
                ):
                    raise ValueError("The policy returned an invalid repair action")
                self.pending_action = (self.now + self.scenario.maintenance.analysis_s, action)
            self.next_poll_at = self.now + self.scenario.maintenance.poll_interval_s
        else:
            action = transfer.value
            self.log("repair_delivered", action.component, version=action.expected_version)
            self.accept(action)

    def accept(self, action):
        component = action.component
        if self.status[component] != "faulted" or self.version[component] != action.expected_version:
            self.log("repair_rejected", component, status=self.status[component],
                     version=self.version[component], expected_version=action.expected_version)
            return
        self.status[component] = "repairing"
        self.log("repair_started", component, version=action.expected_version)
        self.later(action.duration_s, self.finish_repair, action)

    def finish_repair(self, action):
        component = action.component
        if self.version[component] != action.expected_version:
            self.log("repair_superseded", component, version=action.expected_version)
            return
        self.status[component] = "healthy"
        self.version[component] += 1
        self.log("repair_completed", component, ground_contact=self.contact is not None)

    def move_transfer(self):
        if self.contact is None or self.policy is None:
            return
        if self.transfer is None:
            if self.pending_action is not None:
                ready, action = self.pending_action
                if self.now < ready:
                    return
                self.pending_action = None
                self.transfer = _Transfer("repair", action.size_bytes, action)
                self.log("repair_upload_started", action.component, bytes=action.size_bytes)
            elif self.now >= self.next_poll_at:
                self.transfer = self.sample_evidence()
            else:
                return
        self.transfer.remaining = max(0, self.transfer.remaining - self.contact.bytes_per_s)
        if self.transfer.remaining == 0:
            self.later(1, self.deliver)

    def run(self):
        for self.now in range(self.scenario.horizon_s + 1):
            if self.now in self.contacts_ending:
                self.contact = None
                self.log("contact_closed", "ground")
                if self.transfer and self.transfer.remaining:
                    self.log("transfer_paused", self.transfer.kind, remaining_bytes=self.transfer.remaining)
            if self.now in self.contacts_starting:
                self.contact = self.contacts_starting[self.now]
                self.log("contact_opened", "ground", bytes_per_s=self.contact.bytes_per_s)
            for component in self.faults.get(self.now, ()):
                self.apply_fault(component)
            for callback, args in self.future.pop(self.now, []):
                callback(*args)
            self.expire()
            if self.now < self.scenario.horizon_s:
                self.arrivals()
                self.move_transfer()
                self.dispatch()

        rows = [{
            "task_id": task.key, "service": task.service, "arrival_s": task.arrival, "due_s": task.due,
            "weight": self.scenario.services[task.service].weight, "finished_s": task.finished,
            "status": task.state if task.state in ("completed", "deadline_missed") else "unfinished",
            "on_time": task.state == "completed",
        } for task in self.tasks]
        summary, curve = score(self.scenario, rows)
        return SimulationResult(summary, self.events, rows, curve)


def run_simulation(scenario: Scenario, policy: Optional[RepairPolicy] = None) -> SimulationResult:
    """Run a scenario with a supplied ground policy. None runs without repair."""
    return _Simulation(scenario, policy).run()
