# Scenarios and Python API

The simulator uses integer seconds. Define the satellite roles, services, faults, and maintenance conditions in a scenario JSON file. Use its contact schedule to replay the same workload under different repair policies. The example inputs are small, original synthetic fixtures.

## Scenario inputs

Start with [two_services.json](../examples/two_services.json).

| Field | Format and meaning |
| --- | --- |
| name, horizon_s | A display name and the episode duration. An episode starts at 0 and emits demand before horizon_s. |
| nodes | Map from satellite identifier to the number of parallel stage workers. |
| components | Map from component identifier to its node and positive integer work_s per task. A shared queue can be a component on several routes. |
| services | Map from service identifier to a nonempty ordered list of stages, an arrival interval_s, and a relative deadline_s. Optional start_s and stop_s define a half-open arrival interval and default to 0 and horizon_s. The positive weight defaults to 1. |
| inter_satellite | A common bytes_per_s, payload_bytes per cross-satellite handoff, and propagation delay_s. Each ordered pair of distinct nodes has its own serialization capacity. |
| faults | Optional array of component and at_s entries. A fault blocks new work at its stage and interrupts attempts already running there. |
| contacts_csv or contacts | An optional CSV path relative to the scenario, or inline objects with the same three fields. |
| maintenance | Optional overrides for poll_interval_s (4 in the demo), analysis_s, observation_bytes per report, repair_duration_s, and command_bytes. Defaults are 3 s, 1 s, 48 bytes, 5 s, and 96 bytes, respectively. |
| stable_window_s, stable_quality | Confirmation window (10 s or the horizon if shorter) and the required on-time fraction separately for each service (0.95 by default). |

See [contacts.csv](../examples/contacts.csv) for the header and row format. The loader sorts rows by start_s and checks for nonoverlapping windows inside the episode. Each opening includes start_s and excludes end_s. A transfer can finish at an interval boundary using bytes already sent. A partial transfer resumes in the next contact window. This interface can replay window lists derived from orbital geometry or an external contact trace after converting their times to elapsed seconds and rates to bytes per second.

## Execution model

A task traverses the stages of its service in sequence. Stage workers and each directed link serve ready tasks by earliest deadline, with arrival order breaking ties. Link serialization time rounds up to the next second, and propagation delay adds to the handoff time. A stage fault holds tasks at that stage. A repair can release that work while the task's deadline remains active. An injected fault at a tick takes effect before completions at that tick. A successful task may finish exactly at its deadline.

During a ground contact, the interface samples the dependencies of stalled service paths using task progress. When no stall is visible, it polls the configured paths. The ground policy selects an action from received snapshots. Simulated analysis time passes before upload. The same maintenance channel carries snapshots and commands. The executor checks the observed component version after complete delivery and starts local work; a new fault can supersede a pending repair. Further polls report current stall and component state. These actions change simulator state through a typed interface.

The model uses logical satellites, direct logical inter-satellite paths, and precomputed ground windows. A single request occupies one worker at a time, and the execution model treats successful completion of its last stage as a single valid result. All timing uses the simulation clock, including the configured analysis delay for an injected policy.

## Results

- **summary.json** reports demand-weighted loss. Each arrival with no completed result by its deadline contributes its service weight. At the episode horizon, outstanding requests count as lost; end arrivals early enough to include the deadline tail when comparing scenarios.
- **events.csv** records contact, fault, observation, and repair transitions. The detail column is JSON. Use repair_started and repair_completed for the onboard action interval and contact_closed to locate the ground contact boundary.
- **tasks.csv** records every arrival, due time, completion time when available, and outcome.
- **service_curve.csv** aggregates demand and successful outcomes by **arrival** second. Every row represents a cohort; a task in that cohort may finish later.

Stable recovery reports the first populated confirmation window in which every service meets the threshold. Its timestamp is the start of the arrival cohort, measured from the last scheduled fault (or zero for a healthy run). This is a retrospective service metric; queued requests can still meet their deadlines after the onboard action finishes. The terminal flag applies the same test to the final window of the episode.

## Extend the ground policy

Implement [RepairPolicy](../distrimend/method.py) to choose which dependencies to inspect and how to translate received observations into a versioned RepairAction. The included DependencyPolicy ranks faulted components by the weighted demand of the affected services that use them.

~~~python
from distrimend import DependencyPolicy, load_scenario, run_simulation

scenario = load_scenario("examples/two_services.json")
policy = DependencyPolicy(
    {name: service.stages for name, service in scenario.services.items()},
    scenario.maintenance.repair_duration_s,
    scenario.maintenance.command_bytes,
    {name: service.weight for name, service in scenario.services.items()},
)
result = run_simulation(scenario, policy=policy)
result.write("runs/custom")
print(result.summary["loss_pct"])
~~~

A custom agent can map the observed state to a RepairAction in choose. The interface provides component status, component version, observation time, and affected service identifiers. The simulator applies the configured transport and timing rules uniformly to each policy. Use policy=None for the same episode without repairs.

## Materials

The background and framework illustrations are original DistriMend project figures. The JSON and contact CSV were created for the runnable example. The Python package uses the standard library.
