from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eda_guard import (  # noqa: E402
    AuthorizedChange,
    DividerContract,
    evaluate_gate,
    parse_netlist,
    resistance_ohm,
    validate_identity_map,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures"
BASELINE_PATH = PROJECT_ROOT / "evidence" / "baseline-final" / "divider.net"


def fixture_contract() -> DividerContract:
    return DividerContract(
        input_voltage_v="3.3",
        ideal_dc_source=True,
        r1_ref="R1",
        r2_ref="R2",
        r1_tolerance="0.01",
        r2_tolerance="0.01",
        nominal_min_v="1.64",
        nominal_max_v="1.66",
        worst_case_min_v="1.63",
        worst_case_max_v="1.67",
        unloaded=True,
        assumptions=(
            "J1 input is an ideal 3.3 V DC source.",
            "R1 and R2 are positive linear resistors at their stated nominal values.",
            "Output is unloaded; no SPICE model or physical measurement is implied.",
            "R1/R2 tolerances are independent and bounded symmetrically by ±1%.",
        ),
        expected_topology={
            "$1N2": frozenset({"R1-2", "R2-1"}),
            "VIN_3V3": frozenset({"J1-1", "R1-1"}),
            "GND": frozenset({"J1-2", "R2-2"}),
        },
    )


def explicit_identity_map(baseline, candidate):
    return validate_identity_map(
        baseline.components,
        candidate.components,
        [(ref, ref) for ref in sorted(set(baseline.components) & set(candidate.components))],
    )


def set_component_value(raw: bytes, ref: str, new_value: str) -> bytes:
    """Synthetic candidate edit to the named parsed component's Value only."""
    text = raw.decode("utf-8-sig").replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    parsed = parse_netlist(text)
    attribute = parsed.components[ref].attributes["Value"]
    lines = text.splitlines(keepends=True)
    line = lines[attribute.value_line - 1]
    newline = "\n" if line.endswith("\n") else ""
    lines[attribute.value_line - 1] = new_value + newline
    return "".join(lines).encode("utf-8")


def apply_explicit_pin_move(raw: bytes, endpoint: str, from_net: str, to_net: str) -> bytes:
    """Apply the named test-fixture operation without changing any other rows."""
    text = raw.decode("utf-8-sig").replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    block_pattern = re.compile(r"(?ms)^\(\s*\n(.*?)^\)")
    blocks: list[tuple[re.Match[str], str, list[str]]] = []
    for match in block_pattern.finditer(text):
        records = [line.strip() for line in match.group(1).splitlines() if line.strip()]
        if records:
            blocks.append((match, records[0], records[1:]))
    origin = next((item for item in blocks if item[1] == from_net), None)
    target = next((item for item in blocks if item[1] == to_net), None)
    if origin is None or target is None:
        raise AssertionError(f"Fixture nets not found: {from_net!r}, {to_net!r}")
    row = next((row for row in origin[2] if row.split()[0] == endpoint), None)
    if row is None:
        raise AssertionError(f"Fixture endpoint {endpoint!r} is not on {from_net!r}")
    origin[2].remove(row)
    target[2].append(row)

    replacements: list[tuple[int, int, str]] = []
    for match, name, rows in blocks:
        rebuilt = "(\n\n" + name + "\n\n" + "\n\n".join(rows) + "\n\n)"
        replacements.append((match.start(), match.end(), rebuilt))
    for start, end, rebuilt in reversed(replacements):
        text = text[:start] + rebuilt + text[end:]
    return text.encode("utf-8")


def rename_net(raw: bytes, old_name: str, new_name: str) -> bytes:
    """Synthetic label-only edit; endpoint membership must remain unchanged."""
    text = raw.decode("utf-8-sig").replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    block_pattern = re.compile(r"(?ms)^\(\s*\n(.*?)^\)")
    found = False
    replacements = []
    for match in block_pattern.finditer(text):
        records = [line.strip() for line in match.group(1).splitlines() if line.strip()]
        if records and records[0] == old_name:
            records[0] = new_name
            found = True
        rebuilt = "(\n\n" + records[0] + "\n\n" + "\n\n".join(records[1:]) + "\n\n)"
        replacements.append((match.start(), match.end(), rebuilt))
    if not found:
        raise AssertionError(f"Synthetic rename source net not found: {old_name!r}")
    for start, end, rebuilt in reversed(replacements):
        text = text[:start] + rebuilt + text[end:]
    return text.encode("utf-8")


class DividerGateFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = BASELINE_PATH.read_bytes()
        cls.baseline = parse_netlist(cls.raw, source_name=str(BASELINE_PATH))
        cls.contract = fixture_contract()

    def test_real_baseline_replay_passes_at_1_65_v(self):
        result = evaluate_gate(
            self.baseline,
            self.baseline,
            self.contract,
            identity_map=explicit_identity_map(self.baseline, self.baseline),
        )
        self.assertEqual(result.status, "PASS")
        self.assertEqual(result.baseline_rules.nominal_output_v, Decimal("1.65"))
        self.assertEqual(result.candidate_rules.nominal_output_v, Decimal("1.65"))
        self.assertEqual(result.candidate_rules.worst_case_min_v, Decimal("1.6335"))
        self.assertEqual(result.candidate_rules.worst_case_max_v, Decimal("1.6665"))
        self.assertEqual(result.comparison.changes, ())

    def test_authorized_r2_value_edit_is_rejected_by_electrical_contract(self):
        candidate = parse_netlist(set_component_value(self.raw, "R2", "1kΩ"))
        result = evaluate_gate(
            self.baseline,
            candidate,
            self.contract,
            identity_map=explicit_identity_map(self.baseline, candidate),
            authorizations=[AuthorizedChange("R2", "Value", "10kΩ", "1kΩ")],
        )
        self.assertEqual(result.status, "REJECT")
        self.assertEqual(result.unauthorized_changes, ())
        self.assertIn("NOMINAL_OUTPUT_OUT_OF_RANGE", {item.code for item in result.findings})
        self.assertEqual(result.candidate_rules.nominal_output_v, Decimal("0.3"))

    def test_explicitly_authorized_pin_miswire_still_fails_topology(self):
        spec = json.loads((FIXTURE_ROOT / "divider_miswire.json").read_text(encoding="utf-8"))
        self.assertIn("explicit synthetic", spec["kind"])
        self.assertEqual((FIXTURE_ROOT / spec["source_netlist"]).resolve(), BASELINE_PATH.resolve())
        synthetic_raw = apply_explicit_pin_move(
            self.raw,
            endpoint=spec["operation"].split("endpoint ", 1)[1].split(" ", 1)[0],
            from_net=spec["authorization"]["from"],
            to_net=spec["authorization"]["to"],
        )
        candidate = parse_netlist(synthetic_raw, source_name=spec["kind"])
        authorization = AuthorizedChange(
            spec["authorization"]["component"],
            spec["authorization"]["field"],
            spec["authorization"]["from"],
            spec["authorization"]["to"],
        )
        result = evaluate_gate(
            self.baseline,
            candidate,
            self.contract,
            identity_map=explicit_identity_map(self.baseline, candidate),
            authorizations=[authorization],
        )
        self.assertEqual(result.status, spec["expected_gate_status"])
        self.assertEqual(result.unauthorized_changes, ())
        self.assertEqual(len(result.authorized_changes), 1)
        self.assertEqual(result.authorized_changes[0].kind, "pin_net_change")
        self.assertIn("TOPOLOGY_MISMATCH", {item.code for item in result.findings})

    def test_missing_identity_map_is_blocked(self):
        result = evaluate_gate(self.baseline, self.baseline, self.contract, identity_map=None)
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.findings[0].code, "IDENTITY_MAP_REQUIRED")

    def test_net_label_only_rename_passes_without_pin_net_change(self):
        candidate = parse_netlist(rename_net(self.raw, "$1N2", "SIGNAL_OUT"))
        result = evaluate_gate(
            self.baseline,
            candidate,
            self.contract,
            identity_map=explicit_identity_map(self.baseline, candidate),
        )
        self.assertEqual(result.status, "PASS")
        self.assertEqual(result.comparison.pin_net_changes, ())

    def test_missing_contract_and_non_ideal_source_are_blocked(self):
        missing = evaluate_gate(self.baseline, self.baseline, None, identity_map=None)
        self.assertEqual(missing.status, "BLOCKED")
        self.assertEqual(missing.findings[0].code, "CONTRACT_REQUIRED")

        non_ideal = replace(self.contract, ideal_dc_source=False,
                            assumptions=("Input source has non-zero source impedance.",))
        result = evaluate_gate(
            self.baseline,
            self.baseline,
            non_ideal,
            identity_map=explicit_identity_map(self.baseline, self.baseline),
        )
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("UNSUPPORTED_NON_IDEAL_SOURCE", {item.code for item in result.findings})

        loaded = replace(self.contract, unloaded=False,
                         assumptions=("R1/R2 output drives a load; load model is unspecified.",))
        loaded_result = evaluate_gate(
            self.baseline,
            self.baseline,
            loaded,
            identity_map=explicit_identity_map(self.baseline, self.baseline),
        )
        self.assertEqual(loaded_result.status, "BLOCKED")
        self.assertIn("UNSUPPORTED_LOADED_DIVIDER", {item.code for item in loaded_result.findings})

    def test_resistance_unit_and_invalid_value_boundaries(self):
        self.assertEqual(resistance_ohm("10MΩ"), Decimal("1e7"))
        self.assertEqual(resistance_ohm("10mΩ"), Decimal("0.01"))
        for raw in ("0Ω", "-1kΩ", "NaN"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                resistance_ohm(raw)

    def test_explicit_prior_contract_accepts_an_authorized_new_output_target(self):
        candidate = parse_netlist(set_component_value(self.raw, "R2", "1kΩ"))
        new_contract = replace(self.contract, nominal_min_v="0.29", nominal_max_v="0.31",
                               worst_case_min_v="0.29", worst_case_max_v="0.31")
        identity = explicit_identity_map(self.baseline, candidate)
        authorization = [AuthorizedChange("R2", "Value", "10kΩ", "1kΩ")]
        unchanged_behavior = evaluate_gate(self.baseline, candidate, new_contract,
                                          identity_map=identity, authorizations=authorization)
        self.assertEqual(unchanged_behavior.status, "BLOCKED")
        self.assertIn("BASELINE_NOT_ACCEPTED", {item.code for item in unchanged_behavior.findings})

        result = evaluate_gate(self.baseline, candidate, new_contract,
                               baseline_contract=self.contract, identity_map=identity,
                               authorizations=authorization)
        self.assertEqual(result.status, "PASS", result.findings)
        self.assertEqual(result.findings, ())
        self.assertEqual(result.baseline_rules.nominal_output_v, Decimal("1.65"))
        self.assertEqual(result.candidate_rules.nominal_output_v, Decimal("0.3"))

    def test_prior_contract_keeps_rejecting_unknown_or_invalid_baseline_inputs(self):
        new_contract = replace(self.contract, nominal_min_v="0.29", nominal_max_v="0.31",
                               worst_case_min_v="0.29", worst_case_max_v="0.31")
        candidate = parse_netlist(set_component_value(self.raw, "R2", "1kΩ"))
        bad_baselines = (
            (parse_netlist(apply_explicit_pin_move(self.raw, "R2-1", "$1N2", "GND")),
             "BASELINE_TOPOLOGY_MISMATCH"),
            (parse_netlist(set_component_value(self.raw, "R1", "unsupported")),
             "BASELINE_DIVIDER_INPUT_BLOCKED"),
        )
        for baseline, expected_code in bad_baselines:
            with self.subTest(expected_code=expected_code):
                result = evaluate_gate(baseline, candidate, new_contract,
                    baseline_contract=self.contract,
                    identity_map=explicit_identity_map(baseline, candidate),
                    authorizations=[AuthorizedChange("R2", "Value", "10kΩ", "1kΩ")])
                self.assertEqual(result.status, "BLOCKED")
                self.assertIn(expected_code, {item.code for item in result.findings})
        invalid_contract = evaluate_gate(self.baseline, candidate, new_contract,
            baseline_contract="not a contract", identity_map=explicit_identity_map(self.baseline, candidate))
        self.assertEqual(invalid_contract.status, "BLOCKED")
        self.assertEqual(invalid_contract.findings[0].code, "BASELINE_CONTRACT_REQUIRED")

    def test_prior_contract_does_not_authorize_a_candidate_pin_miswire(self):
        candidate_raw = set_component_value(self.raw, "R2", "1kΩ")
        candidate = parse_netlist(apply_explicit_pin_move(candidate_raw, "R2-1", "$1N2", "GND"))
        new_contract = replace(self.contract, nominal_min_v="0.29", nominal_max_v="0.31",
                               worst_case_min_v="0.29", worst_case_max_v="0.31")
        result = evaluate_gate(self.baseline, candidate, new_contract,
            baseline_contract=self.contract, identity_map=explicit_identity_map(self.baseline, candidate),
            authorizations=[AuthorizedChange("R2", "Value", "10kΩ", "1kΩ")])
        self.assertEqual(result.status, "REJECT")
        self.assertEqual({item.code for item in result.findings}, {"UNAUTHORIZED_CHANGE", "TOPOLOGY_MISMATCH"})
        self.assertEqual(result.baseline_rules.status, "PASS")
        self.assertEqual(result.candidate_rules.nominal_output_v, Decimal("0.3"))
        self.assertEqual([item.field for item in result.unauthorized_changes], ["pin.1.net"])

    def test_ohm_word_does_not_supply_a_metric_prefix(self):
        for raw, expected in (
            ("10000ohm", "10000"), ("10000Ohm", "10000"),
            ("10kohm", "10000"), ("10kOHM", "10000"),
            ("10MOhm", "10000000"), ("10mohm", "0.01"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(resistance_ohm(raw), Decimal(expected))


if __name__ == "__main__":
    unittest.main()
