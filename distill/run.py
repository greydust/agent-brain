"""Hold the station lock while an agent reviews memory. JSON commands use stdin."""

import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import uuid


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def emit(**values):
    print(json.dumps(values), flush=True)


def read_commands(commands):
    for line in sys.stdin:
        commands.put(line)
    commands.put(None)


class Session:
    def __init__(self, root):
        self.root = root.resolve()
        self.journal = self.root / '.distill-state.json'
        self.state = None

    def git(self, *args):
        result = subprocess.run(['git', *args], cwd=self.root, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        return result.stdout.rstrip('\r\n')

    def save(self):
        temporary = self.journal.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.state, indent=2), encoding='utf-8')
        temporary.replace(self.journal)

    def changes(self):
        # Porcelain -z avoids quoting filenames containing spaces or Unicode.
        data = self.git('status', '--porcelain=v1', '-z', '--untracked-files=all')
        entries = data.split('\0')
        paths = []
        index = 0
        while index < len(entries):
            entry = entries[index]
            if entry:
                path = entry[3:]
                paths.append(path)
                if 'R' in entry[:2] or 'C' in entry[:2]:
                    index += 1
                    paths.append(entries[index])
            index += 1
        return paths

    def rebase_branch(self):
        for name in ('rebase-merge', 'rebase-apply'):
            directory = self.root / self.git('rev-parse', '--git-path', name)
            if directory.is_dir():
                head = directory / 'head-name'
                return head.read_text().strip() if head.exists() else ''
        return None

    def start(self, force=False):
        rebase = self.rebase_branch()
        if rebase is not None:
            if rebase != 'refs/heads/main' or not self.journal.exists():
                raise RuntimeError('Resolve the existing rebase before starting distillation.')
            self.state = json.loads(self.journal.read_text(encoding='utf-8'))
            return dict(status='resumed', state=self.state, pending=self.scan(),
                        message='Rebase in progress. Resolve conflicts and continue or abort it before publishing.')
        if self.git('branch', '--show-current') != 'main':
            raise RuntimeError('Run distillation on main.')
        if self.journal.exists():
            self.state = json.loads(self.journal.read_text(encoding='utf-8'))
            self.git('fetch', 'origin', 'main')
            if self.published():
                return self.archive()
            return dict(status='resumed', state=self.state, pending=self.scan())
        timestamp = self.root / 'last_update'
        if not force and timestamp.exists() and timestamp.read_text().strip():
            previous = dt.datetime.fromisoformat(timestamp.read_text().strip())
            if previous.tzinfo is None:
                raise RuntimeError('last_update must include a UTC offset.')
            if utcnow() - previous < dt.timedelta(hours=24):
                return dict(status='not_due')
        if self.changes():
            raise RuntimeError('Commit or resolve existing changes before distillation.')
        self.git('fetch', 'origin', 'main')
        self.git('rebase', 'origin/main')
        if self.git('rev-list', 'origin/main..HEAD'):
            raise RuntimeError('Publish existing local commits before distillation.')
        self.state = dict(cutoff=None, files=[], log=None)
        self.save()
        return dict(status='ready', pending=self.scan())

    def scan(self):
        worklog = self.root / 'worklog'
        files = []
        for path in sorted(worklog.rglob('*.md')):
            if path.name == 'README.md':
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(worklog.resolve()):
                raise RuntimeError(f'Worklog must be a regular local file: {path}')
            files.append(dict(path=path.relative_to(worklog).as_posix(), sha256=digest(path)))
        return files

    def cutoff(self):
        if self.state['cutoff']:
            log = self.root / self.state['log']
            if not log.exists():
                log.write_text('# Distillation\n\n## Decisions\n\nREPLACE_WITH_AGENT_DECISIONS\n', encoding='utf-8')
            return self.state
        # This is a final snapshot, taken after the agent's first review pass.
        cutoff = utcnow().isoformat()
        files = self.scan()
        files = [item for item in files if
                 (self.root / 'worklog' / item['path']).stat().st_mtime <= dt.datetime.fromisoformat(cutoff).timestamp()]
        folder = self.root / 'distiller'
        folder.mkdir(exist_ok=True)
        name = utcnow().strftime('%Y-%m-%dT%H-%M-%S.%fZ')
        log = folder / (name + '.md')
        while log.exists():
            log = folder / (name + '-' + uuid.uuid4().hex[:8] + '.md')
        self.state.update(cutoff=cutoff, files=files, log=log.relative_to(self.root).as_posix())
        self.save()
        log.write_text('# Distillation\n\n## Decisions\n\nREPLACE_WITH_AGENT_DECISIONS\n', encoding='utf-8')
        return self.state

    def published(self):
        if not self.state['log']:
            return False
        result = subprocess.run(['git', 'show', 'origin/main:' + self.state['log']],
                                cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return result.returncode == 0 and self.receipt() in result.stdout

    def receipt(self):
        return '<!-- brain-receipt ' + json.dumps(self.state, sort_keys=True) + ' -->'

    def publish(self):
        if self.rebase_branch() is not None:
            raise RuntimeError('Rebase in progress. Resolve conflicts and continue or abort it before publishing.')
        if self.git('branch', '--show-current') != 'main':
            raise RuntimeError('Publish distillation from main.')
        if self.git('diff', '--name-only', '--diff-filter=U'):
            raise RuntimeError('Resolve unmerged files before publishing.')
        if not self.state['cutoff']:
            raise RuntimeError('Send cutoff and review its final file list before publish.')
        self.git('fetch', 'origin', 'main')
        if self.published():
            return self.archive()
        # A competing station requires agent reassessment, even with no textual conflict.
        if self.git('rev-list', 'HEAD..origin/main'):
            raise RuntimeError('Remote main advanced. Preserve edits, rebase onto origin/main, '
                               'and reassess its memory and distiller changes before retrying publish.')
        local_paths = self.git('diff', '--name-only', 'origin/main...HEAD').splitlines()
        if any(not (path.startswith('memory/') or path == self.state['log']) for path in local_paths):
            raise RuntimeError('Unrelated local commits present. Resolve them before publishing this run.')
        for item in self.state['files']:
            path = self.root / 'worklog' / item['path']
            if not path.is_file() or digest(path) != item['sha256']:
                raise RuntimeError(f'Worklog changed since cutoff: {item["path"]}. Preserve it and review before recovery.')
        changes = self.changes()
        if any(not (path.startswith('memory/') or path == self.state['log']) for path in changes):
            raise RuntimeError('Unrelated changes present. Preserve them and resolve before publishing.')
        log = self.root / self.state['log']
        text = log.read_text(encoding='utf-8')
        if 'REPLACE_WITH_AGENT_DECISIONS' in text:
            raise RuntimeError('Write the agent decisions in the distiller log before publishing.')
        if self.receipt() not in text:
            log.write_text(text.rstrip() + '\n\n' + self.receipt() + '\n', encoding='utf-8')
        self.git('add', '--all', '--', 'memory', self.state['log'])
        if self.git('diff', '--cached', '--name-only'):
            self.git('commit', '-m', 'Distill memory ' + self.state['cutoff'])
        self.git('push', 'origin', 'HEAD:main')
        self.git('fetch', 'origin', 'main')
        if not self.published():
            raise RuntimeError('Published receipt could not be verified. Worklogs retained.')
        return self.archive()

    def archive(self):
        for item in self.state['files']:
            source = self.root / 'worklog' / item['path']
            target = self.root / 'archive/worklog' / item['path']
            if source.exists():
                if digest(source) != item['sha256']:
                    raise RuntimeError(f'Changed worklog retained: {item["path"]}')
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    if digest(target) != item['sha256']:
                        raise RuntimeError(f'Archive collision: {target}')
                    source.unlink()
                else:
                    source.rename(target)
            elif not target.exists() or digest(target) != item['sha256']:
                raise RuntimeError(f'Missing worklog and archive: {item["path"]}')
        # Recoverable if interrupted before journal removal.
        (self.root / 'last_update').write_text(self.state['cutoff'] + '\n', encoding='utf-8')
        self.journal.unlink()
        return dict(status='complete', cutoff=self.state['cutoff'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--force', action='store_true', help='Run even if last_update is recent')
    parser.add_argument('--idle-timeout', type=float, default=600,
                        help='Seconds to wait for agent input before releasing the lock (default 600)')
    args = parser.parse_args()
    if not math.isfinite(args.idle_timeout) or args.idle_timeout <= 0:
        parser.error('--idle-timeout must be finite and greater than zero')
    lock = open(args.root / '.distill.lock', 'a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            if lock.seek(0, 2) == 0:
                lock.write(b'0')
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        emit(status='locked')
        lock.close()
        return
    try:
        session = Session(args.root)
        result = session.start(args.force)
        emit(**result)
        if result['status'] in ('complete', 'not_due'):
            return
        commands = queue.Queue()
        threading.Thread(target=read_commands, args=(commands,), daemon=True).start()
        while True:
            try:
                line = commands.get(timeout=args.idle_timeout)
            except queue.Empty:
                emit(status='expired', message='Agent input timed out. Recovery state retained.')
                return
            if line is None:
                return
            try:
                command = json.loads(line)['command']
                if command == 'quit':
                    return
                if command == 'heartbeat':
                    emit(status='alive')
                elif command == 'scan':
                    emit(status='pending', files=session.scan())
                elif command == 'cutoff':
                    emit(status='cutoff', state=session.cutoff())
                elif command == 'publish':
                    emit(**session.publish())
                    return
                else:
                    raise ValueError('Expected heartbeat, scan, cutoff, publish, or quit')
            except Exception as error:
                emit(status='error', message=str(error))
    finally:
        lock.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        emit(status='error', message=str(error))
        sys.exit(1)
