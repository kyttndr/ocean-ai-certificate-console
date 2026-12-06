"""Real HTTP acceptance checks against Waitress and isolated file-backed SQLite."""
import os
from pathlib import Path
import sys
import subprocess

ROOT=Path(__file__).resolve().parents[1]
VENV=ROOT/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
if sys.prefix==sys.base_prefix and VENV.exists():
    raise SystemExit(subprocess.call([str(VENV),str(Path(__file__).resolve()),*sys.argv[1:]],cwd=ROOT))
sys.path.insert(0,str(ROOT))

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime,timezone
import hashlib
import io
import json
import platform
import sqlite3
import tempfile
import threading
import time
import traceback
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode
from waitress import create_server
from backend.app import create_app
from backend.db import connect
from scripts.seed_large import seed_large

TOKENS={'east':'east-demo-token','west':'west-demo-token','invalid':'invalid'}


class Server:
    def __init__(self,path,config=None):
        self.path=path
        self.app=create_app(path,config)
        self.server=create_server(self.app,host='127.0.0.1',port=0,threads=8)
        self.base=f'http://127.0.0.1:{self.server.effective_port}'
        self.thread=threading.Thread(target=self.server.run,daemon=True)
        self.thread.start()

    def close(self):
        self.server.close()
        self.server.task_dispatcher.shutdown()
        self.thread.join(timeout=2)

    def call(self,path,actor='east',method='GET',payload=None,key=None,expected=200):
        headers={'Authorization':f'Bearer {TOKENS[actor]}'} if actor else {}
        if key: headers['Idempotency-Key']=key
        data=None
        if payload is not None:
            data=json.dumps(payload).encode();headers['Content-Type']='application/json'
        request=Request(self.base+path,data=data,headers=headers,method=method)
        try:
            with urlopen(request,timeout=40) as response:
                status=response.status;body=response.read();kind=response.headers.get('Content-Type','')
        except HTTPError as response:
            status=response.code;body=response.read();kind=response.headers.get('Content-Type','')
        assert status==expected,(path,status,expected,body[:500])
        return json.loads(body) if 'application/json' in kind else body


def rows(path,sql,params=()):
    db=connect(path)
    try:return [tuple(r) for r in db.execute(sql,params)]
    finally:db.close()


def counts(path):
    return [rows(path,f'SELECT COUNT(*) FROM {table}')[0][0] for table in ('certificates','audit_events','operations')]


def concurrent(fn,n=8):
    barrier=threading.Barrier(n)
    def run(i):barrier.wait();return fn(i)
    with ThreadPoolExecutor(max_workers=n) as pool:return list(pool.map(run,range(n)))


def a1(server):
    before=counts(server.path)
    for actor,foreign_cert,foreign_course,own_serial in [('west',1,1,'DEMO-2-0001'),('east',2,2,'DEMO-1-0001')]:
        listed=server.call('/api/certificates',actor)
        assert [r['serial'] for r in listed['items']]==[own_serial]
        server.call(f'/api/certificates/{foreign_cert}',actor,expected=404)
        server.call(f'/api/certificates/{foreign_cert}/revoke',actor,'POST',expected=404)
        server.call(f'/api/courses/{foreign_course}/issue',actor,'POST',{},'foreign',404)
        exported=server.call('/api/certificates/export.csv',actor).decode()
        assert own_serial in exported and ('DEMO-1' if actor=='west' else 'DEMO-2') not in exported
        server.call('/api/certificates?tenant_id=1',actor,expected=400)
        assert server.call('/api/certificates?search=Alex',actor)['total']==0
    for actor in (None,'invalid'):server.call('/api/certificates',actor,expected=401)
    assert counts(server.path)==before
    east=server.call('/api/courses/1/issue',method='POST',payload={},key='shared-name')
    west=server.call('/api/courses/2/issue','west','POST',{},'shared-name')
    assert east['operation_id']!=west['operation_id']
    for actor,tenant in [('east',1),('west',2)]:
        matches=server.call('/api/certificates?search=Alex',actor)['items']
        assert len(matches)==1 and matches[0]['tenant_id']==tenant and matches[0]['course_title']=='Safety 101'
        export=list(csv.DictReader(io.StringIO(server.call('/api/certificates/export.csv?search=Alex',actor).decode())))
        assert [r['serial_number'] for r in export]==[matches[0]['serial']]
    return {'unauthorized_side_effects':0,'directions_tested':2}


