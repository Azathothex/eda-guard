from __future__ import annotations

from dataclasses import replace
import csv
import io
from pathlib import Path
import sys
import unittest


PRODUCT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PRODUCT_ROOT.parent
sys.path.insert(0, str(PRODUCT_ROOT))

from eda_guard import parse_netlist  # noqa: E402
from eda_guard.bom import (  # noqa: E402
    BASELINE_DECLARATION_BASIS, BomParseError, baseline_material_constraints,
    check_bom, parse_bom,
)


def rewrite_bom(raw: bytes, change) -> bytes:
    """Synthetic BOM-only mutation; the native evidence is never edited."""
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter="\t"))
    change(rows)
    stream = io.StringIO(newline="")
    csv.writer(stream, delimiter="\t", lineterminator="\n").writerows(rows)
    return stream.getvalue().encode("utf-8")


def replace_netlist_attribute(parsed, ref: str, key: str, value: str):
    """Explicit synthetic input, not a native EDA export."""
    component = parsed.components[ref]
    fields = dict(component.attributes)
    fields[key] = replace(fields[key], value=value)
    components = dict(parsed.components)
    components[ref] = replace(component, attributes=fields)
    return replace(parsed, components=components)


class BomConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = {}
        for label in ("BASELINE", "MODIFIED", "ROLLBACK"):
            folder = PROJECT_ROOT / "transaction" / label
            cls.native[label] = (
                (folder / "divider-bom.csv").read_bytes(),
                parse_netlist((folder / "divider.net").read_bytes(), source_name=str(folder / "divider.net")),
            )
        cls.raw, cls.netlist = cls.native["BASELINE"]
        cls.constraints = baseline_material_constraints(cls.netlist, resistor_refs={"R1", "R2"})

    def checked(self, raw=None, netlist=None, constraints=None):
        return check_bom(self.raw if raw is None else raw,
                         self.netlist if netlist is None else netlist,
                         self.constraints if constraints is None else constraints)

    def codes(self, result):
        return {finding.code for finding in result.findings}

    def test_real_baseline_and_rollback_match_the_baseline_declaration(self):
        for label in ("BASELINE", "ROLLBACK"):
            raw, netlist = self.native[label]
            with self.subTest(label=label):
                result = self.checked(raw, netlist)
                self.assertEqual(result.status, "PASS", result.findings)
                self.assertEqual(result.checked_designators, ("J1", "R1", "R2"))
                self.assertEqual(result.basis, BASELINE_DECLARATION_BASIS)
                self.assertFalse(result.manufacturer_spec_verified)
                self.assertFalse(result.physical_part_verified)
                self.assertEqual(parse_bom(raw).total_quantity, 3)

    def test_real_modified_value_only_fault_is_rejected_despite_cross_export_agreement(self):
        raw, netlist = self.native["MODIFIED"]
        result = self.checked(raw, netlist)
        self.assertEqual(result.status, "REJECT")
        self.assertEqual(self.codes(result), {"MATERIAL_VALUE_CONFLICT"})
        self.assertEqual(result.findings[0].designator, "R2")
        self.assertEqual(result.findings[0].source_line, 4)
        self.assertNotIn("EXPORT_VALUE_MISMATCH", self.codes(result))

    def test_split_rows_and_reordering_preserve_meaning_and_allow_equivalent_resistance_units(self):
        def split(rows):
            header, connector, grouped = rows
            first, second = grouped.copy(), grouped.copy()
            for row, ref in ((first, "R1"), (second, "R2")):
                row[header.index("Quantity")] = "1"
                row[header.index("Designator")] = ref
                row[header.index("Value")] = "10000ohm"
            rows[:] = [header, second, connector, first]
        result = self.checked(rewrite_bom(self.raw, split))
        self.assertEqual(result.status, "PASS", result.findings)

    def test_long_decimal_difference_is_not_rounded_into_a_material_pass(self):
        def change_value(rows):
            rows[2][rows[0].index("Value")] = "10000.0000000000000000000000000001Ω"
        result = self.checked(rewrite_bom(self.raw, change_value))
        self.assertEqual(result.status, "REJECT", result.findings)
        self.assertIn("EXPORT_VALUE_MISMATCH", self.codes(result))
        self.assertIn("MATERIAL_VALUE_CONFLICT", self.codes(result))

    def test_row_quantity_must_equal_the_explicit_number_of_refs(self):
        raw = rewrite_bom(self.raw, lambda rows: rows[2].__setitem__(1, "3"))
        result = self.checked(raw)
        self.assertEqual(result.status, "REJECT")
        self.assertIn("BOM_QUANTITY_MISMATCH", self.codes(result))

    def test_duplicate_ref_is_rejected_both_within_a_row_and_across_rows(self):
        def duplicate_row(rows):
            rows.append(rows[2].copy())
        for mutation in (
            lambda rows: rows[2].__setitem__(3, "R1,R1"), duplicate_row,
        ):
            with self.subTest(mutation=mutation):
                result = self.checked(rewrite_bom(self.raw, mutation))
                self.assertEqual(result.status, "REJECT")
                self.assertIn("BOM_DUPLICATE_DESIGNATOR", self.codes(result))

    def test_bom_value_or_identity_disagrees_with_the_matching_netlist(self):
        for field, bad_value, code in (
            ("Value", "1kΩ", "EXPORT_VALUE_MISMATCH"),
            ("Manufacturer Part", "WRONG-MPN", "EXPORT_MPN_MISMATCH"),
            ("Supplier Part", "WRONG-SUPPLIER-PART", "EXPORT_IDENTITY_MISMATCH"),
            ("Footprint", "WRONG-FOOTPRINT", "EXPORT_FOOTPRINT_MISMATCH"),
        ):
            def mutate(rows):
                rows[2][rows[0].index(field)] = bad_value
            with self.subTest(field=field):
                result = self.checked(rewrite_bom(self.raw, mutate))
                self.assertEqual(result.status, "REJECT")
                self.assertIn(code, self.codes(result))

    def test_missing_declaration_or_undeclared_new_part_is_blocked(self):
        result = check_bom(self.raw, self.netlist, None)
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("MATERIAL_CONSTRAINT_REQUIRED", self.codes(result))

        def new_mpn(rows):
            rows[2][rows[0].index("Manufacturer Part")] = "UNVERIFIED-NEW-PART"
        raw = rewrite_bom(self.raw, new_mpn)
        netlist = self.netlist
        for ref in ("R1", "R2"):
            netlist = replace_netlist_attribute(netlist, ref, "Manufacturer Part", "UNVERIFIED-NEW-PART")
        result = self.checked(raw, netlist)
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("MATERIAL_IDENTITY_UNDECLARED", self.codes(result))

    def test_missing_mpn_column_or_empty_mpn_and_bad_quantity_do_not_pass(self):
        def missing_mpn(rows):
            column = rows[0].index("Manufacturer Part")
            for row in rows:
                del row[column]
        for mutation, expected in (
            (missing_mpn, "BOM_HEADER_REQUIRED"),
            (lambda rows: rows[2].__setitem__(6, ""), "BOM_IDENTITY_REQUIRED"),
            (lambda rows: rows[2].__setitem__(1, "2.0"), "BOM_QUANTITY_INVALID"),
        ):
            with self.subTest(code=expected):
                result = self.checked(rewrite_bom(self.raw, mutation))
                self.assertEqual(result.status, "BLOCKED")
                self.assertIn(expected, self.codes(result))

    def test_blank_connector_value_is_valid_and_mpn_is_not_confused_with_parttype(self):
        parsed = parse_bom(self.raw)
        connector = parsed.by_designator["J1"]
        self.assertEqual(connector.fields["Value"], "")
        self.assertEqual(self.netlist.components["J1"].value("Value", ""), "")
        self.assertNotEqual(self.netlist.components["J1"].value("PARTTYPE"),
                            connector.fields["Manufacturer Part"])
        self.assertEqual(self.checked(parsed).status, "PASS")

    def test_missing_or_extra_ref_is_rejected_even_with_valid_row_quantities(self):
        raw = rewrite_bom(self.raw, lambda rows: rows.pop(1))
        result = self.checked(raw)
        self.assertEqual(result.status, "REJECT")
        self.assertIn("BOM_DESIGNATOR_MISMATCH", self.codes(result))

    def test_ambiguous_header_or_ragged_row_is_blocked_by_the_strict_parser(self):
        for mutation in (
            lambda rows: rows[0].__setitem__(2, "Quantity"),
            lambda rows: rows[1].append("unexpected column"),
        ):
            with self.subTest(mutation=mutation), self.assertRaises(BomParseError):
                parse_bom(rewrite_bom(self.raw, mutation))

    def test_conflicting_baseline_cannot_mint_its_own_material_constraint(self):
        with self.assertRaisesRegex(ValueError, "Conflicting baseline declarations"):
            baseline_material_constraints(self.native["MODIFIED"][1], resistor_refs={"R1", "R2"})

    def test_provenance_binds_exact_inputs_and_utf8_bom_is_accepted(self):
        raw = b"\xef\xbb\xbf" + self.raw
        parsed = parse_bom(raw, source_name="explicit utf8-bom replay")
        result = self.checked(parsed)
        self.assertEqual(result.status, "PASS")
        self.assertEqual(result.bom_sha256, parsed.source_sha256)
        self.assertNotEqual(result.bom_sha256, parse_bom(self.raw).source_sha256)
        self.assertEqual(result.netlist_sha256, self.netlist.source_sha256)
        self.assertEqual(result.material_constraint_source_sha256, self.netlist.source_sha256)


if __name__ == "__main__":
    unittest.main()
