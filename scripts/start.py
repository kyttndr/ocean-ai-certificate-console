"""One-command bootstrap; Python 3.11+ and Node 20.19+/22.12+ required."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', default=str(ROOT / 'data' / 'demo.sqlite'))
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11 or newer is required.')
    npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
    if not npm:
        raise SystemExit('Install Node.js 20.19+ or 22.12+ (including npm), then rerun.')
    environment = ROOT / '.venv'
    interpreter = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not interpreter.exists():
        venv.create(environment, with_pip=True)
    subprocess.run([str(interpreter), '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')], check=True, cwd=ROOT)
    subprocess.run([npm, 'ci'], check=True, cwd=ROOT / 'frontend')
    subprocess.run([npm, 'run', 'build'], check=True, cwd=ROOT / 'frontend')
    print(f'Console: http://127.0.0.1:{args.port}', flush=True)
    print('Demo actor tokens: east-demo-token / west-demo-token', flush=True)
    subprocess.run([str(interpreter), '-m', 'backend.app', '--database', args.database,
                    '--port', str(args.port)], check=True, cwd=ROOT)


if __name__ == '__main__':
    main()
