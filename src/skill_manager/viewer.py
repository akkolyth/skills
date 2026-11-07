"""Read-only fzf browser for the locked skill selection."""
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap

from .cli import Error


ANSI = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]')


def clean(text, multiline=False):
    text = ANSI.sub('', str(text))
    if multiline:
        return ''.join(c for c in text if c.isprintable() or c in '\n\t')
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in text).split())


def detail(skill, source, active, target):
    name = skill['installed_name']
    previous = next((s for s in (active or {}).get('skills', [])
                     if s['installed_name'] == name), None)
    path = target / name / 'SKILL.md'
    if previous is None:
        status = 'Not installed — run skill refresh'
    elif not path.is_file():
        status = 'Installed file missing — run skill refresh'
    elif previous.get('commit') != source['commit']:
        status = 'Update pending — run skill refresh'
    else:
        status = 'Installed (recorded revision matches lock)'
    lines = [name, 'Namespace: ' + skill['namespace'], 'Identity:  ' + skill['id'],
             'Status:    ' + status, '', 'Description',
             textwrap.fill(clean(skill['description']), width=78), '',
             'Provenance', '----------', 'Repository: ' + source['repo'],
             'Revision:   ' + source['commit'], 'Source:     ' + skill['path'],
             'Installed:  ' + str(path)]
    if previous is not None and path.is_file():
        try:
            with path.open('rb') as stream:
                data = stream.read(65537)
            body = data[:65536].decode('utf-8', errors='replace')
            lines.extend(['', 'Installed SKILL.md', '------------------', clean(body, multiline=True)])
            if len(data) > 65536:
                lines.append('\n[Preview truncated at 64 KiB]')
        except OSError as exc:
            lines.extend(['', 'Could not read installed skill: ' + str(exc)])
    return clean('\n'.join(lines), multiline=True) + '\n'


def repository_label(repo):
    value = clean(repo).rstrip('/')
    if value.endswith('.git'):
        value = value[:-4]
    for prefix in ('https://github.com/', 'ssh://git@github.com/', 'git@github.com:'):
        if value.startswith(prefix):
            return value[len(prefix):]
    return value


def provider_label(repo):
    label = repository_label(repo)
    parts = label.split('/')
    return parts[0] if len(parts) == 2 and all(parts) and ':' not in label else label


def tree_nodes(skills, lock, group_by='use-case'):
    """Build stable leaf IDs and hierarchy-specific group IDs."""
    if group_by not in ('use-case', 'provider'):
        raise ValueError('Unknown tree grouping: ' + group_by)
    nodes = {i: {'kind': 'skill', 'skill': skill, 'children': []}
             for i, skill in enumerate(skills)}
    next_id = len(skills)
    kinds = ('namespace', 'repository') if group_by == 'use-case' else ('provider', 'repository', 'namespace')

    def key(index, kind):
        skill = skills[index]
        repo = lock['sources'][skill['source']]['repo']
        if kind == 'namespace':
            return skill['namespace']
        return provider_label(repo) if kind == 'provider' else repo

    def group(members, depth):
        nonlocal next_id
        if depth == len(kinds):
            return sorted(members, key=lambda i: (skills[i]['source'], skills[i]['name']))
        kind = kinds[depth]
        groups = []
        for value in sorted({key(i, kind) for i in members}):
            children = [i for i in members if key(i, kind) == value]
            identity = next_id
            next_id += 1
            groups.append(identity)
            nodes[identity] = {'kind': kind, 'label': repository_label(value) if kind == 'repository' else value,
                               'children': group(children, depth + 1), 'count': len(children)}
        return groups

    roots = group(list(range(len(skills))), 0)
    return nodes, roots


def visible_tree(nodes, roots, collapsed=()):
    result = []

    def visit(identity, prefix='', branch='', last=True):
        node = nodes[identity]
        if node['kind'] == 'skill':
            skill = node['skill']
            label = skill['name'] + ' [' + skill['source'] + ']'
        else:
            marker = '▸' if identity in collapsed else '▾'
            label = '{} {} ({})'.format(marker, node['label'], node['count'])
        result.append((identity, prefix + branch + clean(label)))
        if identity not in collapsed:
            children = node['children']
            child_prefix = prefix + (('    ' if last else '│   ') if branch else '')
            for index, child in enumerate(children):
                final = index == len(children) - 1
                visit(child, child_prefix, '└── ' if final else '├── ', final)

    for root in roots:
        visit(root)
    return result


def render_tree(manager, lock, namespace=None, group_by='use-case'):
    skills = [s for s in manager.selected(lock) if namespace is None or s['namespace'] == namespace]
    nodes, roots = tree_nodes(skills, lock, group_by)
    return '\n'.join(label for _, label in visible_tree(nodes, roots))


def snapshot(manager, lock, namespace):
    """Prepare a complete viewer snapshot before replacing the displayed state."""
    skills = [s for s in manager.selected(lock) if namespace is None or s['namespace'] == namespace]
    active = manager.active() if skills else None
    target = manager.target.resolve() if active else manager.target
    rows, previews = [], []
    for index, skill in enumerate(skills):
        previews.append(detail(skill, lock['sources'][skill['source']], active, target))
        rows.append('\t'.join([str(index), clean(skill['namespace']), clean(skill['id']),
                               clean(skill['description']),
                               repository_label(lock['sources'][skill['source']]['repo'])]))
    trees = {mode: tree_nodes(skills, lock, mode) for mode in ('use-case', 'provider')}
    return skills, rows, previews, trees


