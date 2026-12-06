"""Additional assessment review regressions, using isolated real HTTP servers."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
if sys.prefix == sys.base_prefix and VENV.exists():
    raise SystemExit(subprocess.call([str(VENV), str(Path(__file__).resolve()), *sys.argv[1:]], cwd=ROOT))
sys.path.insert(0, str(ROOT))

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import sqlite3
import tempfile
import threading
import time
import traceback
from unittest.mock import patch
from scripts.verify import Server, counts, rows
from backend.db import connect, local_values


def oversized_ids(server):
    identifier = 2**63
    before = counts(server.path)
    server.call(f'/api/certificates/{identifier}', expected=404)
    server.call(f'/api/certificates/{identifier}/revoke', method='POST', expected=404)
    server.call(f'/api/courses/{identifier}/issue', method='POST', payload={}, key='overflow', expected=404)
    assert counts(server.path) == before
    return {'oversized_ids': '404 with no side effects'}


def changed_json_type(server):
    original = server.call('/api/courses/1/issue', method='POST', payload={}, key='payload-types')
    before = counts(server.path)
    for payload in ([], 'changed', 42, False):
        server.call('/api/courses/1/issue', method='POST', payload=payload, key='payload-types', expected=409)
    assert server.call('/api/courses/1/issue', method='POST', payload={}, key='payload-types') == original
    assert counts(server.path) == before
    return {'changed_json_types': '409; stored operation unchanged'}


def detail_snapshot(server):
    """Commit a revocation between detail's certificate and audit SELECTs."""
    certificate_read = threading.Event()
    continue_read = threading.Event()
    real_connect = connect

    def observed_connect(path):
        connection = real_connect(path)
        def trace(sql):
            if 'SELECT action,occurred_at' in sql:
                certificate_read.set()
                if not continue_read.wait(5):
                    raise TimeoutError('Review test did not release audit read')
        connection.set_trace_callback(trace)
        return connection

    with patch('backend.app.connect', observed_connect):
        with ThreadPoolExecutor(max_workers=1) as pool:
            response = pool.submit(server.call, '/api/certificates/1')
            try:
                assert certificate_read.wait(5), 'Detail did not reach its audit SELECT'
                db = real_connect(server.path)
                try:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute("UPDATE certificates SET status='REVOKED',revoked_at='2026-12-06T20:00:00Z' WHERE id=1")
                    db.execute("INSERT INTO audit_events (tenant_id,actor_id,certificate_id,action,occurred_at) VALUES (1,1,1,'revoked','2026-12-06T20:00:00Z')")
                    db.commit()
                finally:
                    db.close()
            finally:
                continue_read.set()
            detail = response.result(timeout=5)
    actions = [event['action'] for event in detail['audit']]
    assert detail['status'] == 'ACTIVE' and actions == ['issued'], (detail['status'], actions)
    final = server.call('/api/certificates/1')
    assert final['status'] == 'REVOKED' and len(final['audit']) == 2
    return {'overlapping_read': 'consistent original snapshot', 'subsequent_read': 'revoked with audit'}


def seed_extra_eligible(path):
    db = connect(path)
    try:
        db.execute('BEGIN IMMEDIATE')
        for identifier in (10, 11):
            db.execute('INSERT INTO learners VALUES (?,1,?)', (identifier, f'Review Learner {identifier}'))
            db.execute('INSERT INTO enrollments VALUES (1,1,?,1)', (identifier,))
        db.commit()
    finally:
        db.close()


def partial_failure(server):
    seed_extra_eligible(server.path)
    def fail_second(identifier):
        if identifier == 10:
            raise sqlite3.IntegrityError('Review: fail second eligible learner after insert')
    server.app.config['TEST_ISSUANCE_HOOK'] = fail_second
    result = server.call('/api/courses/1/issue', method='POST', payload={}, key='partial')
    assert result['counts'] == {'issued': 2, 'skipped': 2, 'failed': 1}
    assert counts(server.path) == [4, 4, 1]
    assert rows(server.path, 'SELECT COUNT(*) FROM certificates WHERE learner_id=10') == [(0,)]
    assert server.call('/api/courses/1/issue', method='POST', payload={}, key='partial') == result
    del server.app.config['TEST_ISSUANCE_HOOK']
    recovered = server.call('/api/courses/1/issue', method='POST', payload={}, key='recover-failed')
    assert recovered['counts'] == {'issued': 1, 'skipped': 4, 'failed': 0}
    return {'successful_neighbors_preserved': True, 'failed_learner_recoverable_under_new_key': True}


