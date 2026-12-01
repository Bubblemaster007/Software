"""Annual calculation results, stable business names and selected CSV export."""
from contextlib import closing
import io,json,re,zipfile
import pandas as pd
from fastapi import APIRouter,HTTPException
from fastapi.responses import Response
from pydantic import Field
from backend.annual_scenarios import Strict,read
from backend.workspace import project_record

router=APIRouter(prefix='/api/annual-results')

def result_name(collection_name,strategy_ids=()):
    ids=sorted(set(int(v) for v in strategy_ids))
    return collection_name+('_策略'+'、'.join(map(str,ids)) if ids else '')

def annual_records(project_id):
    from backend.app import db
    project_record(project_id)
    keys=['id','created','project_id','set_id','name','model','metrics','annual_sample_id','annual_strategy','baseline_strategy_job_id','applied_strategy_ids']
    columns=','.join("json_extract(payload,'$."+key+"')" for key in keys)
    with closing(db()) as c:
        rows=c.execute('SELECT '+columns+" FROM runs WHERE json_extract(payload,'$.project_id')=? AND json_extract(payload,'$.set_id') IS NOT NULL ORDER BY created DESC,rowid DESC",(project_id,)).fetchall()
    results=[];names={}
    for row in rows:
        v=dict(zip(keys,row))
        if v['set_id'] not in names:
            try:names[v['set_id']]=read('sets',v['set_id'])['name']
            except HTTPException:names[v['set_id']]='年度联合场景 '+v['set_id'][:8]
        ids=json.loads(v['applied_strategy_ids']) if v['applied_strategy_ids'] else []
        if v['annual_strategy'] and not ids:
            # Legacy strategy implementation only applied additional emergency generation.
            from backend.study_jobs import connection
            with closing(connection()) as c:
                source=c.execute("SELECT json_extract(j.input,'$.strategy_source.applied_adjustments.additional_emergency_kw') FROM study_jobs j JOIN study_case_results r ON r.job_id=j.id WHERE json_extract(r.payload,'$.run_id')=? LIMIT 1",(v['id'],)).fetchone()
            if source and source[0] and source[0]>0:ids=[6]
        v['name']=result_name(names[v['set_id']],ids)
        if v['annual_strategy'] and not ids and '_策略' not in v['name']:v['name']+='（策略复算）'
        v['scenario_name']=names[v['set_id']];v['metrics']=json.loads(v['metrics']) if v['metrics'] else {};v['applied_strategy_ids']=ids
        results.append(v)
    return results

@router.get('')
def listing(project_id:str):return annual_records(project_id)

class ExportInput(Strict):
    project_id:str
    ids:list[str]=Field(min_length=1,max_length=200)

@router.post('/export')
def export(req:ExportInput):
    from backend.app import get_run
    allowed={r['id']:r for r in annual_records(req.project_id)}
    if len(set(req.ids))!=len(req.ids) or not set(req.ids)<=allowed.keys():raise HTTPException(422,'请选择当前工程不重复的年度计算结果')
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
        for id in req.ids:
            row=allowed[id];run=get_run(id)
            if run.get('project_id')!=req.project_id:raise HTTPException(422,'结果不属于当前工程')
            name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',row['name'])[:120]
            archive.writestr(name+'_'+id[:8]+'.csv',pd.DataFrame(run['rows']).to_csv(index=False).encode('utf-8-sig'))
    return Response(output.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename=annual-results-csv.zip'})
