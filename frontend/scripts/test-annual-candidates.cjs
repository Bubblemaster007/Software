const fs=require('fs'),ts=require('typescript'),assert=require('node:assert/strict');
(async()=>{
 const js=ts.transpileModule(fs.readFileSync('src/annualCandidates.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.ES2022}}).outputText;
 const {selectedAnnualTemplates,pendingTypicalScenarios}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
 const templates=[{id:'a',typical_scenario_id:'west'},{id:'b',typical_scenario_id:'west'},{id:'c',typical_scenario_id:'east'},{id:'d'}];
 let choice={typicalIds:['west'],templateIds:['d'],excludedTemplateIds:['b']};
 assert.deepEqual(selectedAnnualTemplates(templates,choice),['a','d']);assert.deepEqual(pendingTypicalScenarios(templates,choice),[]);
 choice=JSON.parse(JSON.stringify({...choice,excludedTemplateIds:['a','b']}));
 assert.deepEqual(pendingTypicalScenarios(templates,choice),['west']);
 assert.deepEqual(selectedAnnualTemplates(templates,{typicalIds:[],templateIds:[],excludedTemplateIds:[]}),[]);
 assert.deepEqual(selectedAnnualTemplates(templates,{typicalIds:['east'],templateIds:[],excludedTemplateIds:[]}),['c']);
 console.log('PASS: 典型场景默认勾选、工程模板显式选择/取消、持久化恢复、未配置分类阻止静默遗漏、工程切换空选择');
})();