def browse(manager, lock, namespace=None, query='', group_by='use-case'):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError('Interactive browsing requires a terminal; use skill list --plain')
    executable = shutil.which('fzf')
    if executable is None:
        raise ValueError('Interactive browsing requires fzf. Install fzf or use skill list --plain')
    skills, rows, previews, trees = snapshot(manager, lock, namespace)
    if not skills:
        print('No skills match this namespace.')
        return
    if group_by not in trees:
        raise ValueError('Unknown tree grouping: ' + group_by)
    collapsed_modes = {mode: set() for mode in trees}
    with tempfile.TemporaryDirectory(prefix='skill-viewer-') as temporary:
        folder = Path(temporary)
        preview = 'cat -- ' + shlex.quote(str(folder)) + '/{1}'
        preview_position = 'down,50%,wrap' if shutil.get_terminal_size().columns < 100 else 'right,55%,wrap'
        command = [executable, '--layout=reverse', '--border', '--delimiter=\t',
                   '--no-multi', '--cycle', '--no-hscroll',
                   '--preview=' + preview, '--preview-window=' + preview_position]
        environment = os.environ.copy()
        environment.pop('FZF_DEFAULT_OPTS', None)
        environment.pop('FZF_DEFAULT_COMMAND', None)
        searching = bool(query)
        selected = 0
        notice = ''
        while True:
            for index, preview_text in enumerate(previews):
                (folder / str(index)).write_text(preview_text)
            nodes, roots = trees[group_by]
            collapsed = collapsed_modes[group_by]
            for identity, node in nodes.items():
                if node['kind'] != 'skill':
                    (folder / str(identity)).write_text('{}\n{} skills\n\nEnter to expand or collapse.\nTab to switch tree mode.\n/ to search skills.\n'.format(
                        node['label'], node['count']))
            bindings = 'ctrl-j:down,ctrl-k:up,ctrl-d:preview-page-down,ctrl-u:preview-page-up,f2:toggle-preview'
            if searching:
                mode = ['--with-nth=2..', '--prompt=/ ', '--query=' + query, '--expect=enter,esc',
                        '--header=Search skills | Esc {} tree | Up/Down move | Enter details | F2 preview'.format(group_by)]
                offset = selected if selected < len(skills) else 0
                ordered = rows[offset:] + rows[:offset]
                allowed = set(range(len(skills)))
            else:
                mode = ['--with-nth=2', '--disabled', '--no-sort', '--prompt=skills > ', '--query=',
                        '--expect=enter,/,tab,r',
                        '--header={} | Tab {} | / search | r refresh | Enter expand/details | Esc quit{}'.format(
                            'Use case' if group_by == 'use-case' else 'Provider',
                            'provider' if group_by == 'use-case' else 'use case',
                            '\n' + notice if notice else '')]
                bindings += ',change:clear-query,j:down,k:up'
                visible = visible_tree(nodes, roots, collapsed)
                ordered = ['{}\t{}'.format(identity, label) for identity, label in visible]
                allowed = {identity for identity, _ in visible}
            result = subprocess.run(command + mode + ['--bind=' + bindings],
                                    input='\n'.join(ordered) + '\n', text=True,
                                    stdout=subprocess.PIPE, env=environment)
            empty_search_escape = searching and result.returncode == 1 and result.stdout.strip() == 'esc'
            if result.returncode in (1, 130) and not empty_search_escape:
                return
            if result.returncode and not empty_search_escape:
                raise ValueError('fzf exited with status ' + str(result.returncode))
            lines = result.stdout.splitlines()
            if not lines or lines[0] not in ('enter', '/', 'esc', 'tab', 'r'):
                raise ValueError('fzf returned an invalid action')
            key = lines[0]
            if len(lines) > 1:
                identity = lines[1].split('\t', 1)[0].strip()
                if not identity.isdigit() or int(identity) not in allowed:
                    raise ValueError('fzf returned an invalid selection')
                selected = int(identity)
            elif key == 'enter':
                raise ValueError('fzf returned no selection')
            if not searching and key == 'r':
                print('Refreshing locked skills...', flush=True)
                try:
                    with manager.exclusive():
                        fresh_lock = manager.locked()
                        manager.refresh(fresh_lock)
                        fresh_snapshot = snapshot(manager, fresh_lock, namespace)
                    lock = fresh_lock
                    skills, rows, previews, trees = fresh_snapshot
                    if not skills:
                        print('Refresh complete. No skills match this namespace.')
                        return
                    collapsed_modes = {mode: set() for mode in trees}
                    selected = 0
                    notice = 'Refreshed {} skills.'.format(len(skills))
                except (Error, OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
                    notice = 'Refresh failed: ' + clean(str(exc))
                    print(notice, file=sys.stderr, flush=True)
            elif not searching and key == 'tab':
                group_by = 'provider' if group_by == 'use-case' else 'use-case'
                selected = 0
            elif not searching and key == '/':
                searching = True
                query = ''
            elif searching and key == 'esc':
                searching = False
                query = ''
            elif key == 'enter':
                if not searching and nodes[selected]['kind'] != 'skill':
                    if selected in collapsed:
                        collapsed.remove(selected)
                    else:
                        collapsed.add(selected)
                else:
                    print((folder / str(selected)).read_text(), end='')
                    return
            else:
                raise ValueError('fzf returned an invalid mode action')
