"""Command line for running a single public simulator scenario."""

import argparse
import json
import sys

from . import DependencyPolicy, load_scenario, run_simulation


def main():
    parser = argparse.ArgumentParser(prog="python -m distrimend")
    command = parser.add_subparsers(dest="command", required=True)
    run = command.add_parser("run", help="simulate a single scenario")
    run.add_argument("scenario", help="scenario JSON file")
    run.add_argument("--out", required=True, help="output directory")
    run.add_argument("--policy", choices=("dependency", "none"), default="dependency")
    args = parser.parse_args()
    try:
        scenario = load_scenario(args.scenario)
        policy = None
        if args.policy == "dependency":
            policy = DependencyPolicy(
                {name: service.stages for name, service in scenario.services.items()},
                scenario.maintenance.repair_duration_s,
                scenario.maintenance.command_bytes,
                {name: service.weight for name, service in scenario.services.items()},
            )
        result = run_simulation(scenario, policy)
        result.write(args.out)
    except (ValueError, OSError) as error:
        parser.exit(2, f"distrimend: {error}\n")
    json.dump(result.summary, sys.stdout, indent=2, allow_nan=False)
    print()


if __name__ == "__main__":
    main()
