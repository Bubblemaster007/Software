import assert from 'node:assert/strict';
import fs from 'node:fs';
const balance=fs.readFileSync('src/AnnualBalanceWorkspace.vue','utf8'),strategy=fs.readFileSync('src/AnnualStrategyWorkspace.vue','utf8'),results=fs.readFileSync('src/ReportWorkspace.vue','utf8'),context=fs.readFileSync('src/useEngineeringProject.ts','utf8');
assert.ok(!balance.includes('ResultOverview'));assert.ok(!balance.includes('metricLabels'));assert.ok(!balance.includes('include_result'));
assert.ok(!strategy.includes('job.result'));assert.ok(!strategy.includes('include_result'));assert.ok(!strategy.includes('策略触发建议</h4>'));assert.match(strategy,/openResults\(\{jobId:/);
assert.match(results,/策略触发建议/);assert.match(results,/策略实施前后对比/);assert.match(results,/annual-samples/);assert.match(results,/job.project_id!==props.projectId/);assert.match(results,/targetRequest/);assert.match(results,/taskRunIds/);
assert.match(context,/function openResults/);assert.match(context,/navigateSection\('方案与报告','计算结果'\)/);assert.match(context,/if\(loaded.set_id\)\{openResults\(\{runId:id\}\)/);
console.log('PASS: 平衡/提升不直接展示结果，任务/年度定位成果管理，建议与对比迁移，工程归属及异步请求隔离');
