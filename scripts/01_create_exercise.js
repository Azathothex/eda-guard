// Disposable CLI tutorial exercise, not a submitted competition project.
if (!eda.sys_Environment.isHalfOfflineMode()) {
  throw new Error('Exercise requires local semi-offline mode; refusing cloud project creation.');
}
const uuid = await eda.dmt_Project.createProject(
  'EdaProof-CLI-Exercise-20261208',
  'eda-proof-cli-exercise-20261208',
  undefined,
  undefined,
  'Disposable CLI feasibility exercise: two-resistor divider; no physical measurements.',
  undefined,
  EDMT_ProjectFileFormat.EPRJ3
);
if (!uuid) throw new Error('Local createProject returned no UUID; project storage/login may need initialization.');
await eda.dmt_Project.openProject(uuid);
await new Promise(resolve => setTimeout(resolve, 3000));
const project = await eda.dmt_Project.getCurrentProjectInfo();
if (!project?.data?.[0]?.schematic?.page?.[0]?.uuid) {
  throw new Error('Project created but no schematic page was returned.');
}
return {project, projectsPaths: await eda.sys_FileSystem.getProjectsPaths()};
