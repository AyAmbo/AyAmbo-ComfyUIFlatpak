#!/usr/bin/env python3
"""Updater regression tests with local fake releases and real SQLite snapshots."""
import contextlib
import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('update', str(ROOT / 'packaging/comfyui-flatpak-update'))
spec = importlib.util.spec_from_loader(loader.name, loader)
update = importlib.util.module_from_spec(spec)
loader.exec_module(update)
spec = importlib.util.spec_from_file_location('validate', ROOT / 'packaging/validate-update.py')
validate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate)


def write_core(core, version):
    core.mkdir(parents=True)
    (core / 'comfyui_version.py').write_text(f'__version__ = "{version}"\n')
    (core / 'main.py').touch()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / 'home with spaces'
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(self.root)))
        self.enterContext(patch.object(update, 'BASE', self.root / 'base'))
        write_core(update.BASE, '0.37.0')
        self.p = update.Profile('gpu/0')
        # The original 0.37.0 packaging used one unversioned catalog.
        self.original = self.p.data / 'user/comfyui.db'
        self.original.parent.mkdir(parents=True)
        db = sqlite3.connect(self.original)
        self.addCleanup(db.close)
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE marker(value TEXT)')
        db.execute("INSERT INTO marker VALUES ('original')")
        db.commit()
        self.discover = update.latest_release
        self.latest = self.enterContext(patch.object(update, 'latest_release', return_value='0.38.0'))
        self.install = self.enterContext(patch.object(update, 'install', side_effect=self.stage))
        self.enterContext(patch.object(update, 'notice'))
        self.space = self.enterContext(patch.object(update.shutil, 'disk_usage'))
        self.space.return_value.free = 10 * 1024**3

    def stage(self, slot, version, packages, profile, database):
        write_core(slot / 'core', version)
        (slot / 'env/bin').mkdir(parents=True)
        (slot / 'env/bin/python').touch()
        (slot / 'env/pyvenv.cfg').touch()
        update.copy_database(database, slot / 'comfyui.db')
        db = sqlite3.connect(slot / 'comfyui.db')
        with db:
            db.execute('INSERT INTO marker VALUES (?)', (version,))
        db.close()
        update.atomic_json(slot / 'release.json', dict(base='0.37.0', version=version))

    def change(self, command):
        with self.p.lock():
            self.p.change(command)
        return self.p.read()

    def rows(self, key):
        db = sqlite3.connect(self.p.database(key))
        try:
            return [row[0] for row in db.execute('SELECT value FROM marker')]
        finally:
            db.close()

    def test_default_and_check_are_read_only(self):
        self.p.run('auto')
        self.assertFalse(self.p.describe()['automatic'])
        self.latest.assert_not_called()
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.p.run('check')
        info = json.loads(output.getvalue())
        self.assertEqual(info['latest'], '0.38.0')
        self.assertTrue(info['update_available'])
        self.assertEqual(info['active']['version'], '0.37.0')
        self.assertFalse(info['automatic'])
        self.assertFalse(self.p.root.exists())
        self.assertFalse((self.p.data / '.flatpak-profile.lock').exists())
        self.install.assert_not_called()

    def test_base_upgrade_snapshots_legacy_wal_once(self):
        state = self.p.initialize()
        self.assertFalse(state['automatic'])
        self.assertEqual(self.rows(update.BUNDLED), ['original'])
        self.assertNotEqual(self.original, self.p.database(update.BUNDLED))
        with sqlite3.connect(self.p.database(update.BUNDLED)) as db:
            db.execute("INSERT INTO marker VALUES ('bundled')")
        db.close()
        self.p.initialize()
        self.assertEqual(self.rows(update.BUNDLED), ['original', 'bundled'])
        with sqlite3.connect(self.original) as db:
            self.assertEqual(db.execute('SELECT value FROM marker').fetchall(), [('original',)])
        db.close()
        self.latest.assert_not_called()

    def test_new_package_copies_the_actual_selected_database(self):
        slot = self.change('apply')['active']
        self.assertEqual(self.rows(slot), ['original', '0.38.0'])
        (update.BASE / 'comfyui_version.py').write_text('__version__ = "0.49.0"\n')
        state = self.p.initialize()
        self.assertEqual(state['active'], update.BUNDLED)
        self.assertEqual(self.rows(update.BUNDLED), self.rows(slot))
        self.assertEqual(self.p.describe()['active']['version'], '0.49.0')
        self.assertFalse(self.p.describe()['automatic'])

    def test_no_update_available_skips_install_and_keeps_settings(self):
        self.latest.return_value = '0.37.0'
        self.assertFalse(self.p.describe(check=True)['update_available'])
        self.p.run('apply')
        self.assertFalse(self.p.describe()['automatic'])
        self.assertEqual(self.p.describe()['active']['version'], '0.37.0')
        self.install.assert_not_called()

    def test_release_limit_reports_retry_time(self):
        error = update.urllib.error.HTTPError('https://api.github.com', 403, 'limited',
            {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': '1797700004'}, None)
        with patch.object(update.urllib.request, 'urlopen', side_effect=error):
            with self.assertRaisesRegex(update.UpdateError, '17:06:44 UTC'):
                self.discover()

    def test_manual_apply_does_not_opt_in_or_revert_on_restart(self):
        self.p.run('apply')
        saved = self.p.file.read_bytes()
        self.assertFalse(self.p.describe(check=True)['update_available'])
        self.latest.return_value = '0.39.0'
        self.assertTrue(self.p.describe(check=True)['update_available'])
        self.assertEqual(self.p.file.read_bytes(), saved)
        restart = update.Profile(self.p.name)
        with patch.object(update.time, 'time', return_value=10**10):
            restart.run('auto')
        self.assertEqual(restart.describe()['active']['version'], '0.38.0')
        self.assertFalse(restart.describe()['automatic'])
        self.assertEqual(self.latest.call_count, 3)
        self.install.assert_called_once()

    def test_legacy_default_on_state_requires_opt_in_and_preserves_catalog(self):
        state = self.change('apply')
        state.pop('automatic')
        state.update(enabled=True, checked=0)
        update.atomic_json(self.p.file, state)
        self.latest.return_value = '0.39.0'
        self.p.run('auto')
        self.assertFalse(self.p.describe()['automatic'])
        self.assertEqual(self.p.read()['active'], state['active'])
        self.assertEqual(self.rows(state['active']), ['original', '0.38.0'])
        self.p.run('enable')
        self.install.assert_called_once()
        self.assertFalse(update.Profile('default').describe()['automatic'])
        self.p.run('auto')
        self.assertEqual(self.p.describe()['active']['version'], '0.39.0')
        self.p.run('disable')
        self.assertFalse(self.p.describe()['automatic'])
        self.assertEqual(self.p.describe()['active']['version'], '0.39.0')

    def test_menu_check_cancel_manual_and_toggle_are_independent(self):
        def menu(*actions):
            with patch('builtins.input', side_effect=[*actions, 'q']), contextlib.redirect_stdout(io.StringIO()) as out:
                self.p.run('menu')
            return out.getvalue()

        self.assertIn('Update available.', menu('1', '2', 'n'))
        self.assertFalse(self.p.file.exists())
        self.install.assert_not_called()
        self.assertIn('ComfyUI 0.38.0', menu('2', 'y'))
        self.assertFalse(self.p.describe()['automatic'])
        self.assertIn('Automatic updates on', menu('3'))
        self.assertTrue(self.p.describe()['automatic'])
        self.assertIn('Automatic updates off', menu('3'))
        self.assertFalse(self.p.describe()['automatic'])
        self.install.assert_called_once()

    def test_read_only_check_while_running(self):
        with (self.p.data / '.flatpak-profile.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            with contextlib.redirect_stdout(io.StringIO()):
                self.p.run('check')
            self.latest.assert_called_once()
            with self.assertRaises(BlockingIOError):
                self.p.run('apply')
            self.assertFalse(self.p.root.exists())

    def test_wal_snapshot_rollback_and_pause(self):
        self.change('enable')
        first = self.change('auto')['active']
        self.assertEqual(self.rows(first), ['original', '0.38.0'])
        self.assertEqual(self.rows(update.BUNDLED), ['original'])
        self.assertEqual(self.change('rollback')['active'], update.BUNDLED)
        self.assertEqual(self.change('auto')['active'], update.BUNDLED)
        self.assertEqual(self.change('rollback')['active'], first)
        self.assertEqual(self.rows(first), ['original', '0.38.0'])
        self.assertFalse(self.p.read()['automatic'])
        self.change('enable')
        self.assertTrue(self.p.read()['automatic'])
        self.assertEqual(self.change('bundled')['active'], update.BUNDLED)

    def test_daily_check_and_no_downgrade(self):
        self.change('enable')
        with patch.object(update.time, 'time', return_value=500000):
            first = self.change('auto')
            self.assertEqual(self.change('auto'), first)
            self.latest.assert_called_once()
        with patch.object(update.time, 'time', return_value=500000 + update.INTERVAL):
            self.latest.return_value = '0.37.1'
            self.assertEqual(self.change('auto')['active'], first['active'])
            self.assertEqual(self.latest.call_count, 2)
            self.install.assert_called_once()

    def test_failed_or_interrupted_candidate_never_replaces_selected_pair(self):
        first = self.change('apply')['active']
        self.latest.return_value = '0.39.0'
        for error in (OSError('offline'), KeyboardInterrupt(), update.UpdateError('bad dependency')):
            self.install.side_effect = error
            with self.assertRaises(type(error)):
                self.change('apply')
            self.assertEqual(self.p.read()['active'], first)
            self.assertEqual(self.rows(first), ['original', '0.38.0'])
            self.assertEqual(list((self.p.root / 'versions').iterdir()), [self.p.slot(first)])

    def test_failed_discovery_or_disk_check(self):
        self.change('enable')
        self.latest.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.change('auto')
        self.latest.side_effect = None
        self.space.return_value.free = 0
        with self.assertRaisesRegex(update.UpdateError, 'space'):
            self.change('apply')
        self.install.assert_not_called()
        self.assertEqual(self.p.read()['active'], update.BUNDLED)
        self.assertIn('Insufficient free space', self.p.read()['last_error'])
        self.space.return_value.free = 10 * 1024**3
        self.assertIsNone(self.change('apply')['last_error'])

    def test_incompatible_node_blocks_activation(self):
        req = validate.Requirement('comfyui-frontend-package==1.52.7')
        with patch.object(validate.metadata, 'version', return_value='1.61.21'):
            with self.assertRaisesRegex(RuntimeError, 'fixture needs .*1.52.7, found 1.61.21'):
                validate.check_requirement(req, 'fixture', optional=True)
        with patch.object(validate.metadata, 'version', side_effect=validate.metadata.PackageNotFoundError):
            validate.check_requirement(req, 'fixture', optional=True)
            with self.assertRaises(validate.metadata.PackageNotFoundError):
                validate.check_requirement(req, 'core')

    def test_node_requirement_discovery_matches_installer(self):
        nodes = self.p.data / 'custom_nodes'
        accepted = {'fixture/Requirements.txt', 'Node A/a/b/c/requirements-cuda.txt'}
        for name in accepted | {'Node A/.venv/requirements.txt', 'disabled.disabled/requirements.txt',
                                'Node A/a/b/c/d/requirements.txt', 'Node A/pyproject.toml'}:
            path = nodes / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.assertEqual({str(p.relative_to(nodes)) for p in validate.requirement_files(nodes)}, accepted)

    def test_invalid_state_does_not_block_known_bundled_database(self):
        self.p.initialize()
        self.p.file.write_text('{')
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.p.run('init')
        self.assertEqual(out.getvalue().strip(), str(self.p.database(update.BUNDLED)))
        self.assertEqual(self.p.file.read_text(), '{')
        self.assertEqual(self.rows(update.BUNDLED), ['original'])
        self.latest.assert_not_called()

    def test_retirement_keeps_catalog_and_skips_foreign_directories(self):
        first = self.change('apply')['active']
        foreign = self.p.slot('a' * 32)
        foreign.mkdir()
        partial = self.p.slot('b' * 32)
        partial.mkdir()
        (partial / '.managed').touch()
        self.latest.return_value = '0.39.0'
        second = self.change('apply')['active']
        self.latest.return_value = '0.40.0'
        state = self.change('apply')
        self.assertTrue(foreign.is_dir())
        self.assertFalse(partial.exists())
        self.assertEqual(state['previous'], second)
        self.assertFalse(self.p.slot(first).exists())
        self.assertTrue((self.p.root / 'history' / first / 'comfyui.db').is_file())
        self.assertEqual(self.rows(state['active']), ['original', '0.38.0', '0.39.0', '0.40.0'])

    def test_missing_release_falls_back_to_matching_database(self):
        first = self.change('apply')['active']
        self.latest.return_value = '0.39.0'
        second = self.change('apply')['active']
        self.p.database(second).unlink()
        self.assertEqual(self.p.selected(self.p.read()), first)
        self.assertEqual(self.change('rollback')['active'], first)
        (self.p.slot(first) / 'core/main.py').unlink()
        self.assertEqual(self.p.selected(self.p.read()), update.BUNDLED)

    def test_maintenance_lock_is_profile_local(self):
        with (self.p.data / '.flatpak-profile.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            with self.assertRaises(BlockingIOError):
                self.change('auto')
            with update.Profile('default').lock():
                self.latest.assert_not_called()

    def test_profile_and_state_containment(self):
        self.assertEqual(self.p.name, 'gpu_0')
        self.assertEqual(update.Profile('Bücher').name, 'B__cher')
        self.assertNotEqual(update.Profile('default').data, self.p.data)
        for bad in ('.', '..', '___', '_default_', '☃'):
            with self.assertRaises(update.UpdateError):
                update.Profile(bad)
        state = self.p.read()
        state['active'] = '../../other'
        update.atomic_json(self.p.file, state)
        with self.assertRaises(update.UpdateError):
            self.p.read()
        (self.p.root / 'versions').symlink_to(self.root)
        with self.assertRaises(update.UpdateError):
            self.p.slot('a' * 32)

    def test_release_policy(self):
        good = dict(tag_name='v0.49.0', draft=False, prerelease=False, immutable=True)
        with patch.object(update, 'github', return_value=json.dumps(good)):
            self.assertEqual(self.discover(), '0.49.0')
        for change in (dict(draft=True), dict(prerelease=True), dict(immutable=False),
                       dict(tag_name='main'), dict(tag_name='v0.49.0-rc1'), dict(tag_name='../../file')):
            with patch.object(update, 'github', return_value=json.dumps({**good, **change})):
                with self.assertRaises(update.UpdateError):
                    self.discover()

    def test_wheel_policy(self):
        url = 'https://files.pythonhosted.org/example-py3-none-any.whl'
        def plan(name='example', location=url, digest='a' * 64):
            return {'install': [dict(metadata={'name': name}, is_direct=False, is_yanked=False,
                                     download_info=dict(url=location, archive_info={'hashes': {'sha256': digest}}))]}
        self.assertEqual(update.resolve_wheels(plan()), [url + ' --hash=sha256:' + 'a' * 64 + '\n'])
        for invalid in [plan('torch'), plan('NVIDIA_cuda'), plan('triton'), plan('comfy_kitchen'),
                        plan('comfy-aimdo'), plan(location='https://invalid.example/a.whl'),
                        plan(location=url + '.tar.gz'), plan(digest='')]:
            with self.assertRaises(update.UpdateError):
                update.resolve_wheels(invalid)


if __name__ == '__main__':
    unittest.main()
