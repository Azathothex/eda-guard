"""Small, strict parser for the observed PROTEL NETLIST 2.0 export.

The parser preserves empty attribute values and source line numbers. It accepts
the duplicate-CR form ``CR CR LF`` observed in the checked-in native fixture;
that sequence is treated as one logical line ending rather than two lines.
This is a pre-approval prototype, not a complete Protel grammar.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Mapping


class NetlistParseError(ValueError):
    """Raised when the supported netlist subset is malformed or ambiguous."""


@dataclass(frozen=True)
class Attribute:
    key: str
    value: str
    key_line: int
    value_line: int


@dataclass(frozen=True)
class Component:
    designator: str
    attributes: Mapping[str, Attribute]
    start_line: int
    end_line: int

    def value(self, key: str, default: str | None = None) -> str | None:
        """Return the raw attribute value, preserving an explicitly empty value."""
        item = self.attributes.get(key)
        return item.value if item is not None else default

    @property
    def source_line(self) -> int:
        return self.attributes["DESIGNATOR"].value_line


@dataclass(frozen=True)
class PinConnection:
    designator: str
    physical_pin: str
    pin_type: str
    net_name: str
    line_number: int
    raw_line: str


@dataclass(frozen=True)
class Net:
    name: str
    connections: tuple[PinConnection, ...]
    start_line: int
    end_line: int


@dataclass(frozen=True)
class ParsedNetlist:
    format_version: str
    components: Mapping[str, Component]
    nets: tuple[Net, ...]
    source_name: str
    source_sha256: str
    source_line_count: int
    line_ending_counts: Mapping[str, int]


def _normalise_line_endings(raw: bytes) -> tuple[str, dict[str, int]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise NetlistParseError(f"Netlist is not valid UTF-8: {exc}") from exc

    counts = {
        "crcrlf": text.count("\r\r\n"),
        "crlf": text.count("\r\n") - text.count("\r\r\n"),
        "lf": text.count("\n") - text.count("\r\n"),
        "bare_cr": text.count("\r") - text.count("\r\n") - text.count("\r\r\n"),
    }
    # Order matters: consume the duplicate-CR variant before ordinary CRLF.
    text = text.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    return text, counts


def _component_from_block(lines: list[str], start: int, end: int) -> Component:
    # `start` and `end` index the opening and closing delimiters.
    attributes: dict[str, Attribute] = {}
    cursor = start + 1
    sentinel = end
    while cursor < end:
        if lines[cursor].strip() == "*":
            sentinel = cursor
            break
        cursor += 1
    if sentinel == end:
        raise NetlistParseError(f"Component block at line {start + 1} has no '*' terminator")

    cursor = start + 1
    while cursor < sentinel:
        key = lines[cursor]
        if key == "" or key.isspace():
            # Blank separators outside a key/value pair are harmless. A blank
            # value is consumed together with its preceding key below.
            cursor += 1
            continue
        key = key.strip()
        key_line = cursor + 1
        if cursor + 1 >= sentinel:
            raise NetlistParseError(f"Attribute {key!r} at line {key_line} has no value line")
        value = lines[cursor + 1]
        if key in attributes:
            raise NetlistParseError(f"Duplicate attribute {key!r} at line {key_line}")
        attributes[key] = Attribute(
            key=key,
            value=value,
            key_line=key_line,
            value_line=cursor + 2,
        )
        cursor += 2

    designator_attribute = attributes.get("DESIGNATOR")
    if designator_attribute is None or not designator_attribute.value.strip():
        raise NetlistParseError(f"Component block at line {start + 1} has no DESIGNATOR")
    designator = designator_attribute.value.strip()
    return Component(designator, attributes, start + 1, end + 1)


def _split_terminal(token: str, component_refs: tuple[str, ...], line_number: int) -> tuple[str, str]:
    # Longest-first matching handles designators that themselves contain '-'.
    for ref in component_refs:
        prefix = ref + "-"
        if token.startswith(prefix):
            pin = token[len(prefix):]
            if pin and re.fullmatch(r"[A-Za-z0-9_.]+", pin):
                return ref, pin
    raise NetlistParseError(f"Cannot map terminal {token!r} to a component at line {line_number}")


def _net_from_block(
    lines: list[str], start: int, end: int, component_refs: tuple[str, ...]
) -> Net:
    nonempty = [(index, line) for index, line in enumerate(lines[start + 1:end], start + 1) if line.strip()]
    if not nonempty:
        raise NetlistParseError(f"Empty net block at line {start + 1}")
    name_index, name_line = nonempty[0]
    name = name_line.strip()
    connections: list[PinConnection] = []
    seen: set[tuple[str, str]] = set()
    for index, raw_line in nonempty[1:]:
        fields = raw_line.split()
        if len(fields) < 2:
            raise NetlistParseError(f"Malformed terminal row at line {index + 1}: {raw_line!r}")
        designator, physical_pin = _split_terminal(fields[0], component_refs, index + 1)
        endpoint = (designator, physical_pin)
        if endpoint in seen:
            raise NetlistParseError(f"Duplicate terminal {fields[0]!r} in net {name!r} at line {index + 1}")
        seen.add(endpoint)
        connections.append(PinConnection(
            designator=designator,
            physical_pin=physical_pin,
            pin_type=fields[-1],
            net_name=name,
            line_number=index + 1,
            raw_line=raw_line,
        ))
    if not connections:
        raise NetlistParseError(f"Net {name!r} at line {name_index + 2} has no terminals")
    return Net(name, tuple(connections), start + 1, end + 1)


def parse_netlist(raw: bytes | str, *, source_name: str = "<memory>") -> ParsedNetlist:
    """Parse the supported component/net sections from a Protel netlist.

    Attribute values are the exact normalized logical line contents. An empty
    value remains ``""`` and can be distinguished from a missing key.
    Pin terminal rows retain their original normalized source line and line no.
    """
    if isinstance(raw, str):
        raw_bytes = raw.encode("utf-8")
    else:
        raw_bytes = raw
    text, line_endings = _normalise_line_endings(raw_bytes)
    lines = text.split("\n")
    first = next((line.strip() for line in lines if line.strip()), "")
    match = re.fullmatch(r"PROTEL NETLIST\s+(\d+(?:\.\d+)*)", first, flags=re.IGNORECASE)
    if not match:
        raise NetlistParseError(f"Unsupported or missing Protel format header: {first!r}")
    version = match.group(1)

    component_blocks: list[tuple[int, int]] = []
    net_blocks: list[tuple[int, int]] = []
    cursor = 1
    while cursor < len(lines):
        marker = lines[cursor].strip()
        if marker not in ("[", "("):
            cursor += 1
            continue
        closing = "]" if marker == "[" else ")"
        start = cursor
        cursor += 1
        while cursor < len(lines) and lines[cursor].strip() != closing:
            cursor += 1
        if cursor >= len(lines):
            raise NetlistParseError(f"Unclosed {marker!r} block beginning at line {start + 1}")
        (component_blocks if marker == "[" else net_blocks).append((start, cursor))
        cursor += 1

    components: dict[str, Component] = {}
    for start, end in component_blocks:
        component = _component_from_block(lines, start, end)
        if component.designator in components:
            raise NetlistParseError(
                f"Duplicate designator {component.designator!r} at line {component.start_line}"
            )
        components[component.designator] = component
    if not components:
        raise NetlistParseError("No component records found")

    component_refs = tuple(sorted(components, key=lambda ref: (-len(ref), ref)))
    nets: list[Net] = []
    seen_net_names: set[str] = set()
    seen_endpoints: dict[tuple[str, str], tuple[str, int]] = {}
    for start, end in net_blocks:
        net = _net_from_block(lines, start, end, component_refs)
        if net.name in seen_net_names:
            raise NetlistParseError(f"Duplicate net name {net.name!r} at line {net.start_line}")
        seen_net_names.add(net.name)
        for connection in net.connections:
            endpoint = (connection.designator, connection.physical_pin)
            if endpoint in seen_endpoints:
                previous_net, previous_line = seen_endpoints[endpoint]
                raise NetlistParseError(
                    f"Terminal {endpoint[0]}-{endpoint[1]} occurs in nets {previous_net!r} "
                    f"(line {previous_line}) and {net.name!r} (line {connection.line_number})"
                )
            seen_endpoints[endpoint] = (net.name, connection.line_number)
        nets.append(net)
    if not nets:
        raise NetlistParseError("No net records found")

    return ParsedNetlist(
        format_version=version,
        components=components,
        nets=tuple(nets),
        source_name=source_name,
        source_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        source_line_count=len(lines) - (1 if lines and lines[-1] == "" else 0),
        line_ending_counts=line_endings,
    )
