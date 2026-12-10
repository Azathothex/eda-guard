// Add a real native wire across R2 on the already-authorized disposable copy.
const a = __CLI__.args;
await eda.dmt_EditorControl.openDocument(a.pageUuid);
const all = await eda.sch_PrimitiveComponent.getAll();
const matches = all.filter(component => component.getState_Designator() === 'R2');
if (matches.length !== 1) throw new Error('Exactly one authorized R2 is required.');
const resistor = matches[0];
if (resistor.getState_SupplierId() !== 'C21190'
    || resistor.getState_OtherProperty().Value !== '1kΩ') {
  throw new Error('Miswire must extend the selected real 1kΩ ECO.');
}
const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(resistor.getState_PrimitiveId());
const output = pins.find(pin => String(pin.pinNumber) === '1');
const ground = pins.find(pin => String(pin.pinNumber) === '2');
if (!output || !ground || output.x !== ground.x || output.y === ground.y) {
  throw new Error('Expected vertical two-pin R2 geometry is missing.');
}
const wireState = async () => (await eda.sch_PrimitiveWire.getAll()).map(wire => ({
  id: wire.getState_PrimitiveId(), line: [...wire.getState_Line()],
})).sort((left, right) => left.id.localeCompare(right.id));
const before = await wireState();
const snap = coordinate => {
  const rounded = Math.round(coordinate);
  if (Math.abs(coordinate - rounded) > 1e-8) throw new Error('Fixture pin is not on its documented integer grid.');
  return rounded;
};
const x = snap(output.x), top = snap(output.y), bottom = snap(ground.y);
const line = [[x, top, x + 80, top, x + 80, bottom, x, bottom]];
// Native getState_Line returns concatenated [x1,y1,x2,y2] segments. Saving a
// junction can merge wire primitives and replace their IDs; compare geometry.
const segmentsOf = wires => wires.flatMap(wire => {
  if (wire.line.length % 4 !== 0 || !wire.line.every(Number.isFinite)) {
    throw new Error('Unexpected native wire segment representation.');
  }
  const result = [];
  for (let index = 0; index < wire.line.length; index += 4) {
    result.push(wire.line.slice(index, index + 4));
  }
  return result;
});
const canonical = segment => {
  const [x1, y1, x2, y2] = segment;
  if (y1 === y2) return ['h', y1, Math.min(x1, x2), Math.max(x1, x2)];
  if (x1 === x2) return ['v', x1, Math.min(y1, y2), Math.max(y1, y2)];
  throw new Error('Fixture contains an unexpected non-orthogonal segment.');
};
const covers = (segments, required) => {
  const [axis, position, start, end] = canonical(required);
  const intervals = segments.map(canonical)
    .filter(item => item[0] === axis && item[1] === position)
    .sort((left, right) => left[2] - right[2]);
  let covered = start;
  for (const [, , low, high] of intervals) {
    if (low > covered) break;
    covered = Math.max(covered, high);
    if (covered >= end) return true;
  }
  return false;
};
const bridgeSegments = [[x, top, x + 80, top],
  [x + 80, top, x + 80, bottom], [x + 80, bottom, x, bottom]];
const bridge = await eda.sch_PrimitiveWire.create(line);
if (!bridge) throw new Error('Native bridge creation returned no wire.');
const bridgeId = bridge.getState_PrimitiveId();
const saved = await eda.sch_Document.save();
if (saved !== true) throw new Error('Native miswire save was not confirmed.');
const after = await wireState();
const beforeSegments = segmentsOf(before), afterSegments = segmentsOf(after);
if (![...beforeSegments, ...bridgeSegments].every(segment => covers(afterSegments, segment))
    || !afterSegments.every(segment => covers([...beforeSegments, ...bridgeSegments], segment))) {
  throw new Error('Saved geometry differs from original segments plus the exact intended bridge.');
}
return {status: 'miswire_saved', pageUuid: a.pageUuid, component: 'R2',
  bridgeIdBeforeSave: bridgeId, line, saved, wiresBefore: before, wiresAfter: after,
  geometryVerified: true, wireIdsMayMergeOnSave: true,
  intendedEndpointMerge: {output: 'R2-1', reference: 'R2-2', referenceNet: 'GND'},
  scope: 'Real schematic wire edit; electrical rejection requires the subsequent native netlist export.'};
