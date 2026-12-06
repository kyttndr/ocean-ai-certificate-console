"""Isolated browser-test server. Never modifies the default demo database."""
from pathlib import Path
import argparse
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.app import create_app
from backend.db import connect
from waitress import serve

parser=argparse.ArgumentParser()
parser.add_argument('--port',type=int,default=8011)
args=parser.parse_args()
(ROOT/'tmp').mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix='browser-',dir=ROOT/'tmp') as directory:
    path=Path(directory)/'ui.sqlite'
    app=create_app(path)
    db=connect(path)
    db.execute('BEGIN IMMEDIATE')
    for identifier in range(20,35):
        db.execute('INSERT INTO learners VALUES (?,1,?)',(identifier,f'Fixture Learner {identifier}'))
        db.execute('INSERT INTO enrollments VALUES (1,3,?,1)',(identifier,))
        db.execute("INSERT INTO certificates VALUES (?,1,3,?,?,?,?,'ACTIVE',NULL)",
                   (identifier,identifier,f'UI-{identifier}','2026-01-10T13:30:00Z','2026-01-11'))
        db.execute("INSERT INTO audit_events (tenant_id,actor_id,certificate_id,action,occurred_at) VALUES (1,1,?,'issued',?)",(identifier,'2026-01-10T13:30:00Z'))
    db.commit();db.close()
    serve(app,host='127.0.0.1',port=args.port,threads=8)
