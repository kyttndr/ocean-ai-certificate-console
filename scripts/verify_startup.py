"""Exercise the documented startup command in an isolated, dependency-free copy."""
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request,urlopen

ROOT=Path(__file__).resolve().parents[1]


def main():
    (ROOT/'tmp').mkdir(exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='clean-start-',dir=ROOT/'tmp')).resolve()
    assert work.is_relative_to((ROOT/'tmp').resolve())
    log_path=ROOT/'verification'/'startup.log'
    report={'isolated_copy':str(work),'initially_absent':['.venv','frontend/node_modules','frontend/dist','data'],'checks':[]}
    for folder in ('backend','frontend','scripts'):
        shutil.copytree(ROOT/folder,work/folder,ignore=shutil.ignore_patterns('node_modules','dist','__pycache__','test-results'))
    shutil.copy2(ROOT/'requirements.txt',work/'requirements.txt')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    def call(path,method='GET',key=None):
        headers={'Authorization':'Bearer east-demo-token'}
        if key:headers.update({'Idempotency-Key':key,'Content-Type':'application/json'})
        with urlopen(Request(base+path,headers=headers,method=method,data=b'{}' if key else None),timeout=2) as response:
            return json.loads(response.read()) if '/api/' in path else response.read()
    def stop(process):
        if os.name=='nt':
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        else:
            import signal
            os.killpg(process.pid,signal.SIGTERM)
        process.wait(timeout=10)
    try:
        with log_path.open('w',encoding='utf-8') as log:
            for iteration in range(2):
                start=time.monotonic()
                process=subprocess.Popen([sys.executable,'scripts/start.py','--port',str(port)],cwd=work,stdout=log,stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,start_new_session=os.name!='nt')
                try:
                    while True:
                        if process.poll() is not None:raise RuntimeError('Startup exited; see verification/startup.log')
                        try:html=call('/');break
                        except Exception:
                            if time.monotonic()-start>180:raise TimeoutError('Startup did not become ready in 180 seconds')
                            time.sleep(.25)
                    assert b'<div id="root"></div>' in html
                    asset=re.search(rb'src="([^"]+\.js)"',html).group(1).decode()
                    assert len(call(asset))>10000
                    assert call('/api/me')['email']=='alice@east.test'
                    if iteration==0:
                        assert call('/api/certificates')['total']==1
                        original=call('/api/courses/1/issue','POST','startup-persist')
                        assert original['counts']['issued']==1
                        call('/api/certificates/1/revoke','POST')
                    else:
                        assert call('/api/certificates')['total']==2
                        assert call('/api/courses/1/issue','POST','startup-persist')==original
                        assert call('/api/certificates/1')['status']=='REVOKED'
                    report['checks'].append({'run':iteration+1,'status':'PASS','seconds':round(time.monotonic()-start,2),
                        'checks':['built_frontend_served','actor_resolved','database_persisted' if iteration else 'demo_seeded']})
                finally:stop(process)
            # Browser verification must also work before the acceptance runner creates tmp/.
            assert not (work/'tmp').exists()
            interpreter=work/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
            start=time.monotonic()
            process=subprocess.Popen([str(interpreter),'scripts/ui_server.py','--port',str(port)],cwd=work,stdout=log,stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,start_new_session=os.name!='nt')
            try:
                while True:
                    if process.poll() is not None:raise RuntimeError('Browser fixture startup exited; see verification/startup.log')
                    try:listing=call('/api/certificates');break
                    except Exception:
                        if time.monotonic()-start>15:raise TimeoutError('Browser fixture startup timed out')
                        time.sleep(.1)
                assert listing['total']==16
                report['checks'].append({'run':'browser_fixture','status':'PASS','seconds':round(time.monotonic()-start,2),
                    'checks':['starts_without_preexisting_tmp','isolated_fixture_seeded']})
            finally:stop(process)
    finally:
        (ROOT/'verification'/'startup-results.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        # Only the fresh copy created by this invocation is eligible for recursive cleanup.
        assert work.is_relative_to((ROOT/'tmp').resolve()) and work.name.startswith('clean-start-')
        shutil.rmtree(work)
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
