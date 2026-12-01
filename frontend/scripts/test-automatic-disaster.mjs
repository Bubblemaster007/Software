import assert from 'node:assert/strict';
import fs from 'node:fs';
const page=fs.readFileSync('src/DisasterWorkspace.vue','utf8');
assert.match(page,/SupplyScenarioSelect.*definition-only/);assert.match(page,/disaster-scenes\/submit/);assert.match(page,/生成序列并分析/);assert.match(page,/SeriesPreview/);
for(const removed of ['ParameterDialog','ScenarioCalculationDialog','添加脆弱性目标','v-model="advanced"','StudyScenarioSelector','settingsOpen'])assert.ok(!page.includes(removed),removed);
const context=fs.readFileSync('src/useEngineeringProject.ts','utf8');assert.ok(!context.includes('["research.disaster", "research.blackstart"].includes('));
console.log('PASS: 承灾仅选保供场景并自动生成提交，真实序列预览，移除手工参数/故障/脆弱性/JSON编辑');
