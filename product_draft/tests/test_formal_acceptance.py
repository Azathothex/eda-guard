"""Synthetic report unit tests; no native EDA or physical verification runs.

All candidate edits below occur in memory.  The property authorization fixture
is a fixed synthetic reference, never derived from a report being accepted.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest


PRODUCT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eda_guard import AuthorizedChange, evaluate_gate, parse_netlist  # noqa: E402
from eda_guard.cli import make_report  # noqa: E402
from eda_guard.formal_acceptance import validate_formal_report  # noqa: E402
from test_gate import (  # noqa: E402
    BASELINE_PATH, apply_explicit_pin_move, explicit_identity_map,
    fixture_contract, rename_net,
)


# Synthetic values are intentional: this is not a component-library or BOM test.
FROZEN_AUTHORIZATIONS = [
    {"component": "R2", "field": "Value", "from_value": "10kΩ", "to_value": "1kΩ"},
    {"component": "R2", "field": "Name", "from_value": "10kΩ", "to_value": "1kΩ"},
    {"component": "R2", "field": "Manufacturer Part",
     "from_value": "0603WAF1002T5E", "to_value": "SYNTHETIC-1K-PART"},
    {"component": "R2", "field": "Supplier Part",
     "from_value": "C25804", "to_value": "SYNTHETIC-1K-SUPPLIER"},
]
LABELS = ("CG-001", "CG-002", "CG-003-CLEAN", "CG-003-MISWIRE", "ROLLBACK")


def _property_candidate(raw: bytes) -> bytes:
    text = raw.decode("utf-8-sig").replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    parsed = parse_netlist(text)
    lines = text.splitlines(keepends=True)
    for authorization in FROZEN_AUTHORIZATIONS:
        attribute = parsed.components[authorization["component"]].attributes[authorization["field"]]
        if attribute.value != authorization["from_value"]:
            raise AssertionError("Synthetic reference does not match the fixture baseline")
        lines[attribute.value_line - 1] = authorization["to_value"] + "\n"
    return "".join(lines).encode("utf-8")


def _bridge_output_to_ground(raw: bytes) -> bytes:
    """Move both output endpoints and remove the emptied synthetic net block."""
    moved = apply_explicit_pin_move(raw, "R1-2", "$1N2", "GND")
    moved = apply_explicit_pin_move(moved, "R2-1", "$1N2", "GND")
    text = moved.decode("utf-8")
    pattern = re.compile(r"(?ms)^\(\s*\n(.*?)^\)")

    def discard_empty(match):
        rows = [row.strip() for row in match.group(1).splitlines() if row.strip()]
        return "" if len(rows) == 1 else match.group(0)

    return pattern.sub(discard_empty, text).encode("utf-8")


def _contract_hash(contract) -> str:
    def json_value(value):
        return str(value) if isinstance(value, Decimal) else sorted(value)

    raw = json.dumps(asdict(contract), default=json_value, ensure_ascii=False,
                     sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class FormalAcceptanceSyntheticReportTests(unittest.TestCase):
    """Accept/reject report records only; never claim a native EDA integration."""

    @classmethod
    def setUpClass(cls):
        cls.raw = BASELINE_PATH.read_bytes()
        baseline = parse_netlist(cls.raw, source_name="synthetic report baseline fixture")
        old_contract = fixture_contract()
        new_contract = replace(old_contract, nominal_min_v="0.29", nominal_max_v="0.31",
                               worst_case_min_v="0.29", worst_case_max_v="0.31")
        cls.baseline_hash = hashlib.sha256(cls.raw).hexdigest()
        cls.baseline_contract_hash = _contract_hash(old_contract)
        cls.reports = {}
        cls.candidate_hashes = {}
        cls.candidate_contract_hashes = {}
        authorizations = [AuthorizedChange(**item) for item in FROZEN_AUTHORIZATIONS]
        for label in LABELS:
            modified = label in {"CG-002", "CG-003-CLEAN", "CG-003-MISWIRE"}
            candidate_raw = _property_candidate(cls.raw) if modified else cls.raw
            if label == "CG-003-MISWIRE":
                candidate_raw = _bridge_output_to_ground(candidate_raw)
            candidate = parse_netlist(candidate_raw, source_name=f"synthetic report {label}")
            contract = new_contract if label.startswith("CG-003") else old_contract
            candidate_contract_hash = _contract_hash(contract)
            result = evaluate_gate(
                baseline, candidate, contract, baseline_contract=old_contract,
                identity_map=explicit_identity_map(baseline, candidate),
                authorizations=[] if label == "CG-001" else authorizations,
            )
            cls.reports[label] = make_report(
                result, baseline=baseline, candidate=candidate,
                contract_sources={
                    "baseline": {"name": "synthetic-original-contract.json",
                                 "sha256": cls.baseline_contract_hash},
                    "candidate": {"name": f"synthetic-{label}-contract.json",
                                  "sha256": candidate_contract_hash},
                },
            )
            cls.candidate_hashes[label] = hashlib.sha256(candidate_raw).hexdigest()
            cls.candidate_contract_hashes[label] = candidate_contract_hash

    def validate(self, report, label="CG-003-CLEAN", *, authorizations=None,
                 baseline_hash=None, candidate_hash=None,
                 baseline_contract_hash=None, candidate_contract_hash=None):
        validate_formal_report(
            report, label,
            self.baseline_hash if baseline_hash is None else baseline_hash,
            self.candidate_hashes[label] if candidate_hash is None else candidate_hash,
            deepcopy(FROZEN_AUTHORIZATIONS) if authorizations is None else authorizations,
            self.baseline_contract_hash if baseline_contract_hash is None else baseline_contract_hash,
            self.candidate_contract_hashes[label] if candidate_contract_hash is None else candidate_contract_hash,
        )

    def test_five_synthetic_gate_reports_are_accepted(self):
        for label in LABELS:
            with self.subTest(label=label):
                self.assertIsNone(self.validate(deepcopy(self.reports[label]), label))
        miswire = self.reports["CG-003-MISWIRE"]
        self.assertEqual([item["code"] for item in miswire["findings"]].count("UNAUTHORIZED_CHANGE"), 2)
        self.assertEqual(len(miswire["unauthorized_changes"]), 2)

    def test_json_member_and_record_order_does_not_define_acceptance(self):
        for label in LABELS:
            report = deepcopy(self.reports[label])
            report["comparison"]["changes"].reverse()
            for key in ("authorized_changes", "unauthorized_changes", "unused_authorizations", "findings"):
                report[key].reverse()
            for side in ("baseline_rules", "candidate_rules"):
                topology = report[side]["observed_topology"]
                report[side]["observed_topology"] = {
                    net: list(reversed(endpoints)) for net, endpoints in reversed(list(topology.items()))
                }
            for change in report["unauthorized_changes"]:
                change["from_net_members"].reverse()
                change["to_net_members"].reverse()
            with self.subTest(label=label):
                self.validate(report, label, authorizations=list(reversed(FROZEN_AUTHORIZATIONS)))

    def test_report_net_aliases_are_resolved_by_membership(self):
        for label in ("CG-003-CLEAN", "CG-003-MISWIRE"):
            report = deepcopy(self.reports[label])
            for side, suffix in (("baseline_rules", "before"), ("candidate_rules", "after")):
                topology = report[side]["observed_topology"]
                aliases = {name: f"ALIAS_{suffix}_{index}" for index, name in enumerate(topology)}
                report[side]["observed_topology"] = {aliases[name]: endpoints for name, endpoints in topology.items()}
                for list_key in ("unauthorized_changes",):
                    for change in report[list_key]:
                        value_key = "from_value" if suffix == "before" else "to_value"
                        change[value_key] = aliases[change[value_key]]
                for change in report["comparison"]["changes"]:
                    if change["kind"] == "pin_net_change":
                        value_key = "from_value" if suffix == "before" else "to_value"
                        change[value_key] = aliases[change[value_key]]
            with self.subTest(label=label):
                self.validate(report, label)

    def test_each_of_four_hashes_is_bound_to_independent_input(self):
        for section in ("sources", "contracts"):
            for side in ("baseline", "candidate"):
                report = deepcopy(self.reports["CG-003-CLEAN"])
                report[section][side]["sha256"] = "0" * 64
                with self.subTest(section=section, side=side), self.assertRaisesRegex(ValueError, "sha256"):
                    self.validate(report)

    def test_bad_contract_locations_or_missing_provenance_are_rejected(self):
        for mutation in ("under_sources", "missing_side", "null", "swap", "blank_name", "bad_format"):
            report = deepcopy(self.reports["CG-003-CLEAN"])
            if mutation == "under_sources":
                report["sources"]["contracts"] = report.pop("contracts")
            elif mutation == "missing_side":
                del report["contracts"]["candidate"]
            elif mutation == "null":
                report["contracts"] = None
            elif mutation == "swap":
                report["contracts"]["baseline"], report["contracts"]["candidate"] = (
                    report["contracts"]["candidate"], report["contracts"]["baseline"])
            elif mutation == "blank_name":
                report["sources"]["candidate"]["name"] = " "
            else:
                report["sources"]["candidate"]["format_version"] = "1.0"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(report)

    def test_status_exit_and_explicit_identity_are_required(self):
        for label in LABELS:
            for key, value in (("status", "BLOCKED"), ("exit_code", False),
                               ("exit_code", 0.0), ("exit_code", "0"), ("exit_code", 3)):
                report = deepcopy(self.reports[label])
                report[key] = value
                with self.subTest(label=label, key=key, value=value), self.assertRaises(ValueError):
                    self.validate(report, label)
        for key, value in (("identity_basis", "snapshot-local"),
                           ("unmatched_baseline", ["R2"]), ("unmatched_candidate", ["R2"])):
            report = deepcopy(self.reports["CG-003-CLEAN"])
            report["comparison"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.validate(report)

    def test_missing_required_fields_fail_with_value_error(self):
        for path in (("schema",), ("contracts",), ("comparison",), ("scope",),
                     ("sources", "candidate", "sha256"), ("comparison", "changes"),
                     ("comparison", "unmatched_baseline"), ("authorized_changes",),
                     ("unauthorized_changes",), ("unused_authorizations",), ("findings",),
                     ("baseline_rules", "r1_ohm"), ("candidate_rules", "nominal_output_v"),
                     ("candidate_rules", "observed_topology")):
            report = deepcopy(self.reports["CG-003-CLEAN"])
            parent = report
            for key in path[:-1]:
                parent = parent[key]
            del parent[path[-1]]
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.validate(report)

    def test_unchanged_cases_require_no_actual_changes(self):
        extra_property = self.reports["CG-003-CLEAN"]["authorized_changes"][0]
        extra_pin = self.reports["CG-003-MISWIRE"]["unauthorized_changes"][0]
        for label in ("CG-001", "ROLLBACK"):
            for where in ("comparison", "authorized_changes", "unauthorized_changes"):
                for change in (extra_property, extra_pin):
                    report = deepcopy(self.reports[label])
                    changes = report[where]["changes"] if where == "comparison" else report[where]
                    changes.append(deepcopy(change))
                    with self.subTest(label=label, where=where, kind=change["kind"]), self.assertRaises(ValueError):
                        self.validate(report, label)

    def test_unchanged_unused_authorizations_must_be_empty_or_complete(self):
        for label in ("CG-001", "ROLLBACK"):
            for unused in ([], deepcopy(FROZEN_AUTHORIZATIONS)):
                report = deepcopy(self.reports[label])
                report["unused_authorizations"] = unused
                self.validate(report, label)
            report = deepcopy(self.reports[label])
            report["unused_authorizations"] = deepcopy(FROZEN_AUTHORIZATIONS[:1])
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.validate(report, label)

    def test_cg002_requires_both_voltage_failures_and_no_other_cause(self):
        for side in ("findings", "candidate_rules"):
            for mutation in ("missing", "duplicate", "topology", "unauthorized"):
                report = deepcopy(self.reports["CG-002"])
                findings = report[side]["findings"] if side == "candidate_rules" else report[side]
                if mutation == "missing":
                    findings.pop()
                elif mutation == "duplicate":
                    findings.append(deepcopy(findings[0]))
                else:
                    findings[0]["code"] = "TOPOLOGY_MISMATCH" if mutation == "topology" else "UNAUTHORIZED_CHANGE"
                with self.subTest(side=side, mutation=mutation), self.assertRaises(ValueError):
                    self.validate(report, "CG-002")

    def test_every_resistance_and_voltage_number_must_match_the_case(self):
        for label in LABELS:
            for side in ("baseline_rules", "candidate_rules"):
                for key in ("r1_ohm", "r2_ohm", "nominal_output_v", "worst_case_min_v", "worst_case_max_v"):
                    report = deepcopy(self.reports[label])
                    report[side][key] = "9.12345"
                    with self.subTest(label=label, side=side, key=key), self.assertRaises(ValueError):
                        self.validate(report, label)
        for value in (True, False, None, "NaN", "sNaN", "Infinity", "-Infinity", "bad", [], {}):
            report = deepcopy(self.reports["CG-003-CLEAN"])
            report["candidate_rules"]["worst_case_max_v"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.validate(report)

    def test_clean_case_cannot_be_created_by_relabeling_an_old_reject(self):
        report = deepcopy(self.reports["CG-002"])
        report["status"], report["exit_code"] = "PASS", 0
        with self.assertRaises(ValueError):
            self.validate(report)
        report["candidate_rules"]["status"] = "PASS"
        report["candidate_rules"]["findings"] = []
        report["findings"] = []
        with self.assertRaisesRegex(ValueError, "sha256"):
            self.validate(report)

    def test_miswire_requires_both_exact_pin_moves_and_members(self):
        for mutation in ("missing_move", "property_instead", "wrong_pin", "wrong_kind",
                         "wrong_candidate_component", "wrong_source_alias", "missing_members",
                         "extra_member", "duplicate_member", "label_only"):
            report = deepcopy(self.reports["CG-003-MISWIRE"])
            for changes in (report["comparison"]["changes"], report["unauthorized_changes"]):
                pins = [item for item in changes if item["kind"] == "pin_net_change"]
                pin = pins[0]
                if mutation == "missing_move":
                    changes.remove(pin)
                elif mutation == "property_instead":
                    pin.update(field="Unrelated Property", kind="property", from_value="old", to_value="new",
                               from_net_members=[], to_net_members=[])
                elif mutation == "wrong_pin":
                    pin["field"] = "pin.99.net"
                elif mutation == "wrong_kind":
                    pin["kind"] = "property"
                elif mutation == "wrong_candidate_component":
                    pin["candidate_component"] = "R99"
                elif mutation == "wrong_source_alias":
                    pin["from_value"] = "UNSEEN_OUTPUT"
                elif mutation == "missing_members":
                    pin["to_net_members"].remove("R1-2")
                elif mutation == "extra_member":
                    pin["to_net_members"].append("R99-1")
                elif mutation == "duplicate_member":
                    pin["to_net_members"].append(pin["to_net_members"][0])
                else:
                    pin["to_net_members"] = deepcopy(pin["from_net_members"])
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(report, "CG-003-MISWIRE")

    def test_miswire_reject_cannot_be_only_a_voltage_contract_failure(self):
        report = deepcopy(self.reports["CG-002"])
        report["contracts"] = deepcopy(self.reports["CG-003-MISWIRE"]["contracts"])
        report["sources"]["candidate"]["sha256"] = self.candidate_hashes["CG-003-MISWIRE"]
        with self.assertRaises(ValueError):
            self.validate(report, "CG-003-MISWIRE")

    def test_miswire_requires_exact_repeated_finding_counts(self):
        for mutation in ("one_unauthorized", "three_unauthorized", "no_topology", "extra_voltage"):
            report = deepcopy(self.reports["CG-003-MISWIRE"])
            findings = report["findings"]
            unauthorized = next(item for item in findings if item["code"] == "UNAUTHORIZED_CHANGE")
            if mutation == "one_unauthorized":
                findings.remove(unauthorized)
            elif mutation == "three_unauthorized":
                findings.append(deepcopy(unauthorized))
            elif mutation == "no_topology":
                findings[:] = [item for item in findings if item["code"] != "TOPOLOGY_MISMATCH"]
            else:
                findings.append({"code": "NOMINAL_OUTPUT_OUT_OF_RANGE", "message": "Wrong contract rejection"})
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(report, "CG-003-MISWIRE")

    def test_frozen_property_authorization_is_exact_and_exhaustive(self):
        for mutation in ("missing_property", "extra_property", "duplicate_property", "wrong_value",
                         "unused_authorization", "unauthorized_property", "wrong_partition"):
            report = deepcopy(self.reports["CG-003-CLEAN"])
            if mutation == "missing_property":
                report["comparison"]["changes"].pop()
                report["authorized_changes"].pop()
            elif mutation == "extra_property":
                extra = deepcopy(report["comparison"]["changes"][0])
                extra["field"] = "Unfrozen Property"
                report["comparison"]["changes"].append(extra)
                report["authorized_changes"].append(deepcopy(extra))
            elif mutation == "duplicate_property":
                report["comparison"]["changes"].append(deepcopy(report["comparison"]["changes"][0]))
            elif mutation == "wrong_value":
                report["authorized_changes"][0]["to_value"] = "UNFROZEN"
            elif mutation == "unused_authorization":
                report["unused_authorizations"].append(deepcopy(FROZEN_AUTHORIZATIONS[0]))
            elif mutation == "unauthorized_property":
                report["unauthorized_changes"].append(report["authorized_changes"].pop())
            else:
                report["unauthorized_changes"].append(deepcopy(report["authorized_changes"][0]))
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(report)

    def test_invalid_frozen_authorizations_fail_closed(self):
        for mutation in ("missing_field", "extra_field", "duplicate", "conflicting_transition", "noop",
                         "bad_component", "bad_field", "bad_value", "pin", "missing_value_transition"):
            frozen = deepcopy(FROZEN_AUTHORIZATIONS)
            if mutation == "missing_field":
                del frozen[0]["to_value"]
            elif mutation == "extra_field":
                frozen[0]["allow_any_value"] = True
            elif mutation == "duplicate":
                frozen.append(deepcopy(frozen[0]))
            elif mutation == "conflicting_transition":
                frozen.append(dict(frozen[0], to_value="2kΩ"))
            elif mutation == "noop":
                frozen[0]["to_value"] = frozen[0]["from_value"]
            elif mutation == "bad_component":
                frozen[0]["component"] = 2
            elif mutation == "bad_field":
                frozen[0]["field"] = []
            elif mutation == "bad_value":
                frozen[0]["to_value"] = 1000
            elif mutation == "pin":
                frozen.append({"component": "R2", "field": "pin.1.net", "from_value": "$1N2", "to_value": "GND"})
            else:
                frozen.pop(0)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(deepcopy(self.reports["CG-003-CLEAN"]), authorizations=frozen)

    def test_conflicting_authorizations_cannot_invent_two_changes_to_one_property(self):
        report = deepcopy(self.reports["CG-003-CLEAN"])
        frozen = deepcopy(FROZEN_AUTHORIZATIONS)
        frozen.append(dict(frozen[0], to_value="2kΩ"))
        extra = next(deepcopy(item) for item in report["authorized_changes"] if item["field"] == "Value")
        extra["to_value"] = "2kΩ"
        report["authorized_changes"].append(extra)
        report["comparison"]["changes"].append(deepcopy(extra))
        with self.assertRaisesRegex(ValueError, "property transition"):
            self.validate(report, authorizations=frozen)

    def test_topology_requires_all_partitions_and_unique_endpoints(self):
        for side in ("baseline_rules", "candidate_rules"):
            for mutation in ("missing_input", "missing_ground", "extra_empty", "duplicate_endpoint",
                             "cross_net_duplicate", "extra_endpoint", "bad_endpoint"):
                report = deepcopy(self.reports["CG-003-CLEAN"])
                topology = report[side]["observed_topology"]
                if mutation == "missing_input":
                    del topology["VIN_3V3"]
                elif mutation == "missing_ground":
                    del topology["GND"]
                elif mutation == "extra_empty":
                    topology["EMPTY"] = []
                elif mutation == "duplicate_endpoint":
                    topology["GND"].append(topology["GND"][0])
                elif mutation == "cross_net_duplicate":
                    topology["GND"].append("R2-1")
                elif mutation == "extra_endpoint":
                    topology["GND"].append("R99-1")
                else:
                    topology["GND"][0] = []
                with self.subTest(side=side, mutation=mutation), self.assertRaises(ValueError):
                    self.validate(report)

    def test_findings_must_have_codes_messages_and_exact_case_counts(self):
        for side in ("findings", "candidate_rules"):
            for mutation in ("missing_code", "missing_message", "blank_message", "bad_code", "extra"):
                report = deepcopy(self.reports["CG-002"])
                findings = report[side]["findings"] if side == "candidate_rules" else report[side]
                if mutation == "missing_code":
                    del findings[0]["code"]
                elif mutation == "missing_message":
                    del findings[0]["message"]
                elif mutation == "blank_message":
                    findings[0]["message"] = " \t"
                elif mutation == "bad_code":
                    findings[0]["code"] = []
                else:
                    findings.append({"code": "UNKNOWN_FAULT", "message": "Unexpected cause"})
                with self.subTest(side=side, mutation=mutation), self.assertRaises(ValueError):
                    self.validate(report, "CG-002")

    def test_baseline_always_requires_accepted_rules_without_findings(self):
        for label in LABELS:
            for key, value in (("status", "REJECT"), ("findings", [{"code": "TOPOLOGY_MISMATCH", "message": "bad"}])):
                report = deepcopy(self.reports[label])
                report["baseline_rules"][key] = value
                with self.subTest(label=label, key=key), self.assertRaises(ValueError):
                    self.validate(report, label)

    def test_scope_cannot_claim_native_spice_physical_or_signoff_checks(self):
        for key in ("native_eda_checks", "spice", "physical_measurement", "release_signoff"):
            for value in (True, 0, None, "false"):
                report = deepcopy(self.reports["CG-003-CLEAN"])
                report["scope"][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.validate(report)

    def test_invalid_shape_label_and_expected_digests_raise_value_error(self):
        for report in ([], None, "report"):
            with self.subTest(report=report), self.assertRaises(ValueError):
                self.validate(report)
        for label in ("UNKNOWN", [], None):
            with self.subTest(label=label), self.assertRaises(ValueError):
                validate_formal_report({}, label, self.baseline_hash, self.baseline_hash,
                                       deepcopy(FROZEN_AUTHORIZATIONS), self.baseline_contract_hash,
                                       self.baseline_contract_hash)
        for key in ("baseline_hash", "candidate_hash", "baseline_contract_hash", "candidate_contract_hash"):
            for digest in ("bad", "A" * 64, False):
                with self.subTest(key=key, digest=digest), self.assertRaises(ValueError):
                    self.validate(deepcopy(self.reports["CG-003-CLEAN"]), **{key: digest})


if __name__ == "__main__":
    unittest.main()