def a2(server):
    before=counts(server.path)
    results=concurrent(lambda _:server.call('/api/courses/1/issue',method='POST',payload={},key='same-key'))
    assert all(r==results[0] for r in results)
    replay=server.call('/api/courses/1/issue',method='POST',payload={},key='same-key')
    assert replay==results[0]
    assert [a-b for a,b in zip(counts(server.path),before)]==[1,1,1]
    assert replay['counts']=={'issued':1,'skipped':2,'failed':0}
    # Different keys still cannot issue duplicate certificates.
    results2=concurrent(lambda i:server.call('/api/courses/1/issue',method='POST',payload={},key=f'new-{i}'))
    assert all(r['counts']['issued']==0 for r in results2)
    assert counts(server.path)[:2]==[before[0]+1,before[1]+1]
    return {'concurrent_same_key_callers':8,'same_response':True,'new_key_callers':8}


def a3(server):
    original=server.call('/api/courses/1/issue',method='POST',payload={},key='misuse')
    before=counts(server.path)
    server.call('/api/courses/3/issue',method='POST',payload={},key='misuse',expected=409)
    server.call('/api/courses/1/issue',method='POST',payload={'changed':True},key='misuse',expected=409)
    assert server.call('/api/courses/1/issue',method='POST',payload={},key='misuse')==original
    assert counts(server.path)==before
    barrier=threading.Barrier(2)
    def race(course):
        barrier.wait()
        req=Request(server.base+f'/api/courses/{course}/issue',data=b'{}',method='POST',headers={
            'Authorization':'Bearer east-demo-token','Content-Type':'application/json','Idempotency-Key':'race'})
        try:
            with urlopen(req,timeout=40) as r:return r.status
        except HTTPError as e:return e.code
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(race,[1,3]))
    assert sorted(statuses)==[200,409]
    return {'conflicting_race_statuses':sorted(statuses),'original_result_preserved':True}


def a4(server):
    result=server.call('/api/courses/1/issue',method='POST',payload={},key='outcomes')
    assert result['counts']=={'issued':1,'skipped':2,'failed':0}
    assert [(o['learner_id'],o['status'],o.get('reason')) for o in result['outcomes']]==[
        (1,'issued',None),(2,'skipped','incomplete'),(3,'skipped','already_certified')]
    assert counts(server.path)==[3,3,1]
    return {'outcomes':result['counts']}


