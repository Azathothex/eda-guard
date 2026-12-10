// Run only on the caller's disposable project copy. Public API: installed 0.3.53.61b2011d.
// Args: {pageUuid, oldId?}. The selected real device is deliberately fixed for this case.
const a = __CLI__.args;
const oldId = a.oldId || '530977985bae79da';
const target = {
  libraryType: '3',
  libraryUuid: '0819f05c4eef4c71ace90d822a990e87',
  uuid: '18db11499a04403ba8c98e2f7a687fbc',
  name: '0603WAF1001T5E',
  supplierId: 'C21190',
  resistanceOhms: 1000,
};
const copy = value => value === undefined ? undefined : JSON.parse(JSON.stringify(value));
const equal = (left, right) => JSON.stringify(left) === JSON.stringify(right);
const coordinateEpsilon = 1e-8; // Native coordinates are in 10 mil; rotation emits IEEE-754 roundoff.
const pinsEqual = (left, right) => left.length === right.length && left.every((pin, index) =>
  pin.n === right[index].n && Math.abs(pin.x - right[index].x) <= coordinateEpsilon
  && Math.abs(pin.y - right[index].y) <= coordinateEpsilon);
const requireState = (condition, message) => { if (!condition) throw new Error(message); };
const ohms = value => {
  const match = /^(\d+(?:\.\d+)?)\s*(k)?\s*(?:Ω|Ω|ohms?)?$/i.exec(String(value ?? '').trim());
  return match ? Number(match[1]) * (match[2] ? 1000 : 1) : NaN;
};
const pinsOf = async id => {
  // This API's documented return is pure data; the public example reads pinNumber directly.
  const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  requireState(Array.isArray(pins) && pins.length === 2, 'Expected exactly two resistor pins: ' + id);
  const result = pins.map(pin => ({ n: String(pin.pinNumber), x: pin.x, y: pin.y }))
    .sort((left, right) => left.n.localeCompare(right.n));
  requireState(result.every(pin => pin.n && Number.isFinite(pin.x) && Number.isFinite(pin.y)),
    'Invalid pin number or absolute coordinates: ' + id);
  requireState(result[0].n !== result[1].n, 'Duplicate pin numbers: ' + id);
  return result;
};
const componentState = async component => ({
  id: component.getState_PrimitiveId(),
  type: component.getState_ComponentType(),
  ref: component.getState_Designator(),
  component: copy(component.getState_Component()),
  symbol: copy(component.getState_Symbol()),
  footprint: copy(component.getState_Footprint()),
  x: component.getState_X(),
  y: component.getState_Y(),
  rotation: component.getState_Rotation(),
  mirror: component.getState_Mirror(),
  subPartName: component.getState_SubPartName(),
  addIntoBom: component.getState_AddIntoBom(),
  addIntoPcb: component.getState_AddIntoPcb(),
  name: component.getState_Name(),
  uniqueId: component.getState_UniqueId(),
  manufacturer: component.getState_Manufacturer(),
  manufacturerId: component.getState_ManufacturerId(),
  supplier: component.getState_Supplier(),
  supplierId: component.getState_SupplierId(),
  properties: copy(component.getState_OtherProperty()),
  pins: await pinsOf(component.getState_PrimitiveId()),
});
const wiresOfPage = async () => (await eda.sch_PrimitiveWire.getAll()).map(wire => ({
  id: wire.getState_PrimitiveId(),
  line: copy(wire.getState_Line()),
  net: wire.getState_Net(),
  color: wire.getState_Color(),
  lineWidth: wire.getState_LineWidth(),
  lineType: wire.getState_LineType(),
})).sort((left, right) => left.id.localeCompare(right.id));
// Native create imports the selected source into project-local device/symbol IDs.
// Preserve that observed mapping; source and imported UUIDs need not be identical.
const isTarget = state => typeof state.component?.uuid === 'string' && state.component.uuid.length > 0
  && state.component?.name === target.name && state.component?.libraryUuid === target.libraryUuid
  && state.manufacturerId === target.name && state.footprint?.name === 'R0603'
  && state.supplierId === target.supplierId
  && ohms(state.properties?.Value) === target.resistanceOhms;

