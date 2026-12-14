"""Tree and preview data for the persistent terminal browser."""
import re
import sys
import textwrap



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
        status = 'not installed — run skill refresh'
    elif not path.is_file():
        status = 'installed file missing — run skill refresh'
    elif previous.get('commit') != source['commit']:
        status = 'update pending — run skill refresh'
    else:
        status = 'installed (recorded revision matches lock)'
    lines = [name, 'namespace: ' + skill['namespace'], 'identity:  ' + skill['id'],
             'status:    ' + status, '', 'description',
             textwrap.fill(clean(skill['description']), width=78), '',
             'provenance', '----------', 'repository: ' + source['repo'],
             'revision:   ' + source['commit'], 'source:     ' + skill['path'],
             'installed:  ' + str(path)]
    if previous is not None and path.is_file():
        try:
            with path.open('rb') as stream:
                data = stream.read(65537)
            body = data[:65536].decode('utf-8', errors='replace')
            lines.extend(['', 'installed skill file', '------------------', clean(body, multiline=True)])
            if len(data) > 65536:
                lines.append('\n[preview truncated at 64 kib]')
        except OSError as exc:
            lines.extend(['', 'could not read installed skill: ' + str(exc)])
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
                               repository_label(lock['sources'][skill['source']]['repo']),
                               clean(skill['installed_name'])]))
    trees = {mode: tree_nodes(skills, lock, mode) for mode in ('use-case', 'provider')}
    return skills, rows, previews, trees


def browse(manager, lock, namespace=None, query='', group_by='use-case'):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError('Interactive browsing requires a terminal; use skill list --plain')
    from .interactive import run
    run(manager, lock, namespace, query, group_by)
