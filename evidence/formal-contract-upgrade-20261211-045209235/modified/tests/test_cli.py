from __future__ import annotations

import json
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PRODUCT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PRODUCT_ROOT.parent
BASELINE = PROJECT_ROOT / "evidence" / "baseline-final" / "divider.net"
CONTRACT = PRODUCT_ROOT / "cases" / "divider_contract.json"
IDENTITY = PRODUCT_ROOT / "cases" / "identity-baseline.json"
AUTHORIZATION = PRODUCT_ROOT / "cases" / "authorization-empty.json"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_gate import apply_explicit_pin_move, set_component_value  # noqa: E402


def run_cli(*extra_args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "eda_guard", *extra_args],
        cwd=PRODUCT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


class ReplayCliTests(unittest.TestCase):
    def base_args(self, baseline: Path, candidate: Path) -> list[str]:
        return [
            "--baseline", str(baseline),
            "--candidate", str(candidate),
            "--contract", str(CONTRACT),
            "--identity", str(IDENTITY),
            "--authorization", str(AUTHORIZATION),
        ]

    def test_real_baseline_replay_writes_hash_bound_pass_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            report_path = Path(temporary) / "baseline-report.json"
            result = run_cli(*self.base_args(BASELINE, BASELINE), "--pretty", "--output", str(report_path))

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["schema"], "eda_guard.report/v1")
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["baseline_rules"]["nominal_output_v"], "1.65")
            self.assertEqual(report["candidate_rules"]["nominal_output_v"], "1.65")
            self.assertEqual(report["sources"]["baseline"]["sha256"], report["sources"]["candidate"]["sha256"])
            self.assertEqual(report["contracts"]["baseline"], report["contracts"]["candidate"])
            self.assertEqual(report["contracts"]["candidate"]["sha256"],
                             hashlib.sha256(CONTRACT.read_bytes()).hexdigest())
            self.assertFalse(report["scope"]["native_eda_checks"])

    def test_bad_input_returns_distinct_input_error_without_fallback(self):
        result = run_cli(
            "--baseline", str(BASELINE),
            "--candidate", str(BASELINE.with_name("does-not-exist.net")),
            "--contract", str(CONTRACT),
            "--identity", str(IDENTITY),
        )
        self.assertEqual(result.returncode, 4)
        self.assertEqual(result.stdout, "")
        self.assertIn("eda_guard input error:", result.stderr)

    def test_malformed_contract_is_an_input_error_not_a_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            malformed = Path(temporary) / "contract.json"
            malformed.write_text(json.dumps({
                "input_voltage_v": "3.3",
                "expected_topology": {"OUT": "R1-2"},
            }), encoding="utf-8")
            args = self.base_args(BASELINE, BASELINE)
            args[args.index(str(CONTRACT))] = str(malformed)

            result = run_cli(*args)

        self.assertEqual(result.returncode, 4)
        self.assertEqual(result.stdout, "")
        self.assertIn("Contract is missing fields", result.stderr)

    def test_synthetic_authorized_value_change_is_rejected_with_json_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            temp = Path(temporary)
            candidate = temp / "synthetic-r2-1k.net"
            candidate.write_bytes(set_component_value(BASELINE.read_bytes(), "R2", "1kΩ"))
            authorization = temp / "authorization.json"
            authorization.write_text(json.dumps({"authorizations": [{
                "component": "R2", "field": "Value",
                "from_value": "10kΩ", "to_value": "1kΩ",
            }]}), encoding="utf-8")

            result = run_cli(*self.base_args(BASELINE, candidate), "--authorization", str(authorization))

            self.assertEqual(result.returncode, 2, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "REJECT")
            self.assertEqual(report["candidate_rules"]["nominal_output_v"], "0.3")
            self.assertEqual(len(report["authorized_changes"]), 1)
            self.assertIn("NOMINAL_OUTPUT_OUT_OF_RANGE",
                          {finding["code"] for finding in report["findings"]})

    def test_synthetic_authorized_pin_move_is_rejected_by_topology_contract(self):
        with tempfile.TemporaryDirectory() as temporary:
            temp = Path(temporary)
            candidate = temp / "synthetic-r2-pin-move.net"
            candidate.write_bytes(apply_explicit_pin_move(
                BASELINE.read_bytes(), "R2-1", "$1N2", "GND"
            ))
            authorization = temp / "authorization.json"
            authorization.write_text(json.dumps({"authorizations": [{
                "component": "R2", "field": "pin.1.net",
                "from_value": "$1N2", "to_value": "GND",
            }]}), encoding="utf-8")

            result = run_cli(*self.base_args(BASELINE, candidate), "--authorization", str(authorization))

            self.assertEqual(result.returncode, 2, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "REJECT")
            self.assertEqual(len(report["authorized_changes"]), 1)
            self.assertIn("TOPOLOGY_MISMATCH",
                          {finding["code"] for finding in report["findings"]})

    def test_explicit_baseline_contract_binds_both_requirement_files_and_keeps_old_default(self):
        """Real legacy exports exercise interface behavior, not valid part replacement."""
        with tempfile.TemporaryDirectory() as temporary:
            temp = Path(temporary)
            new_contract = temp / "new-output-contract.json"
            data = json.loads(CONTRACT.read_text(encoding="utf-8"))
            data.update(nominal_min_v="0.29", nominal_max_v="0.31",
                        worst_case_min_v="0.29", worst_case_max_v="0.31")
            new_contract.write_text(json.dumps(data), encoding="utf-8")
            authorization = temp / "name-value-authorization.json"
            authorization.write_text(json.dumps({"authorizations": [{
                "component": "R2", "field": field,
                "from_value": "10kΩ", "to_value": "1kΩ",
            } for field in ("Name", "Value")]}), encoding="utf-8")
            args = self.base_args(PROJECT_ROOT / "transaction/BASELINE/divider.net",
                                  PROJECT_ROOT / "transaction/MODIFIED/divider.net")
            args[args.index(str(CONTRACT))] = str(new_contract)
            args[args.index(str(AUTHORIZATION))] = str(authorization)
            old_default = run_cli(*args)
            self.assertEqual(old_default.returncode, 3, old_default.stderr)
            self.assertEqual(json.loads(old_default.stdout)["status"], "BLOCKED")

            result = run_cli(*args, "--baseline-contract", str(CONTRACT))
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["findings"], [])
            self.assertEqual(report["baseline_rules"]["status"], "PASS")
            self.assertEqual(report["baseline_rules"]["nominal_output_v"], "1.65")
            self.assertEqual(report["candidate_rules"]["nominal_output_v"], "0.3")
            self.assertEqual(report["contracts"], {
                "baseline": {"name": str(CONTRACT), "sha256": hashlib.sha256(CONTRACT.read_bytes()).hexdigest()},
                "candidate": {"name": str(new_contract), "sha256": hashlib.sha256(new_contract.read_bytes()).hexdigest()},
            })

    def test_missing_explicit_baseline_contract_is_an_input_error(self):
        result = run_cli(*self.base_args(BASELINE, BASELINE),
                         "--baseline-contract", str(CONTRACT.with_name("does-not-exist.json")))
        self.assertEqual(result.returncode, 4)
        self.assertEqual(result.stdout, "")
        self.assertIn("eda_guard input error:", result.stderr)


if __name__ == "__main__":
    unittest.main()
