import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from distrimend import DependencyPolicy, load_scenario, run_simulation
from distrimend.scenario import Contact, Fault


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "two_services.json"


class SimulatorTest(unittest.TestCase):
    def setUp(self):
        self.scenario = load_scenario(EXAMPLE)

    def run_policy(self, scenario=None):
        scenario = scenario or self.scenario
        policy = DependencyPolicy(
            {name: service.stages for name, service in scenario.services.items()},
            scenario.maintenance.repair_duration_s,
            scenario.maintenance.command_bytes,
            {name: service.weight for name, service in scenario.services.items()},
        )
        return run_simulation(scenario, policy)

    def test_demo_repairs_after_contact_and_reduces_loss(self):
        repaired = self.run_policy()
        baseline = run_simulation(self.scenario)
        steps = [row for row in repaired.events if row["event"] in ("repair_started", "repair_completed")]
        self.assertEqual([row["time_s"] for row in steps], [12, 18])
        self.assertFalse(json.loads(steps[-1]["detail"])["ground_contact"])
        self.assertEqual(repaired.summary["loss_weight"], 6)
        self.assertEqual(baseline.summary["loss_weight"], 42)
        self.assertTrue(repaired.summary["terminal_service_stable"])
        self.assertIsNone(baseline.summary["stable_recovery_s"])

    def test_incomplete_upload_waits_for_contact_to_resume(self):
        scenario = replace(
            self.scenario,
            contacts=(Contact(8, 12, 128), Contact(23, 30, 128)),
            maintenance=replace(self.scenario.maintenance, command_bytes=200),
        )
        events = self.run_policy(scenario).events
        self.assertTrue(any(row["event"] == "transfer_paused" and row["subject"] == "repair" for row in events))
        self.assertEqual([row["time_s"] for row in events if row["event"] == "repair_started"], [24])

    def test_onboard_rejects_stale_version(self):
        scenario = replace(self.scenario, faults=self.scenario.faults + (Fault("queue", 11),))
        events = self.run_policy(scenario).events
        self.assertEqual([row["time_s"] for row in events if row["event"] == "repair_rejected"], [12])
        self.assertTrue(any(row["event"] == "repair_completed" for row in events))

    def test_new_fault_supersedes_active_repair(self):
        scenario = replace(self.scenario, faults=self.scenario.faults + (Fault("queue", 14),))
        events = self.run_policy(scenario).events
        self.assertEqual([row["time_s"] for row in events if row["event"] == "repair_superseded"], [18])

    def test_inter_satellite_capacity_can_block_service(self):
        scenario = replace(
            self.scenario, faults=(),
            inter_satellite=replace(self.scenario.inter_satellite, bytes_per_s=1),
        )
        self.assertEqual(run_simulation(scenario).summary["loss_pct"], 100)

    def test_contact_input_rejects_overlap(self):
        data = json.loads(EXAMPLE.read_text())
        data.pop("contacts_csv")
        data["contacts"] = [
            {"start_s": 2, "end_s": 5, "bytes_per_s": 10},
            {"start_s": 4, "end_s": 6, "bytes_per_s": 10},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "nonoverlapping"):
                load_scenario(path)


if __name__ == "__main__":
    unittest.main()
