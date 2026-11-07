"""Opt-in shared runtime snapshots and preparation."""
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess


def validate(config):
    if not isinstance(config, dict) or set(config) - {'prepare', 'env', 'paths', 'git', 'timeout', 'skill_path'}:
        raise ValueError('Unknown runtime field')
    commands = config.get('prepare', [])
    if not isinstance(commands, list) or any(
            not isinstance(command, list) or not command or
            any(not isinstance(arg, str) or not arg or '\0' in arg for arg in command)
            for command in commands):
        raise ValueError('runtime.prepare must be a list of nonempty argv lists')
    env = config.get('env', {})
    if not isinstance(env, dict) or any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key) or
                                        not isinstance(value, str) or '\0' in value
                                        for key, value in env.items()):
        raise ValueError('runtime.env must map environment variable names to strings')
    paths = config.get('paths', [])
    if not isinstance(paths, list) or any(not isinstance(path, str) or not path or '\0' in path for path in paths):
        raise ValueError('runtime.paths must be nonempty string prefixes')
    if not isinstance(config.get('git', False), bool):
        raise ValueError('runtime.git must be a boolean')
    if 'skill_path' in config:
        path = config['skill_path']
        if (not isinstance(path, str) or not path or PurePosixPath(path).is_absolute()
                or '..' in PurePosixPath(path).parts or '\\' in path or '\0' in path):
            raise ValueError('runtime.skill_path must be a safe relative template')
    timeout = config.get('timeout', 900)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError('runtime.timeout must be a positive integer in seconds')


def expand(value, root, project):
    value = value.replace('{runtime}', str(root)).replace('{project}', str(project))
    return re.sub(r'\{([A-Za-z_][A-Za-z0-9_]*)\}',
                  lambda match: os.environ.get(match.group(1), match.group(0)), value)


def materialize(root, tree, blob):
    """Write tracked files, permitting only symlinks contained by the snapshot."""
    root.mkdir(parents=True)
    links = []
    for path, (mode, kind, oid) in tree.items():
        parts = PurePosixPath(path).parts
        if not parts or '..' in parts or parts[0] == '.git' or PurePosixPath(path).is_absolute():
            raise ValueError('Unsafe runtime path: ' + path)
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if kind != 'blob' or mode not in ('100644', '100755', '120000'):
            raise ValueError('Unsupported submodule or file in runtime: ' + path)
        data = blob(oid)
        if mode == '120000':
            destination = data.decode('utf-8')
            if not destination or os.path.isabs(destination) or '\0' in destination:
                raise ValueError('Runtime symlink must stay inside its snapshot: ' + path)
            # Validate before creating any links so chained links cannot escape.
            lexical = Path(os.path.abspath(target.parent / destination))
            if not lexical.is_relative_to(root):
                raise ValueError('Runtime symlink escapes its snapshot: ' + path)
            links.append((target, destination))
        else:
            target.write_bytes(data)
            target.chmod(0o755 if mode == '100755' else 0o644)
    for target, destination in links:
        target.symlink_to(destination)
    for target, _ in links:
        try:
            if not target.resolve().is_relative_to(root):
                raise ValueError('Runtime symlink escapes its snapshot: ' + str(target))
        except RuntimeError as exc:
            raise ValueError('Runtime symlink loop: ' + str(target)) from exc


def reusable_path(record, spec, generations, source):
    """Reuse only a matching runtime owned by an earlier managed generation."""
    if not isinstance(record, dict) or record.get('spec') != spec:
        return None
    try:
        root = Path(record['path']).resolve()
        relative = root.relative_to(generations.resolve())
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return None
    if (len(relative.parts) != 3 or relative.parts[1:] != ('.runtimes', source)
            or not relative.parts[0].startswith('generation-') or not root.is_dir()):
        return None
    return root


def environment(config, root, project):
    environment = os.environ.copy()
    environment.update({key: expand(value, root, project) for key, value in config.get('env', {}).items()})
    environment['SKILL_RUNTIME_ROOT'] = str(root)
    environment['SKILL_PROJECT_ROOT'] = str(project)
    return environment