def whole_operation_rollback(server):
    seed_extra_eligible(server.path)
    before = counts(server.path)
    def infrastructure_failure(identifier):
        if identifier == 10:
            raise sqlite3.OperationalError('Review: simulated infrastructure failure')
    server.app.config['TEST_ISSUANCE_HOOK'] = infrastructure_failure
    server.call('/api/courses/1/issue', method='POST', payload={}, key='infrastructure', expected=500)
    assert counts(server.path) == before
    del server.app.config['TEST_ISSUANCE_HOOK']
    result = server.call('/api/courses/1/issue', method='POST', payload={}, key='infrastructure')
    assert result['counts'] == {'issued': 3, 'skipped': 2, 'failed': 0}
    assert counts(server.path) == [before[0]+3, before[1]+3, before[2]+1]
    return {'whole_transaction_rolled_back': True, 'same_key_retry_succeeds': True}


def revoked_and_empty(server):
    server.call('/api/certificates/1/revoke', method='POST')
    result = server.call('/api/courses/1/issue', method='POST', payload={}, key='revoked-existing')
    existing = next(o for o in result['outcomes'] if o['learner_id'] == 3)
    assert existing['status'] == 'skipped' and existing['reason'] == 'already_certified'
    assert rows(server.path, 'SELECT COUNT(*) FROM certificates WHERE learner_id=3') == [(1,)]
    db = connect(server.path)
    try:
        db.execute("INSERT INTO courses VALUES (10,1,'Empty course')")
    finally:
        db.close()
    empty = server.call('/api/courses/10/issue', method='POST', payload={}, key='empty')
    assert empty['outcomes'] == [] and empty['counts'] == {'issued': 0, 'skipped': 0, 'failed': 0}
    assert server.call('/api/courses/10/issue', method='POST', payload={}, key='empty') == empty
    assert server.call('/api/certificates/export.csv?search=does-not-exist') == b'learner_name,course_title,serial_number,issue_date\r\n'
    return {'revoked_not_reissued': True, 'empty_operation_replayed': True, 'empty_csv_header': True}


def dst_transitions(_server):
    cases = [('2026-04-04T15:59:00Z', '2026-04-05 02:59'),
             ('2026-04-04T16:00:00Z', '2026-04-05 02:00'),
             ('2026-10-03T15:59:00Z', '2026-10-04 01:59'),
             ('2026-10-03T16:00:00Z', '2026-10-04 03:00')]
    for timestamp, expected in cases:
        date, local = local_values(timestamp, 'Australia/Sydney')
        assert local == expected and date == expected[:10], (timestamp, date, local)
    return {'sydney_fold_and_gap': 'four exact UTC conversion boundaries verified'}


CASES = {'oversized_ids': oversized_ids, 'changed_json_type': changed_json_type,
         'detail_snapshot': detail_snapshot, 'partial_failure': partial_failure,
         'whole_operation_rollback': whole_operation_rollback,
         'revoked_and_empty': revoked_and_empty, 'dst_transitions': dst_transitions}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default=str(ROOT / 'verification' / 'review-results.json'))
    args = parser.parse_args()
    (ROOT / 'tmp').mkdir(exist_ok=True)
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'checks': []}
    with tempfile.TemporaryDirectory(prefix='review-', dir=ROOT / 'tmp') as directory:
        for name, check in CASES.items():
            server = Server(Path(directory) / (name + '.sqlite'))
            start = time.perf_counter()
            try:
                details = check(server)
                result = {'scenario': name, 'status': 'PASS', 'details': details}
            except Exception as error:
                traceback.print_exc()
                result = {'scenario': name, 'status': 'FAIL', 'error': str(error)}
            finally:
                server.close()
            result['seconds'] = round(time.perf_counter()-start, 3)
            report['checks'].append(result)
            print(json.dumps(result), flush=True)
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    Path(args.output).write_text(json.dumps(report, indent=2), encoding='utf-8')
    return int(any(result['status'] != 'PASS' for result in report['checks']))


if __name__ == '__main__':
    raise SystemExit(main())