def a5(server):
    for actor,cert,expected,date in [('east',1,'2026-01-11 00:30','2026-01-11'),('west',2,'2026-01-10 21:30','2026-01-10')]:
        assert server.call(f'/api/certificates/{cert}',actor)['issued_local']==expected
        assert server.call('/api/certificates',actor)['items'][0]['issued_local']==expected
        export=list(csv.DictReader(io.StringIO(server.call('/api/certificates/export.csv',actor).decode())))
        assert export[0]['issue_date']==date
    db=connect(server.path)
    fixtures=[(10,'2026-01-10T15:00:00Z','2026-01-11'),(11,'2026-01-10T14:00:00Z','2026-01-11'),
              (12,'2026-01-10T12:59:00Z','2026-01-10'),(13,'2026-07-10T13:30:00Z','2026-07-10')]
    try:
        db.execute('BEGIN IMMEDIATE')
        for ident,timestamp,date in fixtures:
            db.execute('INSERT INTO learners VALUES (?,1,?)',(ident,f'Date learner {ident}'))
            db.execute('INSERT INTO enrollments VALUES (1,1,?,1)',(ident,))
            db.execute("INSERT INTO certificates VALUES (?,1,1,?,?,?,?,'ACTIVE',NULL)",(ident,ident,f'DATE-{ident}',timestamp,date))
        db.commit()
    finally:db.close()
    assert server.call('/api/certificates/13')['issued_local']=='2026-07-10 23:30'
    for direction,expected in [('asc',[12,1,10,11,13]),('desc',[13,1,10,11,12])]:
        result=server.call(f'/api/certificates?sort=issue_date&direction={direction}')
        assert [r['id'] for r in result['items']]==expected
        export=list(csv.DictReader(io.StringIO(server.call(f'/api/certificates/export.csv?sort=issue_date&direction={direction}').decode())))
        assert [r['serial_number'] for r in export]==[r['serial'] for r in result['items']]
    return {'sydney_summer':'2026-01-11 00:30','perth':'2026-01-10 21:30','sydney_winter':'2026-07-10 23:30','date_ties_verified':True}


def a7(server):
    before=counts(server.path)
    result=server.call('/api/certificates/1/revoke',method='POST')
    assert result['status']=='REVOKED'
    repeated=concurrent(lambda _:server.call('/api/certificates/1/revoke',method='POST'))
    assert all(r==result for r in repeated)
    assert counts(server.path)==[before[0],before[1]+1,before[2]]
    assert rows(server.path,"SELECT COUNT(*) FROM audit_events WHERE certificate_id=1 AND action='revoked'")==[(1,)]
    return {'revocation_events':1,'repeat_callers':8}


def failure_case(server):
    result=server.call('/api/courses/1/issue',method='POST',payload={},key='failure')
    assert result['counts']=={'issued':0,'skipped':2,'failed':1}
    assert counts(server.path)==[2,2,1]
    assert server.call('/api/courses/1/issue',method='POST',payload={},key='failure')==result
    return {'orphan_certificates':0,'orphan_audits':0,'failed_response_replayed':True}


