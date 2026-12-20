#!/usr/bin/env python3
"""Test a disposable profile. Pass --offline to test only the packaged version."""
import argparse
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile


def fixture(home, data):
    wheel = home / 'local_probe-1.0-py3-none-any.whl'
    dist = 'local_probe-1.0.dist-info/'
    files = {
        'local_probe.py': 'VALUE = 42\n',
        dist + 'WHEEL': 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        dist + 'METADATA': 'Metadata-Version: 2.1\nName: local-probe\nVersion: 1.0\n',
    }
    files[dist + 'RECORD'] = ''.join(f'{name},,\n' for name in [*files, dist + 'RECORD'])
    with zipfile.ZipFile(wheel, 'w') as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    node = data / 'custom_nodes/fixture'
    node.mkdir(parents=True)
    (node / 'requirements.txt').write_text(wheel.as_uri() + '\n')
    (node / '__init__.py').write_text('''from local_probe import VALUE
class Probe:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}
    RETURN_TYPES = ("INT",)
    FUNCTION = "get"
    CATEGORY = "test"
    def get(self):
        return (VALUE,)
NODE_CLASS_MAPPINGS = {"LocalProfileProbe": Probe}
''')
    manager = data / 'user/__manager'
    manager.mkdir(parents=True)
    (manager / 'config.ini').write_text('[default]\nuse_uv = False\nnetwork_mode = offline\n')
    workflow = data / 'user/default/workflows/test.json'
    workflow.parent.mkdir(parents=True)
    workflow.write_text('{"nodes":[],"version":0.4}')


def launch(home, label, expected, check_while_running=False):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'

    def fetch(path):
        with urllib.request.urlopen(url + path, timeout=15) as result:
            return json.load(result)

    env = dict(os.environ, PIP_NO_INDEX='1', UV_OFFLINE='1')
    with (home / (label + '.log')).open('w+') as log:
        proc = subprocess.Popen(['/app/bin/comfyui-flatpak', '--profile', 'test', '--enable-assets',
                                 '--disable-auto-launch', '--port', str(port)],
                                stdout=log, stderr=subprocess.STDOUT, cwd=home, env=env)
        try:
            deadline = time.monotonic() + 1800
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f'Server exited with {proc.returncode}')
                try:
                    stats = fetch('/system_stats')
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError(label)
            assert stats['system']['comfyui_version'] == expected, stats
            with urllib.request.urlopen(url + '/v2/manager/version', timeout=15) as result:
                manager = result.read().decode().strip()
            assert manager.lstrip('Vv')[:1].isdigit(), manager
            assert 'LocalProfileProbe' in fetch('/object_info')
            assert 'assets' in fetch('/api/assets?limit=1')
            assert fetch('/userdata/workflows%2Ftest.json')['version'] == 0.4
            assert 'PyTorch is not installed' not in Path(log.name).read_text(errors='replace')
            assert subprocess.call(['comfyui-update', 'rollback']) != 0
            if check_while_running:
                before = subprocess.check_output(['comfyui-update', 'status'])
                checked = json.loads(subprocess.check_output(['comfyui-update', 'check']))
                assert checked['active']['version'] == expected and not checked['update_available']
                assert subprocess.check_output(['comfyui-update', 'status']) == before
                print('Read-only check passed while the server was running.', flush=True)
            subprocess.run([sys.executable, Path(__file__).with_name('api-smoke-test.py'),
                            '--url', url, '--expected-version', expected], check=True)
        except BaseException:
            log.seek(0)
            print(log.read()[-6000:], file=sys.stderr)
            raise
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    print(label, expected, 'Manager', manager, 'assets, workflow, extension, API and lock passed', flush=True)


