import assert from 'node:assert/strict';
import fs from 'node:fs';
const page=fs.readFileSync('src/ReportWorkspace.vue','utf8');assert.match(page,/annual-results\/export/);assert.match(page,/v-model="selected"/);assert.match(page,/left===right/);assert.match(page,/计算结果一/);assert.match(page,/计算结果二/);
for(const removed of ['/api/plans','质效评价','配置建议档案','comparison-report'])assert.ok(!page.includes(removed));
const registry=fs.readFileSync('src/workspaceRegistry.ts','utf8');assert.match(registry,/"方案与报告", \["计算结果","方案对比"\]/);
const balance=fs.readFileSync('src/AnnualBalanceWorkspace.vue','utf8');assert.ok(!balance.includes('<h3>平衡分析计算列表'));assert.ok(!balance.includes('<h3>当前平衡输入'));
console.log('PASS: 年度成果全集、勾选CSV打包、两结果对比、移除其他成果功能和平衡冗余区域');
