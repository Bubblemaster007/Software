import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createServer} from 'vite';
import {createSSRApp,h} from 'vue';
import {renderToString} from '@vue/server-renderer';
const server=await createServer({server:{middlewareMode:true},appType:'custom',optimizeDeps:{noDiscovery:true,include:[]}});
globalThis.document={addEventListener(){},removeEventListener(){}};
try{
 const {workspaces}=await server.ssrLoadModule('/src/workspaceRegistry.ts');
 assert.ok(!workspaces.some(w=>w.id==='research.sequences'));
 const Library=(await server.ssrLoadModule('/src/SupplyScenarioLibrary.vue')).default;
 const html=await renderToString(createSSRApp({render:()=>h(Library,{rows:[{id:'a',name:'定义',return_period_years:20,configurations:[]}],checkedIds:[],selectedConfigurations:[],hideSelection:true})}));
 assert.ok(!html.includes('type="checkbox"'));assert.ok(!html.includes('参与年度生成'));
 const scenario=fs.readFileSync('src/AnnualScenarioWorkspace.vue','utf8');
 const libraryPage=scenario.split('<template v-else-if="tab===\'极端保供场景\'">')[1].split('</template>')[0];
 assert.ok(!libraryPage.includes('生成年度联合场景'));assert.match(scenario,/添加极端保供场景/);assert.match(scenario,/planningStage/);
 assert.match(scenario,/kmeans-markov-monthly-rebalance/);assert.match(scenario,/legacyBackgrounds/);assert.ok(!scenario.includes('校验并保存常规场景'));
 assert.match(fs.readFileSync('src/AnnualStrategyWorkspace.vue','utf8'),/annual-strategies\/completed/);
 assert.match(fs.readFileSync('src/AnnualPortfolioWorkspace.vue','utf8'),/annual-portfolios\/submit/);
 console.log('PASS: 三阶段年度选择、场景库无勾选/生成、添加入口、年度平衡后策略、年度配置和移除历史研究导航');
}finally{delete globalThis.document;await server.close()}