requireState(typeof a.pageUuid === 'string' && a.pageUuid.length > 0, 'pageUuid is required.');
await eda.dmt_EditorControl.openDocument(a.pageUuid);
let oldComponent;
for (let attempt = 0; attempt < 20; attempt++) {
  oldComponent = await eda.sch_PrimitiveComponent.get(oldId);
  if (oldComponent?.getState_Designator() === 'R2') break;
  await new Promise(resolve => setTimeout(resolve, 250));
}
requireState(oldComponent?.getState_Designator() === 'R2', 'Baseline R2 not found at expected primitive ID.');
const before = await componentState(oldComponent);
requireState(before.type === 'part', 'Baseline R2 is not a normal part.');
requireState(before.supplierId === 'C25804' && ohms(before.properties?.Value) === 10000,
  'Baseline R2 must be the original C25804 10k resistor; refuse a repeated or unrelated replacement.');
requireState(typeof before.uniqueId === 'string' && before.uniqueId.length > 0,
  'Baseline R2 has no UniqueId to preserve.');
requireState(typeof before.name === 'string', 'Baseline R2 has no Name to preserve.');
const componentsBefore = await eda.sch_PrimitiveComponent.getAll();
requireState(componentsBefore.filter(component => component.getState_Designator() === 'R2').length === 1,
  'Baseline must contain exactly one R2.');
const wiresBefore = await wiresOfPage();
const device = await eda.lib_Device.get(target.uuid, target.libraryUuid);
requireState(device?.libraryType === target.libraryType && device.uuid === target.uuid
  && device.libraryUuid === target.libraryUuid && device.name === target.name
  && device.property?.supplierId === target.supplierId
  && ohms(device.property?.otherProperty?.Value) === target.resistanceOhms,
  'Selected library device does not match 0603WAF1001T5E / C21190 / 1kΩ.');
requireState(Array.isArray(device.subPartNames) && device.subPartNames.length === 1,
  'Selected device must expose exactly one unambiguous symbol subpart.');
const targetSubPartName = device.subPartNames[0];

