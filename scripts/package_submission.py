"""Package a clean committed source tree and full reachable Git history; verify both."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    'README.md', 'SUBMISSION_CHECKLIST.md', 'AGENTS.md', 'written-answers.md',
    'requirements.txt', 'frontend/package.json', 'frontend/package-lock.json',
    'backend/app.py', 'backend/db.py', 'frontend/src/main.jsx',
    'scripts/start.py', 'scripts/verify.py', 'scripts/review_checks.py',
    'scripts/seed_large.py', 'scripts/export_evidence.py', 'scripts/package_submission.py',
    'ai/session-index.csv', 'ai/decision-log.md', 'ai/completeness.md', 'ai/capture.json',
    'verification/results.json', 'verification/review-results.json',
    'verification/ui-results.json', 'verification/startup-results.json',
    'verification/final-review.md',
]


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', *args], cwd=cwd, stderr=subprocess.PIPE)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    if git('status', '--porcelain').strip():
        raise SystemExit('Commit all intended changes first; packaging only accepts a clean working tree.')
    commit = git('rev-parse', 'HEAD').decode().strip()
    branch = git('symbolic-ref', '--short', 'HEAD').decode().strip()
    history_count = int(git('rev-list', '--count', 'HEAD'))
    source_archive = git('archive', '--format=zip', 'HEAD')
    with zipfile.ZipFile(io.BytesIO(source_archive)) as source_zip:
        files = {info.filename: source_zip.read(info) for info in source_zip.infolist() if not info.is_dir()}
    missing = sorted(set(REQUIRED) - set(files))
    if missing:
        raise SystemExit(f'Missing required committed files: {missing}')
    if not any(name.startswith('ai/sessions/') and name.endswith('.jsonl') for name in files):
        raise SystemExit('No original AI session export is present.')
    excluded = {'.venv', 'node_modules', '__pycache__', '.git', 'data', 'tmp', 'test-results'}
    for name in files:
        parts = Path(name).parts
        if set(parts) & excluded or name.startswith(('frontend/dist/', 'output/submission/')):
            raise SystemExit(f'Generated/private local runtime file unexpectedly tracked: {name}')
    capture = json.loads(files['ai/capture.json'])
    output = ROOT / 'output' / 'submission' / commit[:12]
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / 'repository.bundle'
    git('bundle', 'create', str(bundle), 'HEAD', f'refs/heads/{branch}')
    git('bundle', 'verify', str(bundle))
    manifest = {
        'packaged_at': datetime.now(timezone.utc).isoformat(),
        'commit': commit, 'branch': branch, 'history_commit_count': history_count,
        'source_file_count': len(files),
        'evidence_capture': capture,
        'section6': {'bytes': len(files['written-answers.md']),
                     'sha256': sha256(files['written-answers.md']),
                     'candidate_confirmation_required': True},
        'readiness': 'Candidate must complete the submission checklist before sending.',
        'files': {f'source/{name}': {'bytes': len(data), 'sha256': sha256(data)} for name, data in sorted(files.items())},
    }
    bundle_bytes = bundle.read_bytes()
    manifest['files']['repository.bundle'] = {'bytes': len(bundle_bytes), 'sha256': sha256(bundle_bytes)}
    start_here = f'''Certificate Admin Console - submission snapshot

Commit: {commit}
Branch: {branch}
Full reachable history: {history_count} commits

Contents:
  source/                 Committed source, README, tests, results and original AI evidence
  repository.bundle       Full Git history for this branch, with no prerequisite repository
  manifest.json           Commit, evidence boundary and SHA-256 hashes for source/bundle files

Run the app:
  cd source
  python scripts/start.py
  Open http://127.0.0.1:8000

Restore full history (Git required):
  git clone -b {branch} repository.bundle certificate-console
  cd certificate-console
  git log --oneline

Before submitting, follow source/SUBMISSION_CHECKLIST.md.
Section 6 is candidate-owned; packaging does not generate or change its contents.
The current AI evidence capture ends at {capture.get('last_record_at')}.
Live snapshot: {not capture.get('final_export_requested', False)}.
Refresh evidence after the AI chat ends, commit your final files and rerun the packaging script.
The required submission is a repository URL with full history and final SHA; this ZIP/bundle
is a portable supplement, not a substitute for granting access to that repository.
'''
    archive = output / 'certificate-console-submission.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as package:
        for name, data in sorted(files.items()):
            package.writestr('source/' + name, data)
        package.writestr('repository.bundle', bundle_bytes)
        package.writestr('manifest.json', json.dumps(manifest, indent=2))
        package.writestr('START-HERE.txt', start_here)

    with zipfile.ZipFile(archive) as package:
        assert package.testzip() is None, 'ZIP integrity check failed'
        for name, entry in manifest['files'].items():
            data = package.read(name)
            assert len(data) == entry['bytes'] and sha256(data) == entry['sha256'], name
        assert package.read('source/written-answers.md') == files['written-answers.md']

    # Verify the bundle independently, including its full history and every source file.
    temp_root = ROOT / 'tmp'
    temp_root.mkdir(exist_ok=True)
    check_dir = Path(tempfile.mkdtemp(prefix='submission-check-', dir=temp_root)).resolve()
    try:
        checkout = check_dir / 'checkout'
        git('-c', 'core.autocrlf=false', 'clone', '-b', branch, str(bundle), str(checkout))
        assert git('rev-parse', 'HEAD', cwd=checkout).decode().strip() == commit
        assert int(git('rev-list', '--count', 'HEAD', cwd=checkout)) == history_count
        git('fsck', '--full', cwd=checkout)
        for name, data in files.items():
            assert (checkout / name).read_bytes() == data, f'Bundle checkout mismatch: {name}'
    finally:
        assert check_dir.is_relative_to(temp_root.resolve()) and check_dir.name.startswith('submission-check-')
        def remove_readonly(function, path, _error):
            # Git marks pack files read-only on Windows. Only adjust this isolated clone.
            assert Path(path).resolve().is_relative_to(check_dir)
            if not os.access(path, os.W_OK):
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            function(path)
        shutil.rmtree(check_dir, onerror=remove_readonly)

    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    (output / 'START-HERE.txt').write_text(start_here, encoding='utf-8')
    sums = ''.join(f'{sha256(path.read_bytes())}  {path.name}\n' for path in (archive, bundle))
    (output / 'SHA256SUMS.txt').write_text(sums, encoding='utf-8')
    checks = {
        'status': 'PASS', 'commit': commit, 'source_files': len(files), 'history_commits': history_count,
        'checks': ['required_files_present', 'runtime_dependencies_and_demo_database_excluded',
                   'zip_crc', 'all_manifest_hashes', 'section6_unchanged',
                   'bundle_verification', 'independent_bundle_clone', 'git_fsck',
                   'full_history_count', 'all_cloned_source_bytes_match'],
        'archive_sha256': sha256(archive.read_bytes()), 'archive_bytes': archive.stat().st_size,
    }
    (output / 'package-checks.json').write_text(json.dumps(checks, indent=2), encoding='utf-8')
    print(json.dumps({'output': str(output), **checks}, indent=2))


if __name__ == '__main__':
    main()
