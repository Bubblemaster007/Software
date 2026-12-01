import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createServer} from 'vite';
const server=await createServer({server:{middlewareMode:true},appType:'custom',optimizeDeps:{noDiscovery:true,include:[]}});
try{
 const {annualBalanceRows}=await server.ssrLoadModule('/src/annualBalanceStatus.ts');
 const sets=[{id:'a',name:'冰雪_近期'},{id:'b',name:'大风_中期'},{id:'c',name:'纯常规_远期'}];
 const jobs=[{id:'old',module:'annual_balance',set_id:'a',created:1,status:'succeeded'}, {id:'new',module:'annual_balance',set_id:'a',created:2,status:'running',progress:{fraction:.4}}, {id:'unrelated',module:'annual_strategy',set_id:'b',created:3,status:'succeeded'}];
 const rows=annualBalanceRows(sets,jobs);assert.equal(rows[0].job.id,'new');assert.equal(rows[0].state.label,'计算中');assert.equal(rows[0].fraction,.4);assert.equal(rows[1].state.label,'未计算');
 for(const [status,label] of Object.entries({queued:'排队中',succeeded:'已完成',failed:'计算失败',cancelled:'已取消',incomplete:'未完整',interrupted:'已中断'}))assert.equal(annualBalanceRows(sets,[{module:'annual_balance',set_id:'a',status}])[0].state.label,label);
 assert.equal(annualBalanceRows(sets,[{module:'annual_balance',set_id:'a',status:'succeeded',sample_id:'one'}])[0].state.label,'已完成（单样本）');
 const selector=fs.readFileSync('src/AnnualBalanceSelector.vue','utf8');assert.match(selector,/allScenarioArtifacts\('sets'/);assert.ok(!selector.includes("allScenarioArtifacts('templates'"));assert.match(selector,/mode:'set'/);
 const app=fs.readFileSync('src/App.vue','utf8');assert.ok(!app.includes('<AnnualBalanceSelector'));assert.ok(!app.includes('aria-label="当前平衡结果"'));
 const layout=fs.readFileSync('src/EngineeringLayout.vue','utf8');assert.ok(!layout.includes('<AnnualBalanceNavigation'));assert.match(layout,/展开计算状态列表/);assert.match(app,/计算状态列表/);assert.match(app,/<AnnualBalanceNavigation/);
 const nav=fs.readFileSync('src/AnnualBalanceNavigation.vue','utf8');assert.ok(!nav.includes("set_id:row.set_id"));assert.match(nav,/openResults\(\{jobId:row.id\}\)/);assert.match(nav,/annual_strategy/);assert.ok(!nav.includes("allScenarioArtifacts('sets'"));assert.match(nav,/onBeforeUnmount/);
 const page=fs.readFileSync('src/AnnualBalanceWorkspace.vue','utf8');assert.match(page,/<AnnualBalanceSelector/);assert.ok(!page.includes('计算范围'));assert.ok(!page.includes('预览年度'));assert.ok(!page.includes('SeriesPreview'));assert.match(selector,/type="radio"/);assert.ok(!page.includes('ResultOverview'));assert.ok(!page.includes('include_result'));assert.match(page,/openResults/);assert.ok(!page.includes('<h3>当前平衡输入'));assert.ok(!page.includes('<h3>平衡分析计算列表'));assert.ok(!page.includes('watch(()=>annualSelection.value?.set_id'));assert.match(selector,/提交年度计算/);
 const context=fs.readFileSync('src/useEngineeringProject.ts','utf8');const submit=context.split('async function submitAnnualBalance()')[1].split('async function run()')[0];assert.match(submit,/sample_id:null/);assert.ok(!submit.includes("mode==='sample'"));
 console.log('PASS: 年度联合场景表格选择、固定完整计算、无范围或源荷预览、平衡任务专用列表、档案绑定与关闭保真');
}finally{await server.close()}