def a6(server,expected):
    measurements=[]
    active=threading.Event()
    server.app.config['TEST_EXPORT_OBSERVER']=lambda state: active.set() if state=='started' else active.clear()
    for sort,direction in [('learner','asc'),('issue_date','desc'),('course','asc')]:
        subset=[r for r in expected if 'batch' in r['learner_name'].lower()]
        field={'learner':'learner_name','issue_date':'issue_date','course':'course_title'}[sort]
        # Independent Python ordering, with id ASC even for descending primary keys.
        subset.sort(key=lambda r:r['id'])
        subset.sort(key=lambda r:r[field].lower(),reverse=direction=='desc')
        expected_serials=[r['serial_number'] for r in subset]
        query=urlencode({'search':'Batch','sort':sort,'direction':direction})
        previous=None
        for iteration in range(2):
            start=time.perf_counter()
            req=Request(server.base+'/api/certificates/export.csv?'+query,headers={'Authorization':'Bearer east-demo-token'})
            with urlopen(req,timeout=60) as response:
                first=response.read(256)
                # Keep this response open while a separate HTTP connection reads the list.
                assert active.is_set(),'Export generator must still be active when list request starts'
                list_start=time.perf_counter()
                listing=server.call('/api/certificates?'+query+'&page_size=100')
                list_elapsed=time.perf_counter()-list_start
                assert listing['total']==len(subset)
                assert [r['serial'] for r in listing['items']]==expected_serials[:100]
                body=first+response.read()
            elapsed=time.perf_counter()-start
            assert elapsed<60,elapsed
            exported=list(csv.DictReader(io.StringIO(body.decode('utf-8'))))
            assert [r['serial_number'] for r in exported]==expected_serials
            assert exported==[{k:r[k] for k in ('learner_name','course_title','serial_number','issue_date')} for r in subset]
            digest=hashlib.sha256(body).hexdigest()
            if previous:assert digest==previous
            previous=digest
            measurements.append({'sort':sort,'direction':direction,'iteration':iteration+1,'rows':len(exported),'seconds':round(elapsed,3),'concurrent_list_seconds':round(list_elapsed,3),'export_active_at_list_request':True,'sha256':digest})
    start=time.perf_counter()
    body=server.call('/api/certificates/export.csv')
    elapsed=time.perf_counter()-start
    all_rows=list(csv.DictReader(io.StringIO(body.decode())))
    assert len(all_rows)==100000
    assert len({r['serial_number'] for r in all_rows})==100000
    assert {r['serial_number'] for r in all_rows}=={r['serial_number'] for r in expected}
    assert elapsed<60
    return {'filtered_exports':measurements,'unfiltered_rows':len(all_rows),'unfiltered_seconds':round(elapsed,3)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--scenario',choices=['A1','A2','A3','A4','A5','A6','A7','failure','restart','validation','all'],default='all')
    parser.add_argument('--output',default=str(ROOT/'verification'/'results.json'))
    args=parser.parse_args()
    report={'started_at':datetime.now(timezone.utc).isoformat(),'python':sys.version,'platform':platform.platform(),'checks':[]}
    Path(ROOT/'tmp').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='verification-',dir=ROOT/'tmp') as directory:
        cases={'A1':a1,'A2':a2,'A3':a3,'A4':a4,'A5':a5,'A7':a7,'failure':failure_case,'restart':None,'validation':None,'A6':a6}
        for name,fn in cases.items():
            if args.scenario not in ('all',name):continue
            path=Path(directory)/(name+'.sqlite');server=None;start=time.perf_counter()
            try:
                config=None
                if name=='failure':
                    def fail(_learner):raise sqlite3.IntegrityError('Intentional test-only failure after certificate insert')
                    config={'TEST_ISSUANCE_HOOK':fail}
                expected=seed_large(path) if name=='A6' else None
                server=Server(path,config)
                if name=='restart':
                    original=server.call('/api/courses/1/issue',method='POST',payload={},key='persist')
                    server.call('/api/certificates/1/revoke',method='POST');before=counts(path)
                    server.close();server=Server(path)
                    assert server.call('/api/courses/1/issue',method='POST',payload={},key='persist')==original
                    assert server.call('/api/certificates/1')['status']=='REVOKED'
                    assert counts(path)==before
                    details={'persisted_operation_and_revocation':True}
                elif name=='validation':
                    for query in ('page=0','page=x','page_size=101','sort=bad','direction=bad'):
                        server.call('/api/certificates?'+query,expected=400)
                    server.call('/api/courses/1/issue',method='POST',payload={},expected=400)
                    server.call('/api/courses/1/issue',method='POST',payload=[],key='bad',expected=400)
                    assert server.call('/api/certificates?search=%25')['total']==0
                    db=connect(path)
                    try:
                        try:db.execute('INSERT INTO enrollments VALUES (2,1,4,1)')
                        except sqlite3.IntegrityError:pass
                        else:raise AssertionError('Cross-tenant foreign key accepted')
                    finally:db.close()
                    assert not rows(path,'PRAGMA foreign_key_check')
                    details={'invalid_requests_rejected':True,'cross_tenant_fk_enforced':True}
                else:details=fn(server,expected) if name=='A6' else fn(server)
                result={'scenario':name,'status':'PASS','seconds':round(time.perf_counter()-start,3),'details':details}
            except Exception as e:
                traceback.print_exc();result={'scenario':name,'status':'FAIL','error':str(e),'seconds':round(time.perf_counter()-start,3)}
            finally:
                if server:server.close()
            report['checks'].append(result);print(json.dumps(result),flush=True)
    report['finished_at']=datetime.now(timezone.utc).isoformat()
    output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if all(c['status']=='PASS' for c in report['checks']) else 1


if __name__=='__main__':raise SystemExit(main())
