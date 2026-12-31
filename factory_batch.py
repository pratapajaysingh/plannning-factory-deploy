#!/usr/bin/env python3
"""Local Planning Factory benchmark. Python 3.10+, standard library only."""
import argparse, json, os, re, time, urllib.request, urllib.error
from pathlib import Path
from urllib.parse import quote
from datetime import datetime
CASES={
'A':'Build a warehouse management platform that handles inventory across multiple warehouses, supplier orders, damaged goods, stock transfers and automatic replenishment.',
'B':'Build a university platform where professors create assessments, students submit assignments, teaching assistants evaluate submissions and administrators manage academic policies.',
'C':'Build an application that helps small businesses manage their daily operations.'}
TOPICS={
'A':['warehouse','inventory|stock','supplier|purchase order','damag','transfer','replenish|reorder'],
'B':['professor|instructor','assessment','student','submi','teaching assistant|\\bTAs?\\b','evaluat|grad','admin','polic'],
'C':['small business|SMB|owner','daily|day.to.day|routine','operation|workflow']}
def get(d,*keys):
    if isinstance(d,dict):
        for k in keys:
            if d.get(k) not in (None,'',[],{}): return d[k]
def dump(name,data):
    p=folder/name
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False))
    tmp.replace(p)
def request(path,body=None):
    req=urllib.request.Request(base+path,None if body is None else json.dumps(body).encode(),{'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=90) as f:
            return json.loads(f.read() or b'{}')
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'{path} HTTP {e.code} {e.read(1400).decode(errors="replace")}') from e
def schema(s):
    if '$ref' in s: return schema(spec['components']['schemas'][s['$ref'].split('/')[-1]])
    for k in ('anyOf','oneOf','allOf'):
        if k in s:return schema(next(x for x in s[k] if x.get('type')!='null'))
    return s
def route(path):
    for p,m in spec['paths'].items():
        if 'post' in m and re.fullmatch(re.sub(r'{[^}]+}',r'[^/]+',p),path):
            return schema(m['post'].get('requestBody',{}).get('content',{}).get('application/json',{}).get('schema',{}))
    raise ValueError('Missing POST route '+path)
def shape(s,d):
    props=s.get('properties',{})
    if not props:return d
    out={k:v for k,v in d.items() if k in props and v is not None}
    for k,v in list(out.items()):
        t=schema(props[k])
        if t.get('type')=='array' and isinstance(v,list):
            out[k]=[shape(schema(t.get('items',{})),i) if isinstance(i,dict) else i for i in v]
        if t.get('type')=='object' and isinstance(v,dict):out[k]=shape(t,v)
        if 'enum' in t and v not in t['enum']:raise ValueError(f'Unsupported {k}={v}, expected {t["enum"]}')
    missing=set(s.get('required',[]))-out.keys()
    if missing:raise ValueError('Unknown required fields '+str(missing))
    return out
def post(path,d):
    body=shape(route(path),d)
    if d and not body:raise ValueError('No recognized fields '+path)
    print('POST',path,flush=True)
    with (folder/'actions.jsonl').open('a') as f:f.write(json.dumps([path,body])+'\n')
    return request(path,body)
def ident(d,key):
    i=get(d,key+'_id','id') or get(get(d,key),'id')
    if not i:raise ValueError('Missing '+key+' ID')
    return quote(str(i),safe='')
def proposal(q):
    v=get(q,'proposed_answer','suggested_answer','recommended_answer','proposed','suggested','proposal','recommendation','default_answer','suggestion','recommended','draft_answer','pm_answer')
    if not v:
        v=next((o for o in get(q,'options','choices') or [] if get(o,'recommended','proposed','is_recommended') is True),None)
    if isinstance(v,dict):v=get(v,'answer','text','value','label')
    return v.strip() if isinstance(v,str) and v.strip() else None
def answer(q,st,client):
    qid=get(q,'qid','question_id','id')
    if not qid:raise ValueError('Missing question identifier')
    a=proposal(q)
    gap=get(q,'gap_id','gap')
    if client and not a:
        for r in st.get('requirements',[]):
            if gap and r.get('gap_id')==gap and r.get('status')=='proposed':
                a=proposal(r) or r.get('text')
                if a:break
        if not a:raise ValueError(f'No proposed client answer for {qid}')
    return dict(qid=qid,question_id=qid,id=qid,answer=a,text=a,value=a,action='answer' if a else 'ask_client',has_authority=False)
def decide(g,st,status):
    if isinstance(g,str):g={'gate':g}
    p=get(g,'payload','data','context') or {}
    tag=str(get(g,'gate','type','kind','name','gate_id','id') or '').lower()
    stage=str(get(status,'status','phase') or '').lower()
    grill=st.get('grill') or {}
    q=get(p,'question','current_question') or get(grill,'current_question','pending_question','current','pending') or get(st,'current_question')
    if 'client' in tag or (not tag and 'client' in stage):
        qs=get(p,'questions') or st.get('questions',[])
        rows=[answer(x,st,True) for x in qs if x.get('status') not in ('answered','resolved','closed')]
        for row in rows:row.pop('has_authority',None)
        if not rows:raise ValueError('No open client questions')
        n=get(p,'round','round_number') or get(st,'client_round','round') or len(st.get('client_rounds',[]))+1
        path=project+'/client-answers'
        t=schema(route(path).get('properties',{}).get('answers',{}))
        if t.get('type')=='object':rows={r['qid']:r['answer'] for r in rows}
        return path,dict(round=n,round_number=n,answers=rows,idea_decisions=[])
    if tag in ('grill','griller','grill_question','interview','interview_question') or (not tag and q):
        if not isinstance(q,dict):q=p if p else g
        return run+'/grill/answer',answer({**p,**q},st,False)
    if not tag:return None
    if not re.fullmatch(r'(?:gate[_-]?)?[123]|scope|review|brief|baseline|research|ideas|innovation|direction|pm_review|brief_review|baseline_review',tag):
        raise ValueError('Unknown gate '+tag)
    qa=st.get('qa',{})
    if any(qa.get(k) is False for k in ['passed','ok','semantic_passed','valid']) or any(get(i,'blocking') for i in qa.get('issues',[])):
        raise ValueError('Blocking QA findings')
    path=run+'/gates/'+quote(str(get(g,'gate','gate_id','id','type','kind','name')),safe='')
    data=dict(action='approve',decision='approve',approved=True,approve=True,by='benchmark',approved_by='benchmark')
    for key in ('version','digest','revision','packet_digest','brief_version','state_version','review_digest'):
        if key in p:data[key]=p[key]
    s=route(path)
    if 'payload' in s.get('properties',{}):data['payload']=data.copy()
    return path,data
def rate(case,st):
    prd=st.get('prd')
    slices=st.get('slices')
    if not prd or not slices:raise ValueError('Completed without PRD or slices')
    content=json.dumps([prd,slices],ensure_ascii=False)
    topics=TOPICS[case]
    missing=[t for t in topics if not re.search(t,content,re.I)]
    marks={'scope':round(4*(1-len(missing)/len(topics)),2)}
    for key,pat in [('acceptance','acceptance|given.*when.*then'),('exceptions','error|invalid|fail|exception|edge.case'),('permissions','role|permission|access.control|authoriz'),('testing','test|verification'),('traceability',r'\bR[-_]?\d+\b|requirement_ids'),('dependencies','dependenc|depends_on|prerequisite')]:
        marks[key]=int(bool(re.search(pat,content,re.I)))
    return dict(score=round(sum(marks.values()),2),points=marks,missing_topics=missing,factory_score=st.get('score'))
def execute(case):
    global project,run
    project='/api/projects/'+ident(post('/api/projects',dict(title='Benchmark '+case,raw_text=CASES[case],files=[])),'project')
    run='/api/runs/'+ident(post(project+'/runs',dict(research='auto',innovation=True,llm_mode=args.mode)),'run')
    result.update(project=project,run=run)
    previous=None
    since=time.monotonic()
    while time.monotonic()-start<args.minutes*60:
        status=request(run)
        stage=str(get(status,'status') or get(status.get('run'),'status')).lower()
        dump('status.json',status)
        if stage in ('failed','error','cancelled','canceled','stopped'):raise ValueError('Run '+stage)
        if stage in ('completed','complete','finished','done','succeeded','success'):
            st=request(run+'/state')
            st=st.get('state',st)
            for key in ('prd','slices'):
                if not st.get(key):
                    v=request(project+'/'+key)
                    st[key]=v.get(key,v) if isinstance(v,dict) else v
            dump('state.json',st)
            result.update(rate(case,st),status='completed')
            return
        gates=request(run+'/gates')
        if isinstance(gates,dict):gates=get(gates,'gates','pending','items') or ([gates] if 'gate' in gates else [])
        if isinstance(gates,dict):gates=[gates]
        gate=next((x for x in gates if get(x,'status') not in ('resolved','approved','closed')),None)
        if gate or re.search('wait|pause|client|grill|gate|input',stage):
            raw=request(run+'/state')
            st=raw.get('state',raw)
            dump('state.json',st)
            dump('gate.json',gate)
            action=decide(gate,st,status)
            if action and action!=previous:
                post(*action)
                previous=action
                since=time.monotonic()
            elif time.monotonic()-since>120:raise ValueError('Waiting without a new supported action')
        else:since=time.monotonic()
        time.sleep(3)
    raise TimeoutError('Local time limit reached. Backend run may still be active.')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['mock','live'],default='mock')
    parser.add_argument('--cases',choices=list(CASES),nargs='+',default=list(CASES))
    parser.add_argument('--minutes',type=int,default=60)
    parser.add_argument('--port',type=int,default=8000)
    args=parser.parse_args()
    os.umask(0o077)
    base=f'http://127.0.0.1:{args.port}'
    root=folder=Path('factory-results')/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    root.mkdir(parents=True)
    print(root.resolve(),flush=True)
    spec=request('/openapi.json')
    dump('openapi.json',spec)
    results={}
    for case in args.cases:
        folder=root/case
        folder.mkdir()
        start=time.monotonic()
        results[case]=result=dict(prompt=CASES[case],mode=args.mode,status='blocked',score=None)
        try:execute(case)
        except Exception as e:result['error']=str(e)
        result['seconds']=round(time.monotonic()-start,1)
        print(case,result,flush=True)
        dump('result.json',result)
        folder=root
        dump('summary.json',results)
    raise SystemExit(int(any(r['status']!='completed' for r in results.values())))
