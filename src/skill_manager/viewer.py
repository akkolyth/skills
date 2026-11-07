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


def browse(manager, lock, namespace=None, query=''):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError('Interactive browsing requires a terminal; use skill list --plain')
    executable = shutil.which('fzf')
    if executable is None:
        raise ValueError('Interactive browsing requires fzf. Install fzf or use skill list --plain')
    skills = [s for s in manager.selected(lock) if namespace is None or s['namespace'] == namespace]
    if not skills:
        print('No skills match this namespace.')
        return
    # Snapshot one generation; refresh can switch the public symlink while browsing.
    active = manager.active()
    target = manager.target.resolve() if active else manager.target
    with tempfile.TemporaryDirectory(prefix='skill-viewer-') as temporary:
        folder = Path(temporary)
        rows = []
        for index, skill in enumerate(skills):
            (folder / str(index)).write_text(detail(skill, lock['sources'][skill['source']], active, target))
            rows.append('\t'.join([str(index), clean(skill['namespace']), clean(skill['id']),
                                   clean(skill['description'])]))
        # Only a generated integer enters the preview shell; all paths are quoted.
        preview = 'cat -- ' + shlex.quote(str(folder)) + '/{1}'
        preview_position = 'down,50%,wrap' if shutil.get_terminal_size().columns < 100 else 'right,55%,wrap'
        command = [executable, '--layout=reverse', '--border', '--delimiter=\t',
                   '--with-nth=2..', '--no-multi', '--cycle', '--no-hscroll',
                   '--prompt=Skills > ', '--query=' + query,
                   '--header=Type to search | Up/Down or Ctrl-J/K move | Enter details | Esc quit | F2 preview',
                   '--preview=' + preview, '--preview-window=' + preview_position,
                   '--bind=ctrl-j:down,ctrl-k:up,ctrl-d:preview-page-down,ctrl-u:preview-page-up,f2:toggle-preview']
        environment = os.environ.copy()
        environment.pop('FZF_DEFAULT_OPTS', None)
        environment.pop('FZF_DEFAULT_COMMAND', None)
        result = subprocess.run(command, input='\n'.join(rows) + '\n', text=True,
                                stdout=subprocess.PIPE, env=environment)
        if result.returncode in (1, 130):
            return
        if result.returncode:
            raise ValueError('fzf exited with status ' + str(result.returncode))
        identity = result.stdout.split('\t', 1)[0].strip()
        if not identity.isdigit() or int(identity) >= len(skills):
            raise ValueError('fzf returned an invalid selection')
        print((folder / str(int(identity))).read_text(), end='')
