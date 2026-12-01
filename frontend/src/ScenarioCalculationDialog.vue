<script setup lang="ts">
import {ref,watch} from 'vue';
import ParameterDialog from './ParameterDialog.vue';
import OperatingWindowPicker from './OperatingWindowPicker.vue';
import ScenarioFaultEditor from './ScenarioFaultEditor.vue';
import {useEngineeringContext} from './useEngineeringProject';
import {scenarioJson} from './supplyScenarioSource';
const props=defineProps<{scenario:any;open:boolean}>();
const emit=defineEmits<{'update:open':[boolean];saved:[value:any]}>();
const {project,csv,customNetwork,saveProject}=useEngineeringContext();
const draft=ref<any>(null),source=ref(''),error=ref(''),busy=ref(false),existingId=ref('');let token=0;
watch(()=>[props.open,props.scenario],async()=>{const t=++token;if(!props.open||!props.scenario)return;error.value='';draft.value=null;const row=props.scenario;source.value=csv.value;existingId.value='';
 try{const config=row.configurations?.[0];const old=config?await scenarioJson('/api/annual-scenarios/templates/'+config.id+'?version='+config.version):null;if(t!==token)return;
 draft.value={project_id:project.value?.id,name:row.name,impact_scope_tag:row.kind||null,region_tag:row.region||null,supply_scenario_id:row.legacy?null:row.id,typical_scenario_id:null,hazard_type:row.hazard_examples?.length===1?row.hazard_examples[0]:null,hazard_key:'',return_period_years:row.return_period_years,probability_source:'用户重现期假设，未经地区标定',event_csv:'',network:customNetwork.value?JSON.parse(JSON.stringify(customNetwork.value)):null,faults:[],sampling_eligible:false,...old};
 existingId.value='';draft.value.name=row.name;draft.value.impact_scope_tag=row.kind||null;draft.value.region_tag=row.region||null;draft.value.return_period_years=row.return_period_years;draft.value.typical_scenario_id=null;
 if(!row.legacy)draft.value.supply_scenario_id=row.id;
 if(row.faults_configured){draft.value.faults=JSON.parse(JSON.stringify(row.faults||[]));draft.value.fault_mode=draft.value.faults.length?'deterministic':'none';draft.value.conditional_line_models=[]}
 }catch(e){if(t===token)error.value=String(e)}
},{immediate:true});
async function save(){if(!draft.value)return;busy.value=true;error.value='';try{await saveProject();
 const fields=['project_id','name','impact_scope_tag','region_tag','supply_scenario_id','typical_scenario_id','hazard_type','hazard_key','return_period_years','intensity_threshold','intensity_unit','probability_source','calibration_status','calibration_evidence','event_csv','source','network','faults','conditional_weight','seasonal_months','sampling_eligible','fault_mode','conditional_line_models','conditional_dependence','description','source_hazard_mapping','mapping_evidence'];
 const body:any=Object.fromEntries(fields.filter(k=>draft.value[k]!==undefined).map(k=>[k,draft.value[k]]));body.project_id=project.value?.id;body.network=customNetwork.value;
 if(body.fault_mode!=='conditional')body.fault_mode=body.faults.length?'deterministic':'none';
 if(existingId.value)body.expected_version=draft.value.version;
 const response=await fetch('/api/annual-scenarios/templates'+(existingId.value?'/'+existingId.value:''),{method:existingId.value?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));emit('saved',value);emit('update:open',false);
 }catch(e){error.value=String(e)}finally{busy.value=false}}
</script>
<template><ParameterDialog :open="open" @update:open="v=>{if(!busy)emit('update:open',v)}" title="本模块场景输入设置"><p v-if="error" class="error" role="alert">{{error}}</p><template v-if="draft"><h3>{{scenario.name}}</h3><p>在当前分析模块配置源荷和故障，保存为独立输入版本；场景库中的定义及已有结果不被修改。关闭不保存时放弃本次输入修改。</p><OperatingWindowPicker :csv="source" @select="v=>draft.event_csv=v.csv"/><label>也可粘贴连续36小时标准源荷CSV<textarea v-model="draft.event_csv" rows="5"></textarea></label><ScenarioFaultEditor v-if="draft.fault_mode!=='conditional'" v-model="draft.faults" :network="customNetwork"/><p v-else>保留已有条件故障概率模型；本次保存不改变其脆弱性参数。</p><label>灾害变量标识<input v-model="draft.hazard_key" placeholder="同地区同灾害变量使用相同标识"></label><label>发生频次概率依据<textarea v-model="draft.probability_source"></textarea></label><p>专项可使用确定性条件故障，不要求年度抽样许可。保存后继续在当前模块设置设备分配、初态和求解参数。</p><button :disabled="busy||!draft.event_csv||!draft.hazard_key" @click="save">{{busy?'保存中…':'保存并用于本模块'}}</button></template></ParameterDialog></template>
<style scoped>label{display:block;margin:10px 0}textarea{display:block;width:100%}</style>
