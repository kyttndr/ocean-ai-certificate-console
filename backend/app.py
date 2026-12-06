import argparse
import csv
from functools import wraps
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import uuid

from flask import Flask, g, jsonify, request, Response, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.routing import BaseConverter, ValidationError
from .db import connect, initialize, local_values, utc_now

ROOT = Path(__file__).resolve().parents[1]
SORTS = {'learner': 'l.name COLLATE NOCASE', 'course': 'co.title COLLATE NOCASE',
         'serial': 'c.serial COLLATE NOCASE', 'issue_date': 'c.issue_date', 'status': 'c.status'}
SELECT = '''SELECT c.*, l.name AS learner_name, co.title AS course_title
 FROM certificates c JOIN learners l ON l.id=c.learner_id AND l.tenant_id=c.tenant_id
 JOIN courses co ON co.id=c.course_id AND co.tenant_id=c.tenant_id'''


class APIError(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status


class DatabaseIDConverter(BaseConverter):
    """Reject IDs outside SQLite's positive signed-64-bit domain before SQL binding."""
    regex = r'[0-9]{1,19}'

    def to_python(self, value):
        identifier = int(value)
        if not 1 <= identifier <= 2**63 - 1:
            raise ValidationError()
        return identifier


def create_app(database, test_config=None):
    initialize(database)
    app = Flask(__name__, static_folder=None)
    app.url_map.converters['dbid'] = DatabaseIDConverter
    app.config.update(DATABASE=str(database), MAX_CONTENT_LENGTH=16384)
    if test_config:
        app.config.update(test_config)

    def db():
        if 'db' not in g:
            g.db = connect(app.config['DATABASE'])
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop('db', None)
        if connection is not None:
            connection.close()

    @app.errorhandler(APIError)
    def api_error(error):
        return jsonify(error=error.message), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(sqlite3.OperationalError)
    def database_error(error):
        app.logger.exception('Database operation failed')
        if 'locked' in str(error).lower() or 'busy' in str(error).lower():
            return jsonify(error='Database busy. Retry with the same idempotency key.'), 503, {'Retry-After':'1'}
        return jsonify(error='Database operation failed; no success is being reported.'), 500

    @app.errorhandler(Exception)
    def unexpected_error(error):
        app.logger.exception('Unexpected request error')
        return jsonify(error='Unexpected server error.'), 500

    def actor_required(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            authorization = request.headers.get('Authorization','')
            token = authorization.removeprefix('Bearer ') if authorization.startswith('Bearer ') else ''
            actor = db().execute('''SELECT a.id,a.tenant_id,a.email,t.name AS tenant_name,t.timezone
                FROM admins a JOIN tenants t ON t.id=a.tenant_id WHERE a.token=?''',(token,)).fetchone()
            if actor is None:
                raise APIError('A valid demo actor token is required.',401)
            g.actor = dict(actor)
            return fn(*args, **kwargs)
        return wrapped

    def serialize(row):
        item = dict(row)
        item['issued_local'] = local_values(item['issued_at'],g.actor['timezone'])[1]
        item['timezone'] = g.actor['timezone']
        return item

    def query_parts():
        allowed = {'search','sort','direction','page','page_size'}
        if set(request.args) - allowed:
            raise APIError('Unsupported query parameter.')
        search = request.args.get('search','').strip()
        if len(search) > 200:
            raise APIError('Search is limited to 200 characters.')
        sort = request.args.get('sort','issue_date')
        direction = request.args.get('direction','desc')
        if sort not in SORTS or direction not in ('asc','desc'):
            raise APIError('Unsupported sort or direction.')
        where = ' WHERE c.tenant_id=?'
        params = [g.actor['tenant_id']]
        if search:
            escaped = search.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
            where += " AND (l.name LIKE ? ESCAPE '\\' OR c.serial LIKE ? ESCAPE '\\')"
            params.extend([f'%{escaped}%', f'%{escaped}%'])
        return where, params, f' ORDER BY {SORTS[sort]} {direction.upper()}, c.id ASC'

    def certificate(cert_id):
        row = db().execute(SELECT+' WHERE c.tenant_id=? AND c.id=?',(g.actor['tenant_id'],cert_id)).fetchone()
        if row is None:
            raise APIError('Certificate not found.',404)
        return row

    def certificate_with_audit(cert_id):
        result = serialize(certificate(cert_id))
        result['audit'] = [dict(r) for r in db().execute('''SELECT action,occurred_at,a.email AS actor
            FROM audit_events e JOIN admins a ON a.id=e.actor_id AND a.tenant_id=e.tenant_id
            WHERE e.tenant_id=? AND e.certificate_id=? ORDER BY e.id''',(g.actor['tenant_id'],cert_id))]
        return result

    @app.get('/api/me')
    @actor_required
    def me():
        return jsonify(g.actor)

    @app.get('/api/courses')
    @actor_required
    def courses():
        return jsonify(items=[dict(r) for r in db().execute('SELECT id,title FROM courses WHERE tenant_id=? ORDER BY title,id',(g.actor['tenant_id'],))])

    @app.get('/api/certificates')
    @actor_required
    def certificates():
        where, params, order = query_parts()
        try:
            page = int(request.args.get('page','1'))
            size = int(request.args.get('page_size','20'))
        except ValueError:
            raise APIError('Page and page_size must be integers.')
        if page < 1 or page > 1000000 or size < 1 or size > 100:
            raise APIError('Page must be 1..1000000; page_size must be 1..100.')
        connection = db()
        connection.execute('BEGIN')
        try:
            count = connection.execute('SELECT COUNT(*) FROM ('+SELECT+where+')',params).fetchone()[0]
            rows = connection.execute(SELECT+where+order+' LIMIT ? OFFSET ?',[*params,size,(page-1)*size]).fetchall()
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return jsonify(items=[serialize(r) for r in rows],total=count,page=page,page_size=size)

    @app.get('/api/certificates/<dbid:cert_id>')
    @actor_required
    def detail(cert_id):
        connection = db()
        connection.execute('BEGIN')
        try:
            result = certificate_with_audit(cert_id)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return jsonify(result)

    @app.post('/api/courses/<dbid:course_id>/issue')
    @actor_required
    def issue(course_id):
        key = request.headers.get('Idempotency-Key','').strip()
        if not key or len(key) > 128:
            raise APIError('Idempotency-Key is required (1..128 characters).')
        payload = request.get_json()
        # Include the entire payload in the fingerprint before checking unsupported fields.
        # Reusing a stored key with any changed payload is always a conflict.
        fingerprint = hashlib.sha256(json.dumps({'course_id':course_id,'payload':payload},sort_keys=True,separators=(',',':')).encode()).hexdigest()
        connection = db()
        connection.execute('BEGIN IMMEDIATE')
        try:
            prior = connection.execute('SELECT fingerprint,result_json FROM operations WHERE tenant_id=? AND actor_id=? AND idempotency_key=?',
                (g.actor['tenant_id'],g.actor['id'],key)).fetchone()
            if prior:
                if prior['fingerprint'] != fingerprint:
                    raise APIError('Idempotency key was already used with a different request.',409)
                result = json.loads(prior['result_json'])
                connection.commit()
                return jsonify(result)
            if not isinstance(payload,dict):
                raise APIError('A JSON object is required.')
            if payload:
                raise APIError('Bulk issue accepts an empty JSON object; the course is in the URL.')
            course = connection.execute('SELECT id FROM courses WHERE tenant_id=? AND id=?',(g.actor['tenant_id'],course_id)).fetchone()
            if course is None:
                raise APIError('Course not found.',404)
            operation_id = str(uuid.uuid4())
            timestamp = utc_now()
            connection.execute('INSERT INTO operations VALUES (?,?,?,?,?,?,?)',
                (operation_id,g.actor['tenant_id'],g.actor['id'],key,fingerprint,'{}',timestamp))
            enrollments = connection.execute('''SELECT e.learner_id,e.completed,l.name,c.id AS certificate_id
                FROM enrollments e JOIN learners l ON l.id=e.learner_id AND l.tenant_id=e.tenant_id
                LEFT JOIN certificates c ON c.tenant_id=e.tenant_id AND c.course_id=e.course_id AND c.learner_id=e.learner_id
                WHERE e.tenant_id=? AND e.course_id=? ORDER BY e.learner_id''',(g.actor['tenant_id'],course_id)).fetchall()
            outcomes = []
            for enrollment in enrollments:
                outcome = {'learner_id':enrollment['learner_id'],'learner_name':enrollment['name']}
                if not enrollment['completed']:
                    outcome.update(status='skipped',reason='incomplete')
                elif enrollment['certificate_id']:
                    outcome.update(status='skipped',reason='already_certified',certificate_id=enrollment['certificate_id'])
                else:
                    connection.execute('SAVEPOINT learner')
                    try:
                        serial = 'CERT-'+uuid.uuid4().hex.upper()
                        cursor = connection.execute('''INSERT INTO certificates
                            (tenant_id,course_id,learner_id,serial,issued_at,issue_date,status) VALUES (?,?,?,?,?,?,'ACTIVE')''',
                            (g.actor['tenant_id'],course_id,enrollment['learner_id'],serial,timestamp,local_values(timestamp,g.actor['timezone'])[0]))
                        cert_id = cursor.lastrowid
                        # Only injected by the isolated test runner; no request can enable this hook.
                        hook = app.config.get('TEST_ISSUANCE_HOOK')
                        if hook:
                            hook(enrollment['learner_id'])
                        connection.execute('''INSERT INTO audit_events
                            (tenant_id,actor_id,certificate_id,action,occurred_at,operation_id) VALUES (?,?,?,'issued',?,?)''',
                            (g.actor['tenant_id'],g.actor['id'],cert_id,timestamp,operation_id))
                        connection.execute('RELEASE learner')
                        outcome.update(status='issued',certificate_id=cert_id,serial=serial)
                    except sqlite3.IntegrityError:
                        connection.execute('ROLLBACK TO learner')
                        connection.execute('RELEASE learner')
                        app.logger.exception('Learner issuance failed')
                        outcome.update(status='failed',reason='issuance_failed')
                outcomes.append(outcome)
            result = {'operation_id':operation_id,'status':'completed','course_id':course_id,'outcomes':outcomes,
                      'counts':{status:sum(o['status']==status for o in outcomes) for status in ('issued','skipped','failed')}}
            connection.execute('UPDATE operations SET result_json=? WHERE id=?',(json.dumps(result),operation_id))
            connection.commit()
            return jsonify(result)
        except Exception:
            connection.rollback()
            raise

    @app.post('/api/certificates/<dbid:cert_id>/revoke')
    @actor_required
    def revoke(cert_id):
        connection = db()
        connection.execute('BEGIN IMMEDIATE')
        try:
            certificate(cert_id)
            timestamp = utc_now()
            updated = connection.execute("UPDATE certificates SET status='REVOKED',revoked_at=? WHERE tenant_id=? AND id=? AND status='ACTIVE'",(timestamp,g.actor['tenant_id'],cert_id)).rowcount
            if updated:
                connection.execute("INSERT INTO audit_events (tenant_id,actor_id,certificate_id,action,occurred_at) VALUES (?,?,?,'revoked',?)",(g.actor['tenant_id'],g.actor['id'],cert_id,timestamp))
            result = certificate_with_audit(cert_id)
            connection.commit()
            return jsonify(result)
        except Exception:
            connection.rollback()
            raise

    @app.get('/api/certificates/export.csv')
    @actor_required
    def export():
        where, params, order = query_parts()
        # This dedicated connection belongs to the generator, not Flask's request teardown.
        connection = connect(app.config['DATABASE'])
        try:
            connection.execute('BEGIN')
            cursor = connection.execute(SELECT+where+order,params)
        except Exception:
            connection.close()
            raise
        def generate():
            buffer = io.StringIO(newline='')
            writer = csv.writer(buffer)
            observer = app.config.get('TEST_EXPORT_OBSERVER')
            try:
                if observer:
                    observer('started')
                writer.writerow(['learner_name','course_title','serial_number','issue_date'])
                yield buffer.getvalue()
                while True:
                    rows = cursor.fetchmany(500)
                    if not rows:
                        break
                    buffer.seek(0)
                    buffer.truncate(0)
                    for row in rows:
                        writer.writerow([row['learner_name'],row['course_title'],row['serial'],row['issue_date']])
                    yield buffer.getvalue()
            finally:
                connection.close()
                if observer:
                    observer('finished')
        response = Response(generate(),mimetype='text/csv',headers={
            'Content-Disposition':'attachment; filename="certificates.csv"',
            'Cache-Control':'no-store'})
        response.call_on_close(connection.close)
        return response

    @app.get('/')
    def index():
        return send_from_directory(ROOT/'frontend'/'dist','index.html')

    @app.get('/assets/<path:filename>')
    def assets(filename):
        return send_from_directory(ROOT/'frontend'/'dist'/'assets',filename)

    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--database',default=str(ROOT/'data'/'demo.sqlite'))
    parser.add_argument('--port',type=int,default=8000)
    args = parser.parse_args()
    from waitress import serve
    serve(create_app(args.database),host='127.0.0.1',port=args.port,threads=8)
