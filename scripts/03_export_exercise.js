// Return file contents through the CLI JSON channel; no filesystem API permissions are needed.
const a=__CLI__.args;
await eda.dmt_EditorControl.openDocument(a.pageUuid);
if (!a.readOnly) await eda.sch_Document.save();
await new Promise(resolve=>setTimeout(resolve,8000));
const violations=await eda.sch_Drc.check(true,false,true);
const passed=await eda.sch_Drc.check(true,false,false);
const netlist=await eda.sch_ManufactureData.getNetlistFile('divider','Protel2');
const bom=await eda.sch_ManufactureData.getBomFile('divider-bom','csv');
if (!netlist?.size || !bom?.size) throw new Error('Empty netlist or BOM export.');
const components=await eda.sch_PrimitiveComponent.getAll();
const observed=[];
for (const c of components) {
  const ref=c.getState_Designator();
  if (/^R[12]$/.test(ref||'')) {
    observed.push({ref,id:c.getState_PrimitiveId(),properties:c.getState_OtherProperty(),pins:(await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId())).map(p=>({n:p.pinNumber,x:p.x,y:p.y}))});
  }
}
let picture=null;
if (a.includeImage) {
  const f=await eda.sch_ManufactureData.getPngFile('divider',{width:1600});
  const data=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=reject;r.readAsDataURL(f);});
  picture={name:f.name,size:f.size,base64:data};
}
return {drc:{passed,violationCount:violations.length,violations},netlist:{name:netlist.name,size:netlist.size,text:await netlist.text()},bom:{name:bom.name,size:bom.size,text:await bom.text()},components:observed,picture};
