"""Declarative manager with explicitly configured optional shared runtimes."""
import argparse
import contextlib
import fcntl
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

from . import runtime


class Error(Exception):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise Error('Cannot read {}: {}'.format(path, exc)) from exc


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.' + path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write('\n')
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def slug(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value):
        raise Error('Expected lowercase hyphenated identifier: {!r}'.format(value))
    return value


def safe_path(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or '..' in path.parts or '\\' in value or '\0' in value:
        raise Error('Unsafe source path: {!r}'.format(value))
    return path


def git(*args):
    result = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *map(str, args)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise Error('Git failed: ' + result.stderr.decode(errors='replace').strip())
    return result.stdout


def matches_glob(path, pattern):
    """Repository-rooted glob: * is one component; ** is zero or more."""
    pieces, patterns = path.split('/'), pattern.split('/')

    def match(i, j):
        if j == len(patterns):
            return i == len(pieces)
        if patterns[j] == '**':
            return match(i, j + 1) or (i < len(pieces) and match(i + 1, j))
        return (i < len(pieces) and fnmatch.fnmatchcase(pieces[i], patterns[j])
                and match(i + 1, j + 1))

    return match(0, 0)


def metadata(text):
    """Read the minimal skill header without interpreting arbitrary YAML tags."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        raise Error('SKILL.md requires YAML frontmatter')
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == '---')
    except StopIteration as exc:
        raise Error('Unterminated SKILL.md frontmatter') from exc
    fields = {}
    for i, line in enumerate(lines[1:end], 1):
        match = re.match(r'^(name|description):\s*(.*)$', line)
        if match:
            key, value = match.groups()
            if key in fields:
                raise Error('Duplicate frontmatter field: ' + key)
            if value in ('', '|', '>', '|-', '>-'):
                parts = []
                for continuation in lines[i + 1:end]:
                    if continuation and not continuation[0].isspace():
                        break
                    parts.append(continuation.strip())
                value = ' '.join(parts).strip()
            elif value.startswith('"'):
                try:
                    value = json.loads(value)
                except ValueError as exc:
                    raise Error('Invalid quoted frontmatter field: ' + key) from exc
            elif value.startswith("'") and value.endswith("'"):
                value = value[1:-1].replace("''", "'")
            fields[key] = value
    slug(fields.get('name'))
    if not isinstance(fields.get('description'), str) or not fields['description'].strip():
        raise Error('SKILL.md requires a nonempty description')
    return fields


def rename_skill(text, name):
    metadata(text)
    return re.sub(r'^name:.*$', 'name: ' + name, text, count=1, flags=re.MULTILINE)


def rewrite_sibling_links(text, names):
    if not names:
        return text
    pattern = r'(?<![./])\.\./(' + '|'.join(re.escape(name) for name in names) + r')(?=/)'
    return re.sub(pattern, lambda match: '../' + names[match.group(1)], text)


class Manager:
    def __init__(self, manifest):
        self.path = Path(manifest).absolute()
        self.root = self.path.parent
        self.config = read_json(self.path)
        c = self.config
        if not isinstance(c, dict) or c.get('version') != 1:
            raise Error('Manifest version must be 1')
        if set(c) - {'version', 'sources', 'namespaces', 'target', 'fallbacks', 'namespace_shortcuts'}:
            raise Error('Unknown manifest field')
        if not isinstance(c.get('sources'), dict) or not isinstance(c.get('namespaces'), dict):
            raise Error('sources and namespaces must be objects')
        if not isinstance(c.get('target'), str) or not c['target']:
            raise Error('target must be a directory path')
        self.target = Path(os.path.abspath(self.root / Path(c['target']).expanduser()))
        if self.target == self.root or self.target in self.root.parents:
            raise Error('target cannot contain the manifest')
        self.cache = self.root / '.skill-cache'
        self.state = self.root / '.skill-state' / digest(str(self.target))[:16]
        self.lock_path = self.path.with_suffix('.lock')
        for name, source in c['sources'].items():
            slug(name)
            if not isinstance(source, dict) or set(source) - {'repo', 'ref', 'discover', 'runtime'}:
                raise Error('Invalid source: ' + name)
            if 'runtime' in source:
                runtime.validate(source['runtime'])
            if not isinstance(source.get('repo'), str) or not source['repo']:
                raise Error('Source requires repo: ' + name)
            ref = source.get('ref', 'HEAD')
            if not isinstance(ref, str) or not ref or ref.startswith('-'):
                raise Error('Invalid source ref: ' + name)
            pattern = source.get('discover', '**/SKILL.md')
            if not isinstance(pattern, str) or safe_path(pattern).name != 'SKILL.md':
                raise Error('discover must be a SKILL.md glob: ' + name)
        for name, selectors in c['namespaces'].items():
            slug(name)
            if not isinstance(selectors, list) or not all(isinstance(s, str) and '/' in s for s in selectors):
                raise Error('namespace selectors must be source/skill patterns')
        if not isinstance(c.get('fallbacks', {}), dict):
            raise Error('fallbacks must map source identifiers to namespaces')
        for source, namespace in c.get('fallbacks', {}).items():
            if source not in c['sources']:
                raise Error('Unknown fallback source: ' + source)
            slug(namespace)
        self.namespace_shortcuts = c.get('namespace_shortcuts', {})
        if not isinstance(self.namespace_shortcuts, dict):
            raise Error('namespace_shortcuts must map namespaces to shortcuts')
        namespaces = set(c['namespaces']) | set(c.get('fallbacks', {}).values())
        self.shortcut_namespaces = {}
        for namespace, shortcut in self.namespace_shortcuts.items():
            if namespace not in namespaces:
                raise Error('Unknown namespace for shortcut: ' + namespace)
            slug(shortcut)
            if shortcut in namespaces or shortcut in self.shortcut_namespaces:
                raise Error('Namespace shortcut collision: ' + shortcut)
            self.shortcut_namespaces[shortcut] = namespace

    @contextlib.contextmanager
    def exclusive(self):
        self.state.mkdir(parents=True, exist_ok=True)
        with (self.state / 'operation.lock').open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def source_url(self, source):
        repo = source['repo']
        if not repo.startswith(('./', '../')) and re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
            return 'https://github.com/' + repo + '.git'
        if repo.startswith(('https://', 'ssh://', 'git@', 'file://')):
            return repo
        path = Path(repo).expanduser()
        return str((self.root / path).resolve())

    def repository(self, source, update=False):
        url = self.source_url(source)
        self.cache.mkdir(parents=True, exist_ok=True)
        repo = self.cache / (digest(url) + '.git')
        if not repo.exists():
            temp = Path(tempfile.mkdtemp(prefix='clone-', dir=str(self.cache)))
            try:
                git('init', '--bare', temp / 'repo')
                git('-C', temp / 'repo', 'remote', 'add', 'origin', url)
                os.replace(temp / 'repo', repo)
            finally:
                shutil.rmtree(temp, ignore_errors=True)
        if update:
            git('-C', repo, 'fetch', '--depth=1', 'origin', source.get('ref', 'HEAD'))
        return repo

    def tree(self, repo, commit):
        output = git('-C', repo, 'ls-tree', '-rz', '--full-tree', commit)
        entries = {}
        for entry in output.split(b'\0'):
            if entry:
                header, raw_path = entry.split(b'\t', 1)
                mode, kind, oid = header.decode().split()
                path = raw_path.decode('utf-8')
                safe_path(path)
                entries[path] = (mode, kind, oid)
        return entries

    def blob(self, repo, oid):
        return git('-C', repo, 'cat-file', 'blob', oid)

    def discover(self, repo, commit, pattern):
        tree = self.tree(repo, commit)
        result = []
        identities = set()
        for path, (mode, kind, oid) in sorted(tree.items()):
            if not matches_glob(path, pattern):
                continue
            if mode not in ('100644', '100755') or kind != 'blob':
                raise Error('Skill entry must be a regular file: ' + path)
            meta = metadata(self.blob(repo, oid).decode('utf-8'))
            # Path is the public identity, independent of upstream naming preferences.
            name = PurePosixPath(path).parent.name if '/' in path else meta['name']
            slug(name)
            if name in identities:
                raise Error('Duplicate discovered skill identity: ' + name)
            identities.add(name)
            result.append({'name': name, 'path': path, 'description': meta['description'], 'upstream_name': meta['name']})
        if not result:
            raise Error('No skills discovered for pattern ' + pattern)
        return result

    def selected(self, lock):
        result = []
        names = set()
        ids = {source + '/' + skill['name']: (source, skill)
               for source, info in lock['sources'].items() for skill in info['skills']}
        assignments = []
        claimed = set()
        for namespace, selectors in sorted(self.config['namespaces'].items()):
            matched = set()
            for selector in selectors:
                matches = {identity for identity in ids if fnmatch.fnmatchcase(identity, selector)}
                if not matches:
                    raise Error('Selector matches no skills: ' + selector)
                matched.update(matches)
            assignments.extend((namespace, identity) for identity in matched)
            claimed.update(matched)
        for identity, (source, _) in ids.items():
            namespace = self.config.get('fallbacks', {}).get(source)
            if namespace is not None and identity not in claimed:
                assignments.append((namespace, identity))
        for namespace, identity in sorted(assignments):
            source, skill = ids[identity]
            prefix = self.namespace_shortcuts.get(namespace, namespace)
            name = f"{prefix}-{source}-{skill['name']}"
            if len(name) > 64:
                raise Error('Installed name exceeds 64 characters: ' + name)
            if name in names:
                raise Error('Installed name collision: ' + name)
            names.add(name)
            result.append(dict(skill, id=identity, namespace=namespace, installed_name=name, source=source))
        return result

    def update(self):
        lock = {'version': 1, 'manifest': digest(self.config), 'sources': {}}
        for name, source in sorted(self.config['sources'].items()):
            repo = self.repository(source, update=True)
            commit = git('-C', repo, 'rev-parse', '--verify', 'FETCH_HEAD^{commit}').decode().strip()
            skills = self.discover(repo, commit, source.get('discover', '**/SKILL.md'))
            lock['sources'][name] = {'repo': self.source_url(source), 'commit': commit, 'skills': skills}
        self.selected(lock)
        write_json(self.lock_path, lock)
        return lock

    def locked(self):
        lock = read_json(self.lock_path)
        if lock.get('version') != 1 or lock.get('manifest') != digest(self.config):
            raise Error('Lockfile is stale; run skill update and review the lockfile')
        if set(lock.get('sources', {})) != set(self.config['sources']):
            raise Error('Lockfile source inventory mismatch')
        for name, info in lock['sources'].items():
            if not re.fullmatch(r'[0-9a-f]{40,64}', info.get('commit', '')):
                raise Error('Invalid locked commit: ' + name)
            if info.get('repo') != self.source_url(self.config['sources'][name]):
                raise Error('Locked repository mismatch: ' + name)
        return lock

    def active(self):
        if not self.target.exists() and not self.target.is_symlink():
            return None
        if not self.target.is_symlink():
            raise Error('Refusing to replace unmanaged target: ' + str(self.target))
        resolved = self.target.resolve()
        generations = (self.state / 'generations').resolve()
        if resolved.parent != generations:
            raise Error('Refusing to replace foreign target symlink: ' + str(self.target))
        state = read_json(resolved / '.managed.json')
        if state.get('owner') != str(self.path):
            raise Error('Target is owned by a different manifest')
        return state

    def plan(self, lock):
        active = self.active()
        old = {s['installed_name']: s for s in active['skills']} if active else {}
        new = {s['installed_name']: dict(s, commit=lock['sources'][s['source']]['commit']) for s in self.selected(lock)}
        for item in old.values():
            item.pop('runtime', None)
        result = {'add': sorted(new.keys() - old.keys()), 'remove': sorted(old.keys() - new.keys()),
                  'change': sorted(k for k in new.keys() & old.keys() if new[k] != old[k])}
        previous = (active or {}).get('runtimes', {})
        desired = self.runtime_specs(lock)
        if previous or desired:
            old_specs = {name: info['spec'] for name, info in previous.items()}
            result['runtimes'] = {'add': sorted(desired.keys() - old_specs.keys()),
                                  'remove': sorted(old_specs.keys() - desired.keys()),
                                  'change': sorted(name for name in desired.keys() & old_specs.keys()
                                                   if desired[name] != old_specs[name])}
        return result

    def runtime_specs(self, lock):
        selected_sources = {skill['source'] for skill in self.selected(lock)}
        return {name: {'commit': lock['sources'][name]['commit'], 'config': source['runtime']}
                for name, source in self.config['sources'].items()
                if name in selected_sources and 'runtime' in source}

    def refresh(self, lock, rebuild_runtimes=False):
        plan = self.plan(lock)
        skills = self.selected(lock)
        # Pinned documents may link to a skill by its unabbreviated installed name.
        full_names = {}
        installed_names = {skill['installed_name'] for skill in skills}
        for skill in skills:
            full_name = f"{skill['namespace']}-{skill['source']}-{skill['name']}"
            if full_name not in installed_names:
                full_names.setdefault(full_name, []).append(skill['installed_name'])
        renamed_links = {name: targets[0] for name, targets in full_names.items() if len(targets) == 1}
        snapshots = {}
        for name, info in lock['sources'].items():
            repo = self.repository(self.config['sources'][name])
            try:
                git('-C', repo, 'cat-file', '-e', info['commit'] + '^{commit}')
            except Error:
                git('-C', repo, 'fetch', '--depth=1', 'origin', info['commit'])
            discovered = self.discover(repo, info['commit'], self.config['sources'][name].get('discover', '**/SKILL.md'))
            if discovered != info['skills']:
                raise Error('Locked skill inventory differs from source: ' + name)
            snapshots[name] = (repo, self.tree(repo, info['commit']))
        generations = self.state / 'generations'
        generations.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='generation-', dir=str(generations)))
        temp_link = None
        try:
            runtimes = {}
            previous_runtimes = (self.active() or {}).get('runtimes', {})
            for name, spec in self.runtime_specs(lock).items():
                root = stage / '.runtimes' / name
                reusable = (None if rebuild_runtimes else
                            runtime.reusable_path(previous_runtimes.get(name), spec, generations, name))
                if reusable is not None:
                    root.parent.mkdir(parents=True, exist_ok=True)
                    root.symlink_to(reusable, target_is_directory=True)
                    root = reusable
                else:
                    repo, tree = snapshots[name]
                    runtime.materialize(root, tree, lambda oid: self.blob(repo, oid))
                    runtime.prepare(root, self.root, spec['config'], repo, spec['commit'], git)
                    runtime.rewrite_documents(root, spec['config'])
                runtimes[name] = {'path': str(root), 'spec': spec}
            installed = []
            for skill in skills:
                peers = {}
                for sibling in skills:
                    if sibling['source'] == skill['source']:
                        peers.setdefault(sibling['upstream_name'], []).append(sibling)
                siblings = renamed_links.copy()
                for name, options in peers.items():
                    local = [s for s in options if s['namespace'] == skill['namespace']]
                    candidates = local or options
                    if len(candidates) == 1:
                        siblings[name] = candidates[0]['installed_name']
                repo, tree = snapshots[skill['source']]
                prefix = str(PurePosixPath(skill['path']).parent)
                prefix = '' if prefix == '.' else prefix + '/'
                dest = stage / skill['installed_name']
                dest.mkdir()
                files = {}
                for path, (mode, kind, oid) in tree.items():
                    if not path.startswith(prefix) or (not prefix and path.startswith('.git/')):
                        continue
                    if kind != 'blob' or mode not in ('100644', '100755'):
                        raise Error('Unsupported symlink or submodule in skill: ' + path)
                    files[path[len(prefix):]] = (mode, self.blob(repo, oid))
                if skill['source'] in runtimes:
                    config = self.config['sources'][skill['source']]['runtime']
                    rendered = runtime.rendered_files(Path(runtimes[skill['source']]['path']),
                                                      config.get('skill_path'), skill['name'])
                    for relative, mode, data in rendered or []:
                        files[relative] = (mode, data)
                for relative, (mode, data) in files.items():
                    target = dest / safe_path(relative)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if relative == 'SKILL.md':
                        data = rename_skill(data.decode('utf-8'), skill['installed_name']).encode()
                    if '/' not in relative and relative.lower().endswith('.md'):
                        data = rewrite_sibling_links(data.decode('utf-8'), siblings).encode()
                    if skill['source'] in runtimes and relative.lower().endswith('.md'):
                        root = Path(runtimes[skill['source']]['path'])
                        data = runtime.rewrite(data.decode('utf-8'),
                                               self.config['sources'][skill['source']]['runtime'], root).encode()
                        if relative == 'SKILL.md':
                            data = runtime.context(data.decode('utf-8'), root, skill['path'],
                                                   self.path, skill['source']).encode()
                    target.write_bytes(data)
                    target.chmod(0o755 if mode == '100755' else 0o644)
                # Keep upstream root license alongside nested skills.
                for path, (mode, kind, oid) in tree.items():
                    if '/' not in path and re.match(r'(?i)^(license|copying|notice)(\.|$)', path):
                        if mode not in ('100644', '100755') or kind != 'blob':
                            raise Error('License must be a regular file: ' + path)
                        if not (dest / path).exists():
                            (dest / path).write_bytes(self.blob(repo, oid))
                item = dict(skill, commit=lock['sources'][skill['source']]['commit'])
                if skill['source'] in runtimes:
                    item['runtime'] = runtimes[skill['source']]
                installed.append(item)
            state = {'owner': str(self.path), 'lock': digest(lock), 'skills': installed, 'runtimes': runtimes}
            write_json(stage / '.managed.json', state)
            write_json(stage / 'catalog.json', installed)
            self.target.parent.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(prefix='.skill-link-', dir=str(self.target.parent))
            os.close(fd)
            os.unlink(temp)
            temp_link = Path(temp)
            temp_link.symlink_to(stage)
            self.active()  # Recheck ownership just before switching.
            os.replace(temp_link, self.target)
            temp_link = None
            stage = None
            return plan
        finally:
            if temp_link is not None:
                temp_link.unlink(missing_ok=True)
            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Declarative skill manager (Python 3.10+, Git, POSIX)')
    parser.add_argument('--manifest', default='skills.json', help='manifest path (default: skills.json)')
    parser.add_argument('command', nargs='?', choices=['update', 'plan', 'refresh', 'list', 'browse', 'tree', 'runtime'])
    parser.add_argument('-n', '--namespace', help='filter by namespace or its shortcut')
    parser.add_argument('--plain', action='store_true', help='print list instead of opening the viewer')
    parser.add_argument('--query', default='', help='initial fuzzy search query for the viewer')
    parser.add_argument('--group-by', choices=['use-case', 'provider'], default='use-case',
                        help='tree grouping (default: use-case)')
    parser.add_argument('--rebuild-runtimes', action='store_true',
                        help='rebuild shared runtimes during refresh instead of reusing them')
    args, extra = parser.parse_known_args(argv)
    args.command = args.command or 'list'
    if args.command != 'runtime' and extra:
        parser.error('unrecognized arguments: ' + ' '.join(extra))
    if args.command == 'runtime' and (len(extra) < 3 or extra[1] != '--'):
        parser.error('usage: skill runtime SOURCE -- COMMAND [ARG ...]')
    try:
        manager = Manager(args.manifest)
        if args.command == 'runtime':
            lock = manager.locked()
            source = extra[0]
            specs = manager.runtime_specs(lock)
            if source not in specs:
                raise Error('No selected shared runtime configured for source: ' + source)
            active = manager.active()
            record = (active or {}).get('runtimes', {}).get(source)
            if record is None or record['spec'] != specs[source]:
                raise Error('Runtime is missing or outdated; run skill refresh')
            root = (manager.target.resolve() / '.runtimes' / source).resolve()
            if Path(record['path']) != root or not root.is_dir():
                raise Error('Installed runtime path does not match the managed generation')
            command = [runtime.expand(arg, root, manager.root) for arg in extra[2:]]
            if '/' in command[0] and not Path(command[0]).is_absolute():
                command[0] = str(root / command[0])
            result = subprocess.run(command, env=runtime.environment(specs[source]['config'], root, manager.root))
            return result.returncode
        if args.command in ('list', 'browse', 'tree'):
            lock = manager.locked()
            namespace = manager.shortcut_namespaces.get(args.namespace, args.namespace)
            if args.command == 'tree':
                from .viewer import render_tree
                print(render_tree(manager, lock, namespace, args.group_by))
                return 0
            interactive = (args.command == 'browse' or
                           (not args.plain and sys.stdin.isatty() and sys.stdout.isatty()))
            if interactive:
                from .viewer import browse
                browse(manager, lock, namespace, args.query, args.group_by)
            else:
                for item in manager.selected(lock):
                    if namespace is None or namespace == item['namespace']:
                        print('{}\t{}\t{}'.format(item['installed_name'], item['id'], item['description']))
        else:
            with manager.exclusive():
                if args.command == 'update':
                    lock = manager.update()
                    print('Locked {} sources, {} selected skills. Review {}.'.format(len(lock['sources']), len(manager.selected(lock)), manager.lock_path))
                else:
                    lock = manager.locked()
                    plan = (manager.refresh(lock, rebuild_runtimes=args.rebuild_runtimes)
                            if args.command == 'refresh' else manager.plan(lock))
                    print(json.dumps(plan, indent=2))
        return 0
    except (Error, OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        print('skill: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