let newId;
let oldDeleted = false;
let stage = 'create';
let createdState;
let targetRotation = before.rotation;
try {
  const placed = await eda.sch_PrimitiveComponent.create(device, before.x, before.y,
    targetSubPartName, before.rotation, before.mirror, before.addIntoBom, before.addIntoPcb);
  requireState(placed, 'Device creation returned no component.');
  newId = placed.getState_PrimitiveId();
  requireState(newId && newId !== oldId, 'Device creation did not produce a new primitive ID.');
  const created = await eda.sch_PrimitiveComponent.get(newId);
  requireState(created, 'Created component could not be read back.');
  createdState = await componentState(created);
  requireState(isTarget(createdState), 'Created component did not retain selected real device identity and value.');
  if (!pinsEqual(before.pins, createdState.pins)) {
    // The selected library symbol numbers its two ends opposite to the old one.
    // A half turn must restore both numbered pin coordinates before deleting anything.
    targetRotation = createdState.rotation !== before.rotation
      ? before.rotation : (before.rotation + 180) % 360;
    await eda.sch_PrimitiveComponent.modify(newId, { rotation: targetRotation });
    createdState = await componentState(await eda.sch_PrimitiveComponent.get(newId));
  }
  requireState(pinsEqual(before.pins, createdState.pins), 'New device pin numbers or absolute coordinates differ.');
  requireState(equal(wiresBefore, await wiresOfPage()), 'Device creation changed wire IDs, geometry or network.');

  stage = 'delete_original';
  const deleted = await eda.sch_PrimitiveComponent.delete(oldId);
  oldDeleted = !(await eda.sch_PrimitiveComponent.get(oldId));
  requireState(deleted === true && oldDeleted, 'Original R2 deletion was not confirmed.');

  stage = 'restore_instance_identity';
  const modified = await eda.sch_PrimitiveComponent.modify(newId, {
    designator: 'R2', uniqueId: before.uniqueId, name: before.name,
    otherProperty: copy(createdState.properties || {}),
  });
  requireState(modified, 'New R2 identity update returned no component.');
  const checkAfter = async () => {
    const current = await eda.sch_PrimitiveComponent.get(newId);
    requireState(current, 'New R2 disappeared.');
    const state = await componentState(current);
    requireState(isTarget(state), 'New R2 real device identity, supplier SKU or value changed.');
    requireState(state.ref === 'R2' && state.uniqueId === before.uniqueId && state.name === before.name,
      'R2 Designator, UniqueId or Name was not preserved.');
    requireState(['x', 'y', 'mirror', 'addIntoBom', 'addIntoPcb']
      .every(key => state[key] === before[key]), 'R2 placement or BOM/PCB flags changed.');
    requireState(state.rotation === targetRotation, 'R2 pin-alignment rotation changed.');
    requireState(state.subPartName === targetSubPartName, 'R2 did not use the selected library subpart.');
    requireState(pinsEqual(before.pins, state.pins), 'Final R2 pins differ from baseline.');
    const all = await eda.sch_PrimitiveComponent.getAll();
    requireState(all.length === componentsBefore.length
      && all.filter(component => component.getState_Designator() === 'R2').length === 1,
      'Final component count or R2 uniqueness differs from baseline.');
    requireState(!(await eda.sch_PrimitiveComponent.get(oldId)), 'Original R2 still exists.');
    requireState(equal(wiresBefore, await wiresOfPage()), 'Final wire IDs, geometry or network changed.');
    return state;
  };
  await checkAfter();
  stage = 'save';
  const saved = await eda.sch_Document.save();
  requireState(saved === true, 'sch_Document.save() did not confirm success.');
  stage = 'verify_saved';
  const after = await checkAfter();
  const wiresAfter = await wiresOfPage();
  return {
    status: 'replaced', operation: 'real_device_create_pin_check_delete_modify',
    pageUuid: a.pageUuid, target, device: copy(device), before, after, saved,
    verification: {
      originalDeleted: true, componentCountUnchanged: true, uniqueR2: true,
      preserved: ['Designator', 'UniqueId', 'Name', 'position', 'mirror',
        'addIntoBom', 'addIntoPcb', 'pinNumbers', 'pinCoordinates', 'wires'],
      selectedSubPartName: targetSubPartName,
      pinAlignmentRotation: { before: before.rotation, after: targetRotation },
      sourceToProjectDevice: { sourceUuid: target.uuid, importedUuid: after.component.uuid,
        libraryUuid: target.libraryUuid },
      wiresUnchanged: equal(wiresBefore, wiresAfter), wiresBefore, wiresAfter,
      pinsUnchangedWithinEpsilon: pinsEqual(before.pins, after.pins),
      coordinateEpsilon, coordinateUnit: '10mil',
      maximumCoordinateError: Math.max(...before.pins.flatMap((pin, index) =>
        [Math.abs(pin.x - after.pins[index].x), Math.abs(pin.y - after.pins[index].y)])),
    },
  };
} catch (error) {
  // Before the original deletion, remove only the newly created component on any failed precondition.
  // After deletion, the caller must discard/restore its disposable project copy on failure.
  const diagnostics = { stage, oldId, newId, oldDeleted, before, createdState, message: String(error?.message || error) };
  if (newId && !oldDeleted) {
    try {
      if (await eda.sch_PrimitiveComponent.get(oldId)) {
        diagnostics.newComponentRemoved = await eda.sch_PrimitiveComponent.delete(newId);
        diagnostics.originalStillPresent = !!(await eda.sch_PrimitiveComponent.get(oldId));
        diagnostics.wiresRestored = equal(wiresBefore, await wiresOfPage());
      }
    } catch (cleanupError) {
      diagnostics.cleanupError = String(cleanupError?.message || cleanupError);
    }
  }
  throw new Error('R2_REPLACEMENT_FAILED ' + JSON.stringify(diagnostics));
}
