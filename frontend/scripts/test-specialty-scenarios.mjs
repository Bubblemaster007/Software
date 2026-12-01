import assert from 'node:assert/strict';
import {createServer} from 'vite';
const server=await createServer({server:{middlewareMode:true},appType:'custom',optimizeDeps:{noDiscovery:true,include:[]}});
const original=globalThis.fetch;
try{
 const {loadSupplyScenarioSource,allScenarioArtifacts,specialtyConfigurationReady}=await server.ssrLoadModule('/src/supplyScenarioSource.ts');
 const defaults=Array.from({length:11},(_,i)=>({id:'default'+i,name:'默认场景'+i,return_period_years:20}));
 const custom={id:'custom:1',name:'手动场景',return_period_years:30,faults_configured:true,faults:[{line_id:3,trigger_hour:1,recovery_hour:40}]};
 const saved=Array.from({length:101},(_,i)=>({id:'calc'+i,supply_scenario_id:i===0?'default0':i===100?'custom:1':null,name:'计算'+i,return_period_years:i===100?30:20,faults:i===100?custom.faults:[],sampling_eligible:false}));
 const calls=[];
 globalThis.fetch=async path=>{calls.push(path);const url=new URL(path,'http://localhost');let data;
  if(url.pathname==='/api/engineering/scenario-templates')data={templates:defaults};
  else if(url.pathname==='/api/projects/p')data={state:{supplyScenarios:[custom]}};
  else if(url.pathname==='/api/annual-scenarios/templates')data=saved.slice(+(url.searchParams.get('offset')||0),+(url.searchParams.get('offset')||0)+100);
  else if(url.pathname==='/api/annual-scenarios/samples')data=[];
  else throw Error('unexpected '+path);
  return {ok:true,json:async()=>data};
 };
 const rows=await loadSupplyScenarioSource('p');
 assert.ok(defaults.every(d=>rows.some(row=>row.id===d.id)));assert.ok(rows.some(row=>row.id===custom.id));
 assert.equal(rows.find(r=>r.id==='default1').configurations.length,0);
 const customRow=rows.find(r=>r.id===custom.id);assert.equal(customRow.configurations[0].id,'calc100');
 assert.ok(calls.some(path=>path.includes('offset=100')));
 assert.ok(specialtyConfigurationReady(customRow,customRow.configurations[0])); // no annual sampling permission required
 assert.ok(!specialtyConfigurationReady(customRow,{...customRow.configurations[0],return_period_years:50}));
 assert.ok(!specialtyConfigurationReady(customRow,{...customRow.configurations[0],faults:[]}));
 assert.ok(!specialtyConfigurationReady(customRow,null));
 assert.deepEqual(await allScenarioArtifacts('samples','p'),[]);
 console.log('PASS: 专项全库默认/新增/历史场景、超过100条分页、未配置可选但不应用、频次故障一致与专项许可独立');
}finally{globalThis.fetch=original;await server.close()}
