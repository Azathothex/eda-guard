// Resolve the observed single-pin-net DRC warnings by exposing a real supply connector.
const a=__CLI__.args;
await eda.dmt_EditorControl.openDocument(a.pageUuid);
const all=await eda.sch_PrimitiveComponent.getAll();
if (all.some(c=>c.getState_Designator()==='J1')) throw new Error('J1 already exists.');
const choices=await eda.lib_Device.search('HDR-M_2.54_1x2P');
const device=choices.find(d=>d.name==='HDR-M_2.54_1x2P' && d.supplierId==='C124375');
if (!device) throw new Error('Exact two-pin power header not found.');
const c=await eda.sch_PrimitiveComponent.create(device,150,560,undefined,0,false,true,true);
const id=c.getState_PrimitiveId();
await eda.sch_PrimitiveComponent.modify(id,{designator:'J1',otherProperty:(await eda.sch_PrimitiveComponent.get(id)).getState_OtherProperty()});
const pins=await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
const p1=pins.find(p=>p.pinNumber==='1'),p2=pins.find(p=>p.pinNumber==='2');
if (!p1 || !p2 || pins.length!==2) throw new Error('Unexpected header pin mapping.');
const wires=[];
for (const route of [
  [[p1.x,p1.y,80,p1.y,80,a.vinY,a.vinX,a.vinY]],
  [[p2.x,p2.y,100,p2.y,100,a.gndY,a.gndX,a.gndY]]
]) {
 const w=await eda.sch_PrimitiveWire.create(route);
 if (!w) throw new Error('Power connector wiring failed.');
 wires.push(w.getState_PrimitiveId());
}
await eda.sch_Document.save();
return {device:{name:device.name,uuid:device.uuid,supplierId:device.supplierId},ref:'J1',id,pins:pins.map(p=>({n:p.pinNumber,x:p.x,y:p.y})),wires,pinContract:{'1':'VIN_3V3','2':'GND'}};