def prepare(root, project, config, repo, commit, git):
    if config.get('git', False):
        git('init', '--quiet', root)
        git('-C', root, 'fetch', '--quiet', '--depth=1', repo, commit)
        git('-C', root, 'update-ref', 'HEAD', commit)
        git('-C', root, 'read-tree', commit)
    # Logs live with the generation; nothing is activated if any command fails.
    with (root / '.skill-prepare.log').open('wb') as log:
        for command in config.get('prepare', []):
            argv = [expand(arg, root, project) for arg in command]
            try:
                result = subprocess.run(argv, cwd=root, env=environment(config, root, project), stdout=log,
                                        stderr=subprocess.STDOUT, timeout=config.get('timeout', 900))
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ValueError('Runtime preparation failed for {}: {}'.format(command[0], exc)) from exc
            if result.returncode:
                log.flush()
                with (root / '.skill-prepare.log').open('rb') as stream:
                    stream.seek(0, os.SEEK_END)
                    size = stream.tell()
                    stream.seek(max(0, size - 4096))
                    tail = stream.read().decode('utf-8', errors='replace').strip()
                raise ValueError('Runtime preparation failed (exit {}): {}\n{}'.format(
                    result.returncode, command[0], tail))


def rewrite(text, config, root):
    for prefix in sorted(config.get('paths', []), key=len, reverse=True):
        text = text.replace(prefix, str(root))
    return text


def rewrite_documents(root, config):
    for path in root.rglob('*.md'):
        relative = path.relative_to(root)
        if path.is_symlink() or any(part in {'.git', 'node_modules', '.runtime-tools', '.browsers'}
                                    for part in relative.parts):
            continue
        original = path.read_text(encoding='utf-8')
        changed = rewrite(original, config, root)
        if changed != original:
            path.write_text(changed, encoding='utf-8')


def rendered_files(root, template, name):
    """Read optional generated skill files while containing symlink traversal."""
    if template is None:
        return None
    folder = root / template.replace('{name}', name)
    if not (folder / 'SKILL.md').is_file():
        return None
    files = []

    def visit(path, ancestors):
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            raise ValueError('Generated skill path escapes runtime: ' + str(path))
        if path.is_dir():
            if resolved in ancestors:
                raise ValueError('Generated skill symlink loop: ' + str(path))
            for child in sorted(path.iterdir()):
                visit(child, ancestors | {resolved})
        elif path.is_file():
            mode = '100755' if path.stat().st_mode & 0o111 else '100644'
            files.append((path.relative_to(folder).as_posix(), mode, path.read_bytes()))
        else:
            raise ValueError('Unsupported generated skill file: ' + str(path))

    visit(folder, set())
    return files


def context(text, root, source_path, manifest, source):
    """Keep the original frontmatter and place managed runtime context after it."""
    lines = text.splitlines(keepends=True)
    end = next(i for i in range(1, len(lines)) if lines[i].strip() == '---')
    launcher = 'python3 {} --manifest {} runtime {} -- COMMAND...'.format(
        shlex.quote(str(Path(__file__).resolve().parents[2] / 'skill')), shlex.quote(str(manifest)), source)
    notice = ('\n<!-- skill-manager runtime -->\n'
              'Shared runtime: `{}`. Original skill directory: `{}`.\n'
              'Use this runtime for shared tools and source-relative resources. '
              'Run project commands from the project workspace, not the runtime.\n'
              'Invoke shared tools with their configured environment using `{}`. '
              'Install, upgrade, and removal are controlled by the manager manifest; '
              'do not run upstream global setup, relink, or upgrade instructions.\n'
              '<!-- /skill-manager runtime -->\n\n').format(
                  root, root / PurePosixPath(source_path).parent, launcher)
    return ''.join(lines[:end + 1]) + notice + ''.join(lines[end + 1:])
