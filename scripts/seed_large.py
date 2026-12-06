"""Create a separate deterministic export fixture; refuses the default demo database."""
import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
if __name__=='__main__' and sys.prefix==sys.base_prefix and VENV.exists():
    raise SystemExit(subprocess.call([str(VENV),str(Path(__file__).resolve()),*sys.argv[1:]],cwd=ROOT))
sys.path.insert(0,str(ROOT))
from backend.db import connect, initialize, local_values


def seed_large(path, count=100000):
    path = Path(path).resolve()
    if path == (ROOT/'data'/'demo.sqlite').resolve():
        raise ValueError('Use a separate database: the default quick-start dataset is protected.')
    if count < 1:
        raise ValueError('Count must be positive.')
    initialize(path)
    db = connect(path)
    expected = []
    try:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM learners WHERE id>=1000 LIMIT 1').fetchone():
            raise ValueError('Large fixture already exists. Use a new database path.')
        # The freshly seeded East certificate counts toward the requested total.
        expected.append(dict(learner_name='Sam Rivera',course_title='Safety 101',serial_number='DEMO-1-0001',issue_date='2026-01-11',id=1))
        for start in range(0,count-1,1000):
            learners,enrollments,certificates,audits = [],[],[],[]
            for i in range(start,min(start+1000,count-1)):
                identifier=1000+i
                name = f'Batch {i%100:03d}' if i%3 else f'Other {i%100:03d}'
                if i in (1,2,4):
                    name = {1:'Batch, comma',2:'Batch "quoted"',4:'Batch line\nbreak 中文'}[i]
                timestamp=(datetime(2026,1,1,13,30,tzinfo=timezone.utc)+timedelta(days=i%30)).isoformat().replace('+00:00','Z')
                local_date=local_values(timestamp,'Australia/Sydney')[0]
                serial=f'LOAD-EAST-{i:06d}'
                learners.append((identifier,1,name))
                enrollments.append((1,1,identifier,1))
                certificates.append((identifier,1,1,identifier,serial,timestamp,local_date,'ACTIVE',None))
                audits.append((1,1,identifier,'issued',timestamp))
                expected.append(dict(learner_name=name,course_title='Safety 101',serial_number=serial,issue_date=local_date,id=identifier))
            db.executemany('INSERT INTO learners VALUES (?,?,?)',learners)
            db.executemany('INSERT INTO enrollments VALUES (?,?,?,?)',enrollments)
            db.executemany('INSERT INTO certificates VALUES (?,?,?,?,?,?,?,?,?)',certificates)
            db.executemany('INSERT INTO audit_events (tenant_id,actor_id,certificate_id,action,occurred_at) VALUES (?,?,?,?,?)',audits)
        # Adversarial West row matches the same search and sort values.
        identifier=1000+count
        db.execute('INSERT INTO learners VALUES (?,?,?)',(identifier,2,'Batch 001'))
        db.execute('INSERT INTO enrollments VALUES (?,?,?,?)',(2,2,identifier,1))
        db.execute('INSERT INTO certificates VALUES (?,?,?,?,?,?,?,?,?)',(identifier,2,2,identifier,'LOAD-WEST-000001','2026-01-01T13:30:00Z','2026-01-01','ACTIVE',None))
        db.execute('INSERT INTO audit_events (tenant_id,actor_id,certificate_id,action,occurred_at) VALUES (?,?,?,?,?)',(2,2,identifier,'issued','2026-01-01T13:30:00Z'))
        db.commit()
        return expected
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--database',required=True)
    parser.add_argument('--count',type=int,default=100000)
    args=parser.parse_args()
    print(f'Created {len(seed_large(args.database,args.count)):,} East certificates in {args.database}')
