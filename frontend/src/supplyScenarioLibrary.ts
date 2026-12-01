/** One visible scenario per definition; saved calculation versions stay attached. */
export function supplyScenarioRows(defaults:any[],custom:any[],configurations:any[]){
 const definitions=new Map(defaults.map(row=>[row.id,{...row,builtin:true}]));
 for(const row of custom)definitions.set(row.id,{...definitions.get(row.id),...row});
 const rows=[...definitions.values()].map(row=>({...row,legacy:row.id.startsWith('saved:'),configurations:[] as any[]}));
 for(const config of configurations){
  const id=config.automatic_scenario_id||config.supply_scenario_id||config.typical_scenario_id||'saved:'+config.id;
  const row=rows.find(row=>row.id===id);
  if(row)row.configurations.push(config);
  else rows.push({id:'saved:'+config.id,name:config.name,kind:config.impact_scope_tag,region:config.region_tag,return_period_years:config.return_period_years,hazard_examples:config.hazard_type?[config.hazard_type]:[],impact_scope:'',regional_features:'',analysis_focus:'',disaster_impact:'',targets:[],configurations:[config],legacy:true});
 }
 return rows;
}
export function validateSupplyScenario(row:any){
 if(!row.name?.trim())throw Error('请填写场景名称');
 if(row.kind!==null&&!['县域级','乡镇级','村级'].includes(row.kind))throw Error('请选择有效影响范围或不设置');
 if(row.region!==null&&!['东部','中部','西部'].includes(row.region))throw Error('请选择有效地域特征或不设置');
 if(!Number.isFinite(row.return_period_years)||row.return_period_years<=1||row.return_period_years>100000)throw Error('发生频次须大于1且不超过100000年一遇');
 for(const t of row.targets||[])if(!Number.isFinite(t.minimum_supply_ratio)||t.minimum_supply_ratio<0||t.minimum_supply_ratio>1||!Number.isFinite(t.target_hours)||t.target_hours<0)throw Error('保供比例须为0至1，时长须为非负小时数');
 return row;
}

export function validateScenarioFaults(faults:any[],network:any){
 const active=new Set((network?.lines||[]).filter((l:any)=>l.status===1).map((l:any)=>l.line));
 const seen=new Set<number>();
 for(const f of faults){
  if(!active.has(f.line_id))throw Error('故障线路'+f.line_id+'不在当前投运网架中，请重新选择');
  if(seen.has(f.line_id))throw Error('故障线路不能重复');seen.add(f.line_id);
  if(!Number.isInteger(f.trigger_hour)||f.trigger_hour<0||f.trigger_hour>35)throw Error('故障触发须为0至35的整数小时');
  if(f.recovery_hour!==null&&(!Number.isInteger(f.recovery_hour)||f.recovery_hour<=f.trigger_hour||f.recovery_hour>10000))throw Error('恢复须为晚于触发且不超过10000的整数小时，或留空');
 }
 return faults;
}
export function sceneFaultsMatch(row:any,configuration:any){
 const signature=(faults:any[])=>JSON.stringify(faults.map(f=>[f.line_id,f.trigger_hour,f.recovery_hour??null]).sort((a,b)=>a[0]-b[0]));
 return !row.faults_configured||signature(row.faults||[])===signature(configuration.faults||[]);
}
