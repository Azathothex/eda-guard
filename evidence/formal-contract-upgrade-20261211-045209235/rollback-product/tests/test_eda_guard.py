from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eda_guard import (
    IdentityMappingError,
    IdentityPair,
    build_graph,
    canonical_component_keys,
    parse_netlist,
    validate_identity_map,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BASELINE_NETLIST = PROJECT_ROOT / "evidence" / "baseline-final" / "divider.net"


class ProtelNativeFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = BASELINE_NETLIST.read_bytes()
        cls.parsed = parse_netlist(cls.raw, source_name=str(BASELINE_NETLIST))

    def test_real_baseline_netlist_parses_components_nets_and_provenance(self):
        parsed = self.parsed
        self.assertEqual(parsed.format_version, "2.0")
        self.assertEqual(set(parsed.components), {"R1", "R2", "J1"})
        self.assertEqual({net.name for net in parsed.nets}, {"$1N2", "VIN_3V3", "GND"})
        self.assertEqual(parsed.components["R1"].value("Value"), "10kΩ")
        self.assertGreater(parsed.components["R1"].source_line, 1)
        self.assertTrue(all(net.start_line < net.end_line for net in parsed.nets))
        input_net = next(net for net in parsed.nets if net.name == "VIN_3V3")
        self.assertEqual(
            {(pin.designator, pin.physical_pin) for pin in input_net.connections},
            {("R1", "1"), ("J1", "1")},
        )
        self.assertTrue(all(pin.line_number > input_net.start_line for pin in input_net.connections))

    def test_duplicate_crlf_is_one_logical_line_and_empty_attributes_are_preserved(self):
        parsed = self.parsed
        self.assertGreater(parsed.line_ending_counts["crcrlf"], 0)
        self.assertEqual(parsed.line_ending_counts["crcrlf"], 244)
        r1 = parsed.components["R1"]
        empty = r1.attributes["Reuse Block"]
        self.assertEqual(empty.value, "")
        self.assertEqual(empty.value_line, empty.key_line + 1)
        self.assertIn("Group ID", r1.attributes)
        self.assertEqual(r1.attributes["Group ID"].value, "")
        self.assertEqual(parsed.source_sha256, __import__("hashlib").sha256(self.raw).hexdigest())

    def test_network_signature_uses_endpoint_set_not_net_name_or_row_order(self):
        graph = build_graph(self.parsed)
        self.assertEqual(len(graph.networks), 3)
        signal = graph.networks["$1N2"]
        self.assertEqual(
            {endpoint.as_tuple() for endpoint in signal.endpoints},
            {("local:R1", "2"), ("local:R2", "1")},
        )
        renamed = frozenset(signal.endpoints)
        # Signature API is deliberately name-free: the same stable endpoint
        # set has the same digest under a different alias or input ordering.
        from eda_guard.graph import _network_signature
        self.assertEqual(signal.signature, _network_signature(renamed))
        self.assertEqual(len(signal.signature), 64)
        self.assertEqual(len(graph.endpoint_to_net), 6)


class ExplicitIdentityTests(unittest.TestCase):
    def test_explicit_one_to_one_map_and_unmatched_add_remove(self):
        result = validate_identity_map(
            {"R1", "R2", "J1"},
            {"R1A", "R2", "J1"},
            [IdentityPair("R1", "R1A"), ("R2", "R2")],
        )
        self.assertEqual(result.baseline_unmatched, frozenset({"J1"}))
        self.assertEqual(result.candidate_unmatched, frozenset({"J1"}))
        self.assertEqual(canonical_component_keys(result, "baseline"),
                         {"R1": "pair:R1", "R2": "pair:R2"})
        self.assertEqual(canonical_component_keys(result, "candidate"),
                         {"R1A": "pair:R1", "R2": "pair:R2"})

    def test_duplicate_candidate_mapping_is_rejected_not_guessed(self):
        with self.assertRaises(IdentityMappingError):
            validate_identity_map({"R1", "R2"}, {"X1"}, [("R1", "X1"), ("R2", "X1")])

    def test_unknown_mapping_endpoint_is_rejected(self):
        with self.assertRaises(IdentityMappingError):
            validate_identity_map({"R1"}, {"R1"}, [("R2", "R1")])


if __name__ == "__main__":
    unittest.main()
