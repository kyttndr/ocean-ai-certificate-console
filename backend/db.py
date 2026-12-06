import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, timezone TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admins (
 id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id),
 email TEXT NOT NULL UNIQUE, token TEXT NOT NULL UNIQUE,
 UNIQUE(tenant_id, id)
);
CREATE TABLE IF NOT EXISTS courses (
 id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id),
 title TEXT NOT NULL, UNIQUE(tenant_id, id)
);
CREATE TABLE IF NOT EXISTS learners (
 id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id),
 name TEXT NOT NULL, UNIQUE(tenant_id, id)
);
CREATE TABLE IF NOT EXISTS enrollments (
 tenant_id INTEGER NOT NULL, course_id INTEGER NOT NULL, learner_id INTEGER NOT NULL,
 completed INTEGER NOT NULL CHECK(completed IN (0,1)),
 PRIMARY KEY(tenant_id, course_id, learner_id),
 FOREIGN KEY(tenant_id,course_id) REFERENCES courses(tenant_id,id),
 FOREIGN KEY(tenant_id,learner_id) REFERENCES learners(tenant_id,id)
);
CREATE TABLE IF NOT EXISTS operations (
 id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL, actor_id INTEGER NOT NULL,
 idempotency_key TEXT NOT NULL, fingerprint TEXT NOT NULL,
 result_json TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(tenant_id,actor_id,idempotency_key), UNIQUE(tenant_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES admins(tenant_id,id)
);
CREATE TABLE IF NOT EXISTS certificates (
 id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, course_id INTEGER NOT NULL,
 learner_id INTEGER NOT NULL, serial TEXT NOT NULL UNIQUE,
 issued_at TEXT NOT NULL, issue_date TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('ACTIVE','REVOKED')),
 revoked_at TEXT,
 UNIQUE(tenant_id,course_id,learner_id), UNIQUE(tenant_id,id),
 FOREIGN KEY(tenant_id,course_id,learner_id) REFERENCES enrollments(tenant_id,course_id,learner_id)
);
CREATE TABLE IF NOT EXISTS audit_events (
 id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, actor_id INTEGER NOT NULL,
 certificate_id INTEGER NOT NULL, action TEXT NOT NULL CHECK(action IN ('issued','revoked')),
 occurred_at TEXT NOT NULL, operation_id TEXT,
 UNIQUE(certificate_id,action),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES admins(tenant_id,id),
 FOREIGN KEY(tenant_id,certificate_id) REFERENCES certificates(tenant_id,id),
 FOREIGN KEY(tenant_id,operation_id) REFERENCES operations(tenant_id,id)
);
CREATE INDEX IF NOT EXISTS certificates_date ON certificates(tenant_id,issue_date,id);
CREATE INDEX IF NOT EXISTS certificates_learner ON certificates(tenant_id,learner_id);
CREATE INDEX IF NOT EXISTS certificates_course ON certificates(tenant_id,course_id);
CREATE INDEX IF NOT EXISTS learners_name ON learners(tenant_id,name COLLATE NOCASE,id);
"""


def connect(path):
    connection = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    connection.execute('PRAGMA busy_timeout=30000')
    return connection


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def local_values(timestamp, zone):
    local = datetime.fromisoformat(timestamp.replace('Z', '+00:00')).astimezone(ZoneInfo(zone))
    return local.strftime('%Y-%m-%d'), local.strftime('%Y-%m-%d %H:%M')


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(SCHEMA)
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT COUNT(*) FROM tenants').fetchone()[0]:
            db.commit()
            return
        db.executemany('INSERT INTO tenants VALUES (?,?,?)', [
            (1,'East','Australia/Sydney'), (2,'West','Australia/Perth')])
        db.executemany('INSERT INTO admins VALUES (?,?,?,?)', [
            (1,1,'alice@east.test','east-demo-token'), (2,2,'bob@west.test','west-demo-token')])
        db.executemany('INSERT INTO courses VALUES (?,?,?)', [
            (1,1,'Safety 101'), (2,2,'Safety 101'), (3,1,'Incident Response')])
        db.executemany('INSERT INTO learners VALUES (?,?,?)', [
            (1,1,'Alex Lee'), (2,1,'Morgan Chen'), (3,1,'Sam Rivera'),
            (4,2,'Alex Lee'), (5,2,'Taylor Kim'), (6,2,'Casey Jones')])
        db.executemany('INSERT INTO enrollments VALUES (?,?,?,?)', [
            (1,1,1,1),(1,1,2,0),(1,1,3,1),(2,2,4,1),(2,2,5,0),(2,2,6,1),(1,3,1,1)])
        timestamp = '2026-01-10T13:30:00Z'
        for cert_id, tenant, course, learner, zone in [
            (1,1,1,3,'Australia/Sydney'), (2,2,2,6,'Australia/Perth')]:
            db.execute('INSERT INTO certificates VALUES (?,?,?,?,?,?,?,?,?)',
                       (cert_id,tenant,course,learner,f'DEMO-{tenant}-0001',timestamp,
                        local_values(timestamp,zone)[0],'ACTIVE',None))
            db.execute('INSERT INTO audit_events (tenant_id,actor_id,certificate_id,action,occurred_at) VALUES (?,?,?,?,?)',
                       (tenant,tenant,cert_id,'issued',timestamp))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
