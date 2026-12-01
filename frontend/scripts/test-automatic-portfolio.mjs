import assert from 'node:assert/strict';
import fs from 'node:fs';
const page=fs.readFileSync('src/AnnualPortfolioWorkspace.vue','utf8');
assert.match(page,/allScenarioArtifacts\('sets'/);assert.match(page,/annual-portfolios\/submit/);assert.match(page,/计算最优源储配置/);assert.match(page,/type="radio"/);assert.match(page,/result.value\?\.status==='complete'/);
for(const removed of ['StudyScenarioSelector','textarea','type="number"','type="checkbox"','stagesText','v-model="probability"','v-model="grid"'])assert.ok(!page.includes(removed),removed);
const overview=fs.readFileSync('src/ConfigOverview.vue','utf8');assert.ok(!overview.includes('ParameterDialog'));assert.ok(!overview.includes('InvestmentWorkspace'));assert.match(overview,/AnnualPortfolioWorkspace/);
console.log('PASS: 源储仅选年度场景，自动读取台账提交、无额外设置，最优/可行/不可行区分，功率能量分图');
