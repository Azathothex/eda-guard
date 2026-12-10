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
const before = (await eda.sch_PrimitiveWire.getAll()).map(wire => wire.getState_PrimitiveId()).sort();
const snap = coordinate => {
  const rounded = Math.round(coordinate);
  if (Math.abs(coordinate - rounded) > 1e-8) throw new Error('Fixture pin is not on its documented integer grid.');
  return rounded;
};
const x = snap(output.x), top = snap(output.y), bottom = snap(ground.y);
const line = [[x, top, x + 80, top, x + 80, bottom, x, bottom]];
const bridge = await eda.sch_PrimitiveWire.create(line);
if (!bridge) throw new Error('Native bridge creation returned no wire.');
const bridgeId = bridge.getState_PrimitiveId();
const saved = await eda.sch_Document.save();
if (saved !== true) throw new Error('Native miswire save was not confirmed.');
const wires = await eda.sch_PrimitiveWire.getAll();
const ids = wires.map(wire => wire.getState_PrimitiveId()).sort();
if (!ids.includes(bridgeId) || before.some(id => !ids.includes(id))) {
  throw new Error('Added bridge or an original wire was lost.');
}
return {status: 'miswire_saved', pageUuid: a.pageUuid, component: 'R2',
  bridgeId, line, saved, beforeWireIds: before, afterWireIds: ids,
  intendedEndpointMerge: {output: 'R2-1', reference: 'R2-2', referenceNet: 'GND'},
  scope: 'Real schematic wire edit; electrical rejection requires the subsequent native netlist export.'};
