export type AnnualCandidates={typicalIds:string[];templateIds:string[];excludedTemplateIds:string[]};
export function selectedAnnualTemplates(templates:any[],choice:AnnualCandidates):string[]{
 return templates.filter(t=>!choice.excludedTemplateIds.includes(t.id)&&(choice.templateIds.includes(t.id)||choice.typicalIds.includes(t.automatic_scenario_id||t.supply_scenario_id||t.typical_scenario_id))).map(t=>t.id);
}
export function pendingTypicalScenarios(templates:any[],choice:AnnualCandidates):string[]{
 const selected=new Set(selectedAnnualTemplates(templates,choice));
 return choice.typicalIds.filter(id=>!templates.some(t=>(t.automatic_scenario_id||t.supply_scenario_id||t.typical_scenario_id)===id&&selected.has(t.id)));
}
