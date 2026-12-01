import assert from 'node:assert/strict';
import {createServer} from 'vite';
import {createSSRApp,h} from 'vue';
import {renderToString} from '@vue/server-renderer';
const server=await createServer({server:{middlewareMode:true},appType:'custom',optimizeDeps:{noDiscovery:true,include:[]}});
try{
 const {workspaceGuide,requirementGuide,canComplete,requirementState}=await server.ssrLoadModule('/src/workspaceGuide.ts');
 const {workspaces}=await server.ssrLoadModule('/src/workspaceRegistry.ts');
 const base={workspace:'project.home',section:'工程概览',hasProject:true,sourceCount:8760,sourceIssues:0,hasNetwork:true,dataSaved:true,hasAnnual:true,balanceIssue:'',hasBaseline:true,model:'aggregate'};
 const actions=[];
 for(const w of workspaces)for(const section of w.sections){
  const steps=workspaceGuide({...base,workspace:w.id,section});assert.ok(steps.length);
  for(const s of steps){assert.ok(s.title&&s.description);if(s.action)actions.push(s.action)}
 }
 const bad=workspaceGuide({...base,workspace:'balance.workspace',balanceIssue:'请先选择年度样本'});
 assert.ok(bad[0].blocked);assert.equal(bad[0].action.section,'极端保供场景');
 assert.ok(!workspaceGuide({...base,workspace:'balance.workspace'}).some(s=>s.blocked));
 const island=workspaceGuide({...base,workspace:'research.island'});
 assert.ok(island[0].blocked);assert.match(island[0].description,/模型维护人员/);
 assert.ok(!island.some(s=>s.action?.command==='balance.run'));
 const source=workspaceGuide({...base,workspace:'data.source',section:'源荷时序',sourceCount:0,sourceIssues:1});
 assert.equal(source[0].action.command,'data.import');
 assert.equal(workspaceGuide({...base,hasProject:false})[0].action.command,'project.new');
 for(const status of ['待开发','待补模型','仅草稿']){
  const step=requirementGuide({menu:'源储协同配置',name:'测试功能',status});assert.ok(step.blocked);assert.match(step.description,/计算模型/);actions.push(step.action);
 }
 for(const action of actions){if(action.workspace){const target=workspaces.find(w=>w.id===action.workspace);assert.ok(target,action.workspace);assert.ok(target.sections.includes(action.section),action.section)}}
 const Notice=(await server.ssrLoadModule('/src/NextStepNotice.vue')).default;
 const html=await renderToString(createSSRApp({render:()=>h(Notice,{title:'缺少输入',description:'请保存年度背景',action:'去完成：常规背景',disabled:true,state:'pending'})}));
 assert.match(html,/role="note"/);assert.match(html,/disabled/);assert.match(html,/去完成/);
 for(const state of ['done','info']){
  const done=await renderToString(createSSRApp({render:()=>h(Notice,{title:'输入状态',description:'已有输入',action:'去完成',state})}));assert.ok(!done.includes('<button'));
 }
 for(const workspace of ['data.source','data.network','balance.workspace','project.home','optimization.investment']){
  const ready=workspaceGuide({...base,workspace});assert.ok(ready.every(s=>!canComplete(s)),workspace);
 }
 assert.equal(workspaceGuide({...base,workspace:'data.source'})[0].state,'done');
 assert.ok(canComplete(source[0]));assert.equal(requirementState({status:'已实现'}),'done');assert.equal(requirementState({status:'部分实现'}),'pending');
 console.log('PASS: 各工作区前置步骤、未就绪原因、所有跳转目标、模型缺失条件与禁用操作提示');
}finally{await server.close()}
