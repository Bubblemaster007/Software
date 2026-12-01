"""Open the saved demonstration using a matching local platform service."""
import json
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.runtime_identity import build_identity


def main():
    expected = build_identity()['build_id']
    for port in range(8857, 8908):
        base = f'http://127.0.0.1:{port}'
        try:
            with urllib.request.urlopen(base + '/api/runtime', timeout=1) as response:
                runtime = json.load(response)
            if runtime.get('build_id') == expected:
                break
            continue
        except Exception:
            pass
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
            except OSError:
                continue
        log_dir = ROOT / 'data'
        log_dir.mkdir(exist_ok=True)
        with (log_dir / f'server-{port}.log').open('ab') as out, (log_dir / f'server-{port}-error.log').open('ab') as err:
            subprocess.Popen(
                [sys.executable, '-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1', '--port', str(port)],
                cwd=ROOT, stdout=out, stderr=err,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        for _ in range(100):
            try:
                with urllib.request.urlopen(base + '/api/runtime', timeout=1) as response:
                    if json.load(response).get('build_id') == expected:
                        break
            except Exception:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError('Software did not start; check data/server logs.')
        break
    else:
        raise RuntimeError('No local port available.')
    url = base + '/?project=343e68b6622c432682cf9e71f210c2f9'
    if '--no-browser' not in sys.argv:
        webbrowser.open(url)
    print(url)


if __name__ == '__main__':
    main()
