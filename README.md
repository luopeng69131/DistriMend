<div align="center">

# DistriMend

**Runtime repair for distributed computing services in orbit**

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Simulator](#simulator) · [Scenario and Python API](docs/scenarios.md)

<p><img src="assets/orbital-services.jpg" width="760" alt="Distributed workloads running across satellites with intermittent ground contact"></p>

</div>

## Why DistriMend?

An orbital cluster can split a computing request across several satellites. When a shared queue, worker, or state dependency stalls, the delay propagates to tasks on other spacecraft. A short ground contact gives the maintenance team a limited opportunity to collect evidence and deliver a repair. Tasks can still advance in orbit after that contact closes.

DistriMend connects ground-side planning with onboard repair execution. This repository provides a deterministic, discrete-time simulator for experimenting with distributed service recovery under intermittent contact. Configure placement, traffic, faults, and link capacity to measure how different repair decisions affect service continuity.

## How it works

<div align="center">
<p><img src="assets/framework.jpg" width="760" alt="DistriMend ground agent, shared maintenance interface, and onboard executors"></p>
<sub>Ground planning uses dependency evidence to prepare repairs that onboard executors can complete across contact gaps.</sub>
</div>

1. **Organize evidence.** Scope the observations available to the ground planner to the affected task and service dependencies.
2. **Plan and deliver.** A ground policy selects a typed repair command. The shared interface accounts for observation and command delivery within the available contact budget.
3. **Execute onboard.** The affected executor checks the command against its local state and version, then applies the repair. A delivered command can continue executing after the link closes.
4. **Check service progress.** Later polls use observed stalls to scope a new batch of component reports for follow-up repair.

The [policy interface](distrimend/method.py) exposes the decision point for a rule-based planner or an LLM agent. The simulator demo uses a dependency-aware reference policy and runs with Python’s standard library.

## Quick start

Use Python 3.8 or later.

```bash
git clone https://github.com/luopeng69131/DistriMend.git
cd DistriMend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m distrimend run examples/two_services.json --out runs/demo
```

The [example scenario](examples/two_services.json) defines two pipelines that share a queue on another satellite. A queue fault blocks both routes. The [contact schedule](examples/contacts.csv) makes the next repair opportunity brief enough for onboard work to finish after ground contact closes. The simulator writes four files under `runs/demo/`.

| Artifact | What to inspect |
| --- | --- |
| `summary.json` | Weighted service loss, stable recovery time, and terminal service status |
| `events.csv` | Timeline of faults, contact activity, and repair events |
| `tasks.csv` | Per-task execution and service outcomes |
| `service_curve.csv` | Weighted demand and on-time outcomes grouped by task arrival time |

Replay the same inputs with repairs disabled to see the effect on cumulative service loss and the service curve.

```bash
python -m distrimend run examples/two_services.json --policy none --out runs/no-repair
```

The example reduces weighted service loss from **95.45%** without repair to **13.64%** with repair. The repair starts at 12 s and completes at 18 s, five seconds after ground contact ends.

## Simulator

The scenario is a JSON file with a reference to a contact CSV, resolved relative to the JSON file. It describes logical stages and resources on each satellite, communication between them, and how ground maintenance interacts with ongoing work.

| Configure | What you can explore |
| --- | --- |
| Stage routes, compute slots, and work per stage | How placement and contention shape the effect of a stalled service |
| Periodic arrivals, deadlines, and service weights | Which workloads lose service while repairs are pending |
| Contact windows, shared contact bandwidth, and evidence polling | How much time and capacity are available for observation and command delivery |
| Directed inter-satellite bandwidth and latency | How a common capacity and delay per directed link affect task handoffs |
| Fault times and repair costs | When disruptions occur and how long the onboard actions take |
| Stable-window length and service threshold | How sustained progress is measured after recovery |

In the summary, `demand_weight` describes weighted demand and `loss_weight` describes the weighted loss. `loss_pct` expresses that loss as a percentage of demand. `stable_recovery_s` is measured from the last scheduled fault and is `null` when stable recovery has not been confirmed. `terminal_service_stable` records the final stability status.

Start by copying the [example JSON](examples/two_services.json) and its [contact CSV](examples/contacts.csv). The [scenario and Python API guide](docs/scenarios.md) describes the input fields and how to run a scenario from your own code.

## Build on DistriMend

- **Test a repair strategy.** Implement the [ground policy interface](distrimend/method.py) and pass it to `run_simulation(scenario, policy=...)`.
- **Compare operating conditions.** Change contact windows, workload demand, or link capacities and compare the output service curves.
- **Study the repair timeline.** Align service loss with observation, dispatch, and onboard execution events to see where useful time was spent.

Contributions to the simulator and examples are welcome. See the [license](LICENSE).
