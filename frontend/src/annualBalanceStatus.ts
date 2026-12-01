const states:Record<string,{label:string;tone:string}>={
 queued:{label:'排队中',tone:'pending'},running:{label:'计算中',tone:'running'},cancel_requested:{label:'正在取消',tone:'running'},
 succeeded:{label:'已完成',tone:'done'},failed:{label:'计算失败',tone:'error'},cancelled:{label:'已取消',tone:'warning'},
 incomplete:{label:'未完整',tone:'warning'},interrupted:{label:'已中断',tone:'warning'},
};
export function balanceJobState(job:any){return states[job.status]||{label:'状态未知',tone:'warning'}}
export function annualBalanceRows(sets:any[],jobs:any[]){
 return sets.map(s=>{
  const matches=jobs.filter(j=>j.module==='annual_balance'&&j.set_id===s.id).sort((a,b)=>Number(b.created)-Number(a.created));
  const job=matches[0],state=job?(states[job.status]||{label:'状态未知',tone:'warning'}):{label:'未计算',tone:'pending'};
  return {...s,job,state:{...state,label:job?.sample_id?state.label+'（单样本）':state.label},fraction:Math.max(0,Math.min(1,job?.progress?.fraction||0))};
 });
}