def test(home, mode):
    print('Testing', mode, 'updates', flush=True)
    for key in ('XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_CONFIG_HOME'):
        os.environ[key] = str(home / key.lower())
        Path(os.environ[key]).mkdir()
    os.environ.update(HOME=str(home), COMFYUI_FLATPAK_PROFILE='test', COMFYUI_FLATPAK_BUNDLED='0')
    os.environ.pop('COMFYUI_FLATPAK_AUTO_UPDATE', None)
    data = Path(os.environ['XDG_DATA_HOME']) / 'ComfyUI-profiles/test'
    fixture(home, data)

    def status(command='status'):
        return json.loads(subprocess.check_output(['comfyui-update', command]))

    initial = status()
    assert not initial['automatic'] and not initial['last_check']
    base = initial['bundled']
    launch(home, 'baseline', base)
    assert status() == initial
    root = Path(os.environ['XDG_DATA_HOME']) / 'comfyui-flatpak-updates/test'
    assert not (root / 'versions').exists()
    if mode == 'offline':
        print('Bundled launch passed with automatic updates off and no update check.')
        return
    before_check = (root / 'state.json').read_bytes()
    checked = status('check')
    latest = checked['latest']
    assert (root / 'state.json').read_bytes() == before_check and status() == initial
    assert not (root / 'versions').exists()
    print('Default stayed offline for core updates. Check found', latest, 'without installing.', flush=True)
    original = Path(initial['database'])
    with sqlite3.connect(original) as db:
        revision = db.execute('SELECT version_num FROM alembic_version').fetchone()
        db.execute('CREATE TABLE test_marker (value TEXT)')
        db.execute("INSERT INTO test_marker VALUES ('before')")
    db.close()
    if mode == 'manual':
        subprocess.run(['comfyui-update', 'apply'], check=True)
        assert not status()['automatic'] and status()['active']['version'] == latest
    else:
        subprocess.run(['comfyui-update', 'enable'], check=True)
        assert status()['automatic'] and status()['active']['version'] == base
    launch(home, mode, latest, check_while_running=True)
    upgraded = status()
    assert upgraded['automatic'] == (mode == 'automatic')
    assert upgraded['last_error'] is None and upgraded['last_check']
    if not checked['update_available']:
        assert base == latest and upgraded['active']['version'] == base
        assert upgraded['previous'] is None and upgraded['database'] == str(original)
        assert not (root / 'versions').exists()
        subprocess.run(['comfyui-update', 'disable'], check=True)
        assert not status()['automatic']
        print(mode, 'check correctly kept the current bundle and catalog without downloading a release.')
        return
    assert upgraded['previous'] == 'bundled' and upgraded['active']['version'] == latest
    updated = Path(upgraded['database'])
    assert updated != original
    with sqlite3.connect(updated) as db:
        upgraded_revision = db.execute('SELECT version_num FROM alembic_version').fetchone()
        print('Catalog before and after upgrade:', revision, upgraded_revision, flush=True)
        assert db.execute('SELECT value FROM test_marker').fetchall() == [('before',)]
        db.execute("INSERT INTO test_marker VALUES ('after')")
    db.close()
    subprocess.run(['comfyui-update', 'auto'], check=True)
    assert status() == upgraded
    subprocess.run(['comfyui-pip', 'show', 'local-probe'], check=True)
    packages = json.loads(subprocess.check_output(['comfyui-pip', 'list', '--format=json']))
    assert {'local-probe', 'torch'} <= {p['name'] for p in packages}
    subprocess.run(['comfyui-repair', 'requirements'], check=True)
    subprocess.run(['comfyui-update', 'rollback'], check=True)
    assert not status()['automatic'] and status()['database'] == str(original)
    launch(home, 'rollback', base)
    with sqlite3.connect(original) as db:
        assert db.execute('SELECT version_num FROM alembic_version').fetchone() == revision
        assert db.execute('SELECT value FROM test_marker').fetchall() == [('before',)]
    with sqlite3.connect(updated) as db:
        assert db.execute('SELECT value FROM test_marker').fetchall() == [('before',), ('after',)]
    print(mode, 'upgrade and rollback with separate, intact database generations passed.', flush=True)


if __name__ == '__main__':
    assert __debug__ and Path('/app/bin/comfyui-update').is_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    cache = os.environ['XDG_CACHE_HOME']
    for mode in (('offline',) if args.offline else ('manual', 'automatic')):
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            test(Path(directory), mode)
