import {computed,ref,watch} from 'vue';
import {configurationMatches,configurationSnapshot,scenarioSteps,validateScenarioDraft,type ScenarioDraft} from './scenarioConfiguration';
export function useScenarioConfiguration(context:any){
 const draft=ref<ScenarioDraft|null>(null),confirmed=ref<any>(null),libraryOpen=ref(false),error=ref('');let selection=0;
 const clone=(v:any)=>JSON.parse(JSON.stringify(v));
 function current(){return {csv:context.csv.value,network:context.customNetwork.value,condition:context.operatingCondition.value,scenarioId:context.scenarioId.value,productionId:context.activeProductionId.value,failedLines:context.faultSelection.value,stages:context.stages.value}}
 const upstream=()=>JSON.stringify({csv:context.csv.value,network:context.customNetwork.value});
 function reset(){selection++;const c=current(),old=confirmed.value;draft.value={name:old?.name||'当前工程场景',condition:c.condition==='极端保供'?'极端保供':'常规运行',conditionConfirmed:['常规运行','极端保供'].includes(c.condition),backgroundCsv:c.csv,inputCsv:c.csv,source:context.sourceImport.value,eventCsv:'',eventMode:'none',faultMode:c.scenarioId?'random':c.failedLines.length||c.stages.some((s:any)=>s.failed_lines?.length)?'manual':'none',faultTiming:c.stages.length?'stages':'full',failedLines:[...c.failedLines],stages:clone(c.stages),scenario:null,productionId:null,productionCsv:'',embeddedScenarioId:null,upstream:upstream(),step:'background'};error.value=''}
 watch(()=>context.project.value?.id,()=>{selection++;draft.value=null;confirmed.value=context.project.value?.state?.scenarioConfiguration||null;libraryOpen.value=false;error.value=''});
 function ensure(){if(!draft.value){reset();if(context.scenarioId.value)selectScenario(context.scenarioId.value).catch(e=>error.value=String(e))}}
 const steps=computed(()=>scenarioSteps(draft.value?.condition||'常规运行'));
 const stale=computed(()=>!!draft.value&&draft.value.upstream!==upstream());
 const valid=computed(()=>!!confirmed.value?.operatingScenario?.id&&configurationMatches(confirmed.value,current()));
 const issues=computed(()=>{if(!draft.value)return [{step:'background',message:'尚未配置场景'}];return [...(stale.value?[{step:'background',message:'上游源荷或网架已修改，请重新引用当前工程输入'}]:[]),...validateScenarioDraft(draft.value,context.customNetwork.value)]});
 function selectBackground(csv:string){ensure();const d=draft.value!;d.backgroundCsv=csv;d.inputCsv=csv;d.productionId=null;d.productionCsv='';d.embeddedScenarioId=null;d.source={name:'已生成背景研究序列'};error.value='背景已选入草稿，尚未覆盖工程输入'}
 function selectEvent(csv:string,asInput=false){ensure();const d=draft.value!;d.productionId=null;d.productionCsv='';d.embeddedScenarioId=null;d.eventCsv=csv;d.eventMode='existing';if(asInput){d.inputCsv=csv;d.productionId=null;d.productionCsv=''}error.value='事件已选入草稿，请继续故障设置或场景确认'}
 async function selectScenario(id:string){const token=++selection;const project=context.project.value?.id;const response=await fetch('/api/scenarios/'+id);if(!response.ok)throw Error('场景读取失败');const value=await response.json();if(token!==selection||context.project.value?.id!==project)return;if(value.project_id!==project)throw Error('场景不属于当前工程');if(!draft.value)reset();draft.value!.scenario=value;draft.value!.faultMode='random';error.value='随机场景已选入草稿，尚未应用'}
 async function selectProduction(csv:string,id:string,embedded?:string){ensure();const d=draft.value!;d.inputCsv=csv;d.productionId=id;d.productionCsv=csv;d.embeddedScenarioId=embedded||null;if(embedded)await selectScenario(embedded);error.value='生产序列已选入草稿，尚未应用'}
 function clearEmbedded(){ensure();const d=draft.value!;d.inputCsv=d.backgroundCsv;d.productionId=null;d.productionCsv='';if(d.embeddedScenarioId){d.scenario=null;d.embeddedScenarioId=null}}
 const saving=ref(false);
 async function confirm(){
  ensure();if(saving.value)return false;
  if(issues.value.length){draft.value!.step=issues.value[0].step;error.value=issues.value[0].message;return false}
  const d=clone(draft.value!),projectId=context.project.value?.id,previous=JSON.stringify(draft.value);saving.value=true;error.value='';
  try{
   const payload={project_id:projectId,name:d.name.trim(),scenario_type:d.condition==='常规运行'?'normal':'extreme',csv:d.inputCsv,source:d.source||{},source_csv:d.rawSourceCsv||d.backgroundCsv,generation:d.generation||{},network:context.customNetwork.value,fault_mode:d.faultMode,failed_lines:d.faultMode==='manual'&&d.faultTiming==='full'?d.failedLines:[],stages:d.faultMode==='manual'&&d.faultTiming==='stages'?d.stages:[],random_scenario_id:d.faultMode==='random'?d.scenario.id:null};
   const response=await fetch('/api/operating-scenarios',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
   if(projectId!==context.project.value?.id||JSON.stringify(draft.value)!==previous||stale.value)throw Error('保存期间工程或草稿已变化；已保存的场景保留在库中，请重新确认');
   context.csv.value=value.csv;context.operatingCondition.value=d.condition;context.scenarioId.value=payload.random_scenario_id;context.productionId.value=null;context.productionCsv.value='';context.failedLines.value=payload.failed_lines.join(',');context.stages.value=value.stages;
   if(d.faultMode==='manual'){context.model.value='case33';context.balanceMode.value='汇总／网络平衡'}
   confirmed.value={name:d.name.trim(),faultMode:d.faultMode,eventMode:d.eventMode,created:value.created,operatingScenario:value,snapshot:configurationSnapshot(current())};draft.value!.upstream=upstream();context.projectMessage.value='独立36小时场景已保存并应用，尚未提交平衡计算';context.navigateWorkspace('balance.workspace');return true;
  }catch(e){error.value=String(e);return false}finally{saving.value=false}
 }
 function useWindow(value:any){ensure();const d=draft.value!;d.rawSourceCsv=value.source_csv||d.rawSourceCsv||d.backgroundCsv;d.inputCsv=value.csv;d.backgroundCsv=value.csv;d.productionId=null;d.productionCsv='';d.embeddedScenarioId=null;d.scenario=null;if(d.faultMode==='random')d.faultMode='none';d.stages=[];d.failedLines=[];d.generation=null;error.value='已选取36小时窗口到草稿，尚未应用工程'}
 function useSaved(value:any){ensure();const d=draft.value!;d.name=value.name;d.condition=value.scenario_type==='normal'?'常规运行':'极端保供';d.conditionConfirmed=true;d.rawSourceCsv=value.csv;useWindow(value);d.source=value.source;d.generation=value.generation;d.faultMode=value.fault_mode;d.failedLines=value.failed_lines;d.stages=value.stages;d.faultTiming=value.stages.length?'stages':'full';d.scenario=value.random_snapshot;d.step='confirm'}

 return {saving,useWindow,useSaved,draft,confirmed,libraryOpen,error,steps,stale,valid,issues,reset,ensure,selectBackground,selectEvent,selectScenario,selectProduction,clearEmbedded,confirm};
}
