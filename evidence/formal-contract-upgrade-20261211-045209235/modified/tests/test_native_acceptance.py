from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest


PRODUCT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eda_guard import AuthorizedChange, evaluate_gate, parse_netlist  # noqa: E402
from eda_guard.cli import make_report  # noqa: E402
from eda_guard.native_acceptance import validate_native_gate_report  # noqa: E402
from test_gate import (  # noqa: E402
    BASELINE_PATH, apply_explicit_pin_move, explicit_identity_map,
    fixture_contract, set_component_value,
)


class NativeAcceptanceTests(unittest.TestCase):
    """Report acceptance tests; these do not invoke native EDA or claim integration."""

    @classmethod
    def setUpClass(cls):
        raw = BASELINE_PATH.read_bytes()
        baseline = parse_netlist(raw, source_name=str(BASELINE_PATH))
        cls.baseline_sha256 = hashlib.sha256(raw).hexdigest()
        cls.reports = {}
        cls.candidate_hashes = {}
        cls.raw = raw
        for label in ("BASELINE", "MODIFIED", "ROLLBACK"):
            candidate_raw = set_component_value(raw, "R2", "1kΩ") if label == "MODIFIED" else raw
            candidate = parse_netlist(candidate_raw, source_name=f"synthetic acceptance {label}")
            gate = evaluate_gate(
                baseline, candidate, fixture_contract(),
                identity_map=explicit_identity_map(baseline, candidate),
                authorizations=[AuthorizedChange("R2", "Value", "10kΩ", "1kΩ")],
            )
            cls.reports[label] = make_report(gate, baseline=baseline, candidate=candidate)
            cls.candidate_hashes[label] = hashlib.sha256(candidate_raw).hexdigest()

    def validate(self, report, label="MODIFIED"):
        validate_native_gate_report(
            report, label, self.baseline_sha256, self.candidate_hashes[label],
        )

    def test_correct_three_state_reports_are_accepted(self):
        for label, report in self.reports.items():
            with self.subTest(label=label):
                self.validate(deepcopy(report), label)

    def test_native_export_profile_preserves_the_unauthorized_name_change(self):
        path = Path(__file__).parent / "fixtures/native-r2-value-name-report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        baseline_hash = report["sources"]["baseline"]["sha256"]
        candidate_hash = report["sources"]["candidate"]["sha256"]
        with self.assertRaises(ValueError):
            validate_native_gate_report(report, "MODIFIED", baseline_hash, candidate_hash)
        validate_native_gate_report(report, "MODIFIED", baseline_hash, candidate_hash,
                                    expect_native_name_change=True)

    def test_native_profile_still_requires_exact_changes_and_both_voltage_failures(self):
        path = Path(__file__).parent / "fixtures/native-r2-value-name-report.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        for mutation in ("name_value", "authorize_name", "missing_voltage", "extra_change"):
            report = deepcopy(original)
            if mutation == "name_value":
                report["comparison"]["changes"][0]["to_value"] = "2kΩ"
            elif mutation == "authorize_name":
                report["authorized_changes"].append(report["unauthorized_changes"].pop())
            elif mutation == "missing_voltage":
                report["candidate_rules"]["findings"].pop()
            else:
                report["comparison"]["changes"].append({"component": "R1", "field": "Value"})
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_native_gate_report(
                    report, "MODIFIED", report["sources"]["baseline"]["sha256"],
                    report["sources"]["candidate"]["sha256"], expect_native_name_change=True,
                )

    def test_reject_from_a_different_real_rule_is_not_accepted(self):
        baseline = parse_netlist(self.raw)
        candidate_raw = apply_explicit_pin_move(self.raw, "R2-1", "$1N2", "GND")
        candidate = parse_netlist(candidate_raw)
        gate = evaluate_gate(
            baseline, candidate, fixture_contract(),
            identity_map=explicit_identity_map(baseline, candidate),
            authorizations=[AuthorizedChange("R2", "pin.1.net", "$1N2", "GND")],
        )
        report = make_report(gate, baseline=baseline, candidate=candidate)
        self.assertEqual(report["status"], "REJECT")
        self.assertIn("TOPOLOGY_MISMATCH", {item["code"] for item in report["findings"]})
        with self.assertRaises(ValueError):
            validate_native_gate_report(
                report, "MODIFIED", self.baseline_sha256,
                hashlib.sha256(candidate_raw).hexdigest(),
            )

    def test_each_source_hash_must_match_the_independent_export_hash(self):
        for side in ("baseline", "candidate"):
            report = deepcopy(self.reports["MODIFIED"])
            report["sources"][side]["sha256"] = "0" * 64
            with self.subTest(side=side), self.assertRaisesRegex(ValueError, "sha256"):
                self.validate(report)

    def test_incorrect_or_non_finite_numbers_are_rejected(self):
        for side, key, bad in (
            ("baseline_rules", "nominal_output_v", "1.64"),
            ("candidate_rules", "nominal_output_v", "1.65"),
            ("candidate_rules", "r1_ohm", "9000"),
            ("candidate_rules", "r2_ohm", "2000"),
            ("candidate_rules", "worst_case_min_v", "NaN"),
            ("candidate_rules", "worst_case_max_v", "Infinity"),
        ):
            report = deepcopy(self.reports["MODIFIED"])
            report[side][key] = bad
            with self.subTest(side=side, key=key, value=bad), self.assertRaises(ValueError):
                self.validate(report)

    def test_wrong_status_or_exit_code_is_rejected(self):
        for label in self.reports:
            for key, bad in (("status", "BLOCKED"), ("exit_code", 3), ("exit_code", False)):
                report = deepcopy(self.reports[label])
                report[key] = bad
                with self.subTest(label=label, key=key, value=bad), self.assertRaises(ValueError):
                    self.validate(report, label)

    def test_missing_required_fields_fail_closed_with_value_error(self):
        for path in (
            ("schema",), ("sources", "candidate", "sha256"), ("comparison", "changes"),
            ("comparison", "unmatched_baseline"), ("authorized_changes",),
            ("unauthorized_changes",), ("unused_authorizations",), ("findings",),
            ("baseline_rules", "r1_ohm"), ("candidate_rules", "nominal_output_v"),
            ("candidate_rules", "observed_topology"),
        ):
            report = deepcopy(self.reports["MODIFIED"])
            parent = report
            for segment in path[:-1]:
                parent = parent[segment]
            del parent[path[-1]]
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.validate(report)

    def test_extra_or_wrong_change_is_rejected_even_with_expected_voltage_findings(self):
        for key in ("comparison", "authorized_changes", "unauthorized_changes"):
            report = deepcopy(self.reports["MODIFIED"])
            changes = report[key]["changes"] if key == "comparison" else report[key]
            changes.append({"component": "R1", "field": "Value"})
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.validate(report)
        report = deepcopy(self.reports["MODIFIED"])
        report["authorized_changes"][0]["to_value"] = "2kΩ"
        with self.assertRaises(ValueError):
            self.validate(report)

    def test_both_expected_voltage_findings_are_required_without_other_rejection_causes(self):
        for side in ("findings", "candidate_rules"):
            for remove in (True, False):
                report = deepcopy(self.reports["MODIFIED"])
                findings = report[side]["findings"] if side == "candidate_rules" else report[side]
                if remove:
                    findings.pop()
                else:
                    findings.append({"code": "TOPOLOGY_MISMATCH", "message": "Unrelated fault"})
                with self.subTest(side=side, remove=remove), self.assertRaises(ValueError):
                    self.validate(report)

    def test_clean_and_rollback_reports_require_no_changes_or_findings(self):
        for label in ("BASELINE", "ROLLBACK"):
            for key in ("findings", "authorized_changes"):
                report = deepcopy(self.reports[label])
                report[key].append({"code": "UNEXPECTED", "message": "Unrelated"})
                with self.subTest(label=label, key=key), self.assertRaises(ValueError):
                    self.validate(report, label)

    def test_incorrect_topology_and_duplicate_endpoint_are_rejected(self):
        report = deepcopy(self.reports["MODIFIED"])
        report["candidate_rules"]["observed_topology"]["GND"].append("R2-1")
        with self.assertRaises(ValueError):
            self.validate(report)

    def test_invalid_label_report_shape_and_expected_hash_fail_with_value_error(self):
        for report, label, baseline_hash, candidate_hash in (
            ({}, "UNKNOWN", self.baseline_sha256, self.candidate_hashes["MODIFIED"]),
            ([], "MODIFIED", self.baseline_sha256, self.candidate_hashes["MODIFIED"]),
            (self.reports["MODIFIED"], "MODIFIED", "bad", self.candidate_hashes["MODIFIED"]),
        ):
            with self.subTest(label=label, baseline_hash=baseline_hash), self.assertRaises(ValueError):
                validate_native_gate_report(report, label, baseline_hash, candidate_hash)


if __name__ == "__main__":
    unittest.main()
