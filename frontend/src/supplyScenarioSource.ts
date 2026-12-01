import {supplyScenarioRows,sceneFaultsMatch} from './supplyScenarioLibrary';
export async function scenarioJson(path:string){
 const response=await fetch(path);const value=await response.json();
 if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
 return value;
}
export async function allScenarioArtifacts(kind:'templates'|'sets'|'samples',projectId:string){
 const rows:any[]=[];
 for(let offset=0;;offset+=100){
  const page=await scenarioJson('/api/annual-scenarios/'+kind+'?project_id='+encodeURIComponent(projectId)+'&limit=100&offset='+offset);
  rows.push(...page);if(page.length<100)return rows;
 }
}
export async function loadSupplyScenarioSource(projectId:string){
 const [catalog,project,configurations]=await Promise.all([scenarioJson('/api/engineering/scenario-templates'),scenarioJson('/api/projects/'+encodeURIComponent(projectId)),allScenarioArtifacts('templates',projectId)]);
 return supplyScenarioRows(catalog.templates,project.state?.supplyScenarios||[],configurations);
}
export function specialtyConfigurationReady(row:any,configuration:any){
 // Annual sampling permission is separate from deterministic specialty analysis.
 return !!configuration&&configuration.return_period_years===row.return_period_years&&sceneFaultsMatch(row,configuration);
}

export async function allStudyJobs(projectId:string){
 const rows:any[]=[];
 for(let offset=0;;offset+=100){
  const page=await scenarioJson('/api/study-jobs?project_id='+encodeURIComponent(projectId)+'&limit=100&offset='+offset);
  rows.push(...page);if(page.length<100)return rows;
 }
}
