from dataclasses import dataclass
from math import isfinite
from typing import Mapping, Optional, Protocol, Sequence, Tuple


@dataclass(frozen=True)
class Observation:
    """A versioned report available to the ground planner."""

    component: str
    status: str
    version: int
    observed_at_s: int


@dataclass(frozen=True)
class RepairAction:
    """A typed repair request to deliver and execute onboard."""

    component: str
    expected_version: int
    duration_s: int
    size_bytes: int


class RepairPolicy(Protocol):
    """Ground planning interface for custom policies and LLM-based adapters.

    Select component IDs to observe with scope(), then translate the received
    reports into a versioned action with choose(). The simulator handles contact
    timing, delivery, and onboard execution for every policy.
    """

    def scope(self, services: Sequence[str]) -> Tuple[str, ...]:
        """Return the components to observe for the given services."""
        ...

    def choose(
        self,
        observations: Mapping[str, Observation],
        affected_services: Sequence[str],
        available_at_s: int,
    ) -> Optional[RepairAction]:
        """Return one action supported by the available evidence, if any."""
        ...


class DependencyPolicy:
    """Prioritize a reported fault by the demand weight of dependent services."""

    def __init__(
        self,
        service_paths: Mapping[str, Sequence[str]],
        repair_duration_s: int,
        command_bytes: int,
        service_weights: Optional[Mapping[str, float]] = None,
    ):
        if (
            type(repair_duration_s) is not int or repair_duration_s <= 0
            or type(command_bytes) is not int or command_bytes <= 0
        ):
            raise ValueError("Repair duration and action size must be positive integers.")
        self._paths = {
            service: tuple(dict.fromkeys(path))
            for service, path in service_paths.items()
        }
        self._weights = dict(service_weights or {})
        if any(not isfinite(weight) or weight < 0 for weight in self._weights.values()):
            raise ValueError("Service weights must be finite and nonnegative.")
        self._repair_duration_s = repair_duration_s
        self._command_bytes = command_bytes

    def scope(self, services: Sequence[str]) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(
            component for service in services for component in self._paths[service]
        ))

    def choose(
        self,
        observations: Mapping[str, Observation],
        affected_services: Sequence[str],
        available_at_s: int,
    ) -> Optional[RepairAction]:
        demand = {}
        for service in dict.fromkeys(affected_services):
            weight = self._weights.get(service, 1.0)
            for component in self._paths[service]:
                demand[component] = demand.get(component, 0.0) + weight

        for component in sorted(demand, key=lambda name: (-demand[name], name)):
            report = observations.get(component)
            if (
                report is not None
                and report.component == component
                and report.status == "faulted"
                and report.observed_at_s <= available_at_s
            ):
                return RepairAction(
                    component=component,
                    expected_version=report.version,
                    duration_s=self._repair_duration_s,
                    size_bytes=self._command_bytes,
                )
        return None
