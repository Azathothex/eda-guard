// Adapted from the installed vendor CLI tutorial. This is a two-resistor smoke test.
const a = __CLI__.args;
await eda.dmt_EditorControl.openDocument(a.pageUuid);
await new Promise(resolve => setTimeout(resolve, 2500));
const existing = await eda.sch_PrimitiveComponent.getAll();
if (existing.some(c => /^R[12]$/.test(c.getState_Designator() || ''))) {
  throw new Error('Exercise already contains resistors; do not duplicate a completed step.');
}
const found = await eda.lib_Device.search('0603WAF1002T5E');
const device = found.find(d => d.name === '0603WAF1002T5E' && d.supplierId === 'C25804')
  || found.find(d => d.name === '0603WAF1002T5E');
if (!device) throw new Error('Exact 10k resistor not found in vendor library.');
const resistors = [];
for (const [ref, x, y] of [['R1',400,610],['R2',400,510]]) {
  const placed = await eda.sch_PrimitiveComponent.create(device,x,y,undefined,90,false,true,true);
  if (!placed) throw new Error('Failed to place '+ref);
  const id=placed.getState_PrimitiveId();
  const properties=(await eda.sch_PrimitiveComponent.get(id)).getState_OtherProperty();
  await eda.sch_PrimitiveComponent.modify(id,{designator:ref,otherProperty:properties});
  const pins=await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  if (pins.length!==2) throw new Error(ref+' did not return exactly 2 pins.');
  resistors.push({ref,id,value:properties.Value,properties,pins:pins.map(p=>({n:p.pinNumber,x:p.x,y:p.y}))});
}
const top = r => [...r.pins].sort((p,q)=>q.y-p.y)[0];
const bottom = r => [...r.pins].sort((p,q)=>p.y-q.y)[0];
const r1t=top(resistors[0]),r1b=bottom(resistors[0]),r2t=top(resistors[1]),r2b=bottom(resistors[1]);
if (r1t.x!==r1b.x || r1b.x!==r2t.x || r2t.x!==r2b.x) throw new Error('Unexpected pin geometry.');
const vinY=r1t.y+30, gndY=r2b.y-50;
const vin=await eda.sch_PrimitiveComponent.createNetFlag('Power','VIN_3V3',r1t.x,vinY,0,false);
const gnd=await eda.sch_PrimitiveComponent.createNetFlag('Ground','GND',r2b.x,gndY,0,false);
const segments=[[[r1t.x,vinY,r1t.x,r1t.y]],[[r1b.x,r1b.y,r2t.x,r2t.y]],[[r2b.x,r2b.y,r2b.x,gndY]]];
const wires=[];
for (const seg of segments) {
  const wire=await eda.sch_PrimitiveWire.create(seg);
  if (!wire) throw new Error('Wire creation failed.');
  wires.push(wire.getState_PrimitiveId());
}
await eda.sch_Document.save();
return {device:{name:device.name,uuid:device.uuid,libraryUuid:device.libraryUuid,supplierId:device.supplierId},resistors,wires,vin:vin.getState_PrimitiveId(),ground:gnd.getState_PrimitiveId(),assumption:'VIN=3.3 V ideal source; unloaded DC divider, no physical measurement or SPICE.'};
