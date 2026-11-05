"""Integration tests using disposable local Git remotes and real process locks."""

import json
import queue
import shlex
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

SCRIPT = Path(__file__).with_name('run.py').resolve()


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.remote = self.base / 'remote.git'
        self.root = self.base / 'brain'
        self.git(self.base, 'init', '--bare', str(self.remote))
        self.git(self.base, 'clone', str(self.remote), str(self.root))
        self.git(self.root, 'checkout', '-b', 'main')
        self.git(self.root, 'config', 'user.email', 'test@example.invalid')
        self.git(self.root, 'config', 'user.name', 'Test')
        (self.root / '.gitignore').write_text('/worklog/\n/archive/\n/last_update\n/.distill*\n')
        (self.root / 'memory').mkdir()
        (self.root / 'memory/base.md').write_text('Baseline')
        self.git(self.root, 'add', '.')
        self.git(self.root, 'commit', '-m', 'Initial')
        self.git(self.root, 'push', '-u', 'origin', 'main')
        (self.root / 'worklog').mkdir()
        (self.root / 'worklog/one.md').write_text('A useful lesson')

    def git(self, root, *args):
        return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True, text=True).stdout

    def launch(self, *args):
        process = subprocess.Popen([sys.executable, str(SCRIPT), '--root', str(self.root), *args],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, process)
        return process, self.read(process)

    def stop(self, process):
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)

    def read(self, process):
        output = queue.Queue()
        threading.Thread(target=lambda: output.put(process.stdout.readline()), daemon=True).start()
        try:
            line = output.get(timeout=15)
        except queue.Empty:
            self.fail('Helper response timed out')
        self.assertTrue(line, 'Helper exited without a response')
        return json.loads(line)

    def command(self, process, command):
        process.stdin.write(json.dumps(dict(command=command)) + '\n')
        process.stdin.flush()
        return self.read(process)

    def review(self, process):
        result = self.command(process, 'cutoff')
        self.assertEqual(result['status'], 'cutoff')
        state = result['state']
        (self.root / state['log']).write_text('# Decisions\nAdded a reusable lesson from one.md.\n')
        (self.root / 'memory/lesson.md').write_text('Reusable lesson')
        return state

    def test_publish_and_due(self):
        process, result = self.launch()
        self.assertEqual(result['status'], 'ready')
        state = self.review(process)
        (self.root / 'worklog/later.md').write_text('Later arrival')
        self.assertEqual(self.command(process, 'publish')['status'], 'complete')
        process.wait(timeout=10)
        self.assertTrue((self.root / 'archive/worklog/one.md').exists())
        self.assertTrue((self.root / 'worklog/later.md').exists())
        published = self.git(self.root, 'show', 'origin/main:' + state['log'])
        self.assertIn('brain-receipt', published)
        self.assertEqual(self.launch()[1]['status'], 'not_due')

    def test_lock_and_crash_resume(self):
        process, _ = self.launch()
        self.assertEqual(self.launch()[1]['status'], 'locked')
        self.review(process)
        self.stop(process)
        process, result = self.launch()
        self.assertEqual(result['status'], 'resumed')
        self.assertEqual(self.command(process, 'publish')['status'], 'complete')

    def test_abandoned_agent_with_open_stdin_expires_and_recovers(self):
        process, result = self.launch('--idle-timeout', '2')
        self.assertEqual(result['status'], 'ready')
        state = self.review(process)
        self.assertEqual(self.launch()[1]['status'], 'locked')
        # Model an agent disappearing while its terminal keeps the input pipe open.
        # Do not close stdin or kill the helper: it must exit by itself.
        self.assertEqual(process.wait(timeout=10), 0)
        self.assertFalse(process.stdin.closed)
        self.assertEqual(self.read(process)['status'], 'expired')
        self.assertTrue((self.root / '.distill.lock').exists())
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / 'last_update').exists())
        self.assertEqual(json.loads((self.root / '.distill-state.json').read_text()), state)
        self.assertEqual((self.root / 'memory/lesson.md').read_text(), 'Reusable lesson')
        replacement, result = self.launch()
        self.assertEqual(result['status'], 'resumed')
        self.assertEqual(self.command(replacement, 'publish')['status'], 'complete')

    def test_heartbeats_keep_agent_session_alive(self):
        process, _ = self.launch('--idle-timeout', '2')
        for _ in range(4):
            time.sleep(0.7)
            self.assertEqual(self.command(process, 'heartbeat')['status'], 'alive')
        self.assertIsNone(process.poll())
        self.assertEqual(self.launch()[1]['status'], 'locked')
        # Once heartbeats stop the same session must expire.
        self.assertEqual(process.wait(timeout=10), 0)
        self.assertEqual(self.read(process)['status'], 'expired')

    def test_push_failure_and_published_recovery(self):
        process, _ = self.launch()
        state = self.review(process)
        self.git(self.root, 'remote', 'set-url', '--push', 'origin', str(self.base / 'missing.git'))
        self.assertEqual(self.command(process, 'publish')['status'], 'error')
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / 'last_update').exists())
        self.stop(process)
        self.git(self.root, 'remote', 'set-url', '--push', 'origin', str(self.remote))
        # Simulate a successful push followed by a crash before any archive move.
        self.git(self.root, 'push', 'origin', 'HEAD:main')
        process, result = self.launch()
        self.assertEqual(result['status'], 'complete')
        self.assertEqual((self.root / 'last_update').read_text().strip(), state['cutoff'])

    def test_competing_station_and_changed_log(self):
        process, _ = self.launch()
        self.review(process)
        other = self.base / 'other'
        self.git(self.base, 'clone', '-b', 'main', str(self.remote), str(other))
        self.git(other, 'config', 'user.email', 'test@example.invalid')
        self.git(other, 'config', 'user.name', 'Test')
        (other / 'memory/base.md').write_text('Changed elsewhere')
        self.git(other, 'commit', '-am', 'Other station')
        self.git(other, 'push')
        result = self.command(process, 'publish')
        self.assertIn('Remote main advanced', result['message'])
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.git(self.root, 'add', 'memory', 'distiller')
        self.git(self.root, 'commit', '-m', 'Reviewed decisions')
        self.git(self.root, 'rebase', 'origin/main')
        (self.root / 'worklog/one.md').write_text('Changed during review')
        self.assertIn('Worklog changed', self.command(process, 'publish')['message'])

    def test_no_change_and_archive_collision_recovery(self):
        process, _ = self.launch()
        state = self.command(process, 'cutoff')['state']
        (self.root / state['log']).write_text('# Decisions\nNo memory changes needed.\n')
        archive = self.root / 'archive/worklog/one.md'
        archive.parent.mkdir(parents=True)
        archive.write_text('Different old entry')
        self.assertIn('Archive collision', self.command(process, 'publish')['message'])
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / 'last_update').exists())
        self.stop(process)
        archive.rename(archive.with_name('preserved-old.md'))
        self.assertEqual(self.launch()[1]['status'], 'complete')

    def test_commit_failure_preserves_worklogs(self):
        process, _ = self.launch()
        self.review(process)
        hook = self.root / '.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\nexit 1\n')
        hook.chmod(0o755)
        self.assertEqual(self.command(process, 'publish')['status'], 'error')
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / 'last_update').exists())
        hook.unlink()
        self.assertEqual(self.command(process, 'publish')['status'], 'complete')

    def competing_commit(self):
        other = self.base / 'other'
        self.git(self.base, 'clone', '-b', 'main', str(self.remote), str(other))
        self.git(other, 'config', 'user.email', 'test@example.invalid')
        self.git(other, 'config', 'user.name', 'Test')
        (other / 'memory/base.md').write_text('Remote interpretation\n')
        self.git(other, 'commit', '-am', 'Other station interpretation')
        return other

    def resolve_conflict_and_publish(self, process, state):
        self.git(self.root, 'fetch', 'origin', 'main')
        result = subprocess.run(['git', 'rebase', 'origin/main'], cwd=self.root,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('memory/base.md', self.git(self.root, 'diff', '--name-only', '--diff-filter=U'))
        self.assertIn('<<<<<<<', (self.root / 'memory/base.md').read_text())
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / 'last_update').exists())
        self.assertEqual(json.loads((self.root / '.distill-state.json').read_text()), state)
        before = self.git(self.root, 'rev-parse', 'HEAD')
        self.assertIn('Rebase in progress', self.command(process, 'publish')['message'])
        self.assertEqual(self.git(self.root, 'rev-parse', 'HEAD'), before)
        self.assertTrue(self.git(self.root, 'diff', '--name-only', '--diff-filter=U').strip())
        self.assertTrue((self.root / 'worklog/one.md').exists())
        # Also cover losing the helper while Git is stopped inside the rebase.
        self.stop(process)
        process, result = self.launch()
        self.assertEqual(result['status'], 'resumed')
        self.assertEqual(self.launch()[1]['status'], 'locked')
        # Simulate the agent reviewing both interpretations and resolving the conflict.
        resolved = 'Combined local and remote interpretation\n'
        (self.root / 'memory/base.md').write_text(resolved)
        self.git(self.root, 'add', 'memory/base.md')
        self.assertIn('Rebase in progress', self.command(process, 'publish')['message'])
        self.assertFalse((self.root / 'last_update').exists())
        self.git(self.root, '-c', 'core.editor=true', 'rebase', '--continue')
        log = self.root / state['log']
        log.write_text(log.read_text() + '\nReconciled the remote interpretation with the local evidence.\n')
        self.assertEqual(self.command(process, 'publish')['status'], 'complete')
        self.assertEqual(self.git(self.root, 'show', 'origin/main:memory/base.md'), resolved)
        self.assertIn('Reconciled', self.git(self.root, 'show', 'origin/main:' + state['log']))
        self.assertTrue((self.root / 'archive/worklog/one.md').exists())
        self.assertFalse((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / '.distill-state.json').exists())
        self.assertEqual((self.root / 'last_update').read_text().strip(), state['cutoff'])
        self.assertEqual(self.git(self.root, 'status', '--porcelain'), '')

    def test_failed_push_restart_then_conflicting_rebase(self):
        process, _ = self.launch()
        state = self.review(process)
        (self.root / 'memory/base.md').write_text('Local interpretation\n')
        other = self.competing_commit()
        self.git(self.root, 'remote', 'set-url', '--push', 'origin', str(self.base / 'missing.git'))
        self.assertEqual(self.command(process, 'publish')['status'], 'error')
        self.assertTrue(self.git(self.root, 'rev-list', 'origin/main..HEAD').strip())
        self.stop(process)
        self.git(other, 'push')
        self.git(self.root, 'remote', 'set-url', '--push', 'origin', str(self.remote))
        process, result = self.launch()
        self.assertEqual(result['status'], 'resumed')
        self.assertIn('Remote main advanced', self.command(process, 'publish')['message'])
        self.resolve_conflict_and_publish(process, state)

    def test_competing_push_after_fetch_then_conflicting_rebase(self):
        process, _ = self.launch()
        state = self.review(process)
        (self.root / 'memory/base.md').write_text('Local interpretation\n')
        other = self.competing_commit()
        # Advance main after the helper's fetch, during its actual push attempt.
        hook = self.root / '.git/hooks/pre-push'
        hook.write_text('#!/bin/sh\nunset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE\n'
                        + 'git -C ' + shlex.quote(other.as_posix()) + ' push origin main\n')
        hook.chmod(0o755)
        result = self.command(process, 'publish')
        self.assertEqual(result['status'], 'error')
        self.assertIn('rejected', result['message'])
        self.assertTrue((self.root / 'worklog/one.md').exists())
        self.assertFalse((self.root / 'last_update').exists())
        hook.unlink()
        self.resolve_conflict_and_publish(process, state)


if __name__ == '__main__':
    unittest.main()
