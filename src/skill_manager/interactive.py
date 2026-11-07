"""Persistent curses browser; navigation never restarts the terminal session."""
import curses
import os
import shutil
import subprocess
import textwrap

from .cli import Error
from .viewer import clean, detail, snapshot, visible_tree


def fuzzy_score(query, text):
    """Rank case-insensitive subsequences, preferring early compact matches."""
    query, text = query.casefold(), text.casefold()
    position, score, previous = 0, 0, -1
    for character in query:
        found = text.find(character, position)
        if found < 0:
            return None
        score += found if previous < 0 else (found - previous - 1) * 2
        previous, position = found, found + 1
    return score


def collapsed_leaves(nodes):
    return {identity for identity, node in nodes.items()
            if node['children'] and all(nodes[child]['kind'] == 'skill' for child in node['children'])}


class BrowserState:
    def __init__(self, manager, lock, namespace=None, query='', group_by='use-case'):
        self.manager, self.lock, self.namespace = manager, lock, namespace
        self.group_by, self.query, self.searching = group_by, query, bool(query)
        self.notice = ''
        self.preview_offset = 0
        self.show_preview = True
        self._install(snapshot(manager, lock, namespace))

    def _install(self, data):
        skills, rows, previews, trees = data
        if self.group_by not in trees:
            raise ValueError('Unknown tree grouping: ' + self.group_by)
        self.skills, self.search_rows, self.previews, self.trees = skills, rows, previews, trees
        self.collapsed = {mode: collapsed_leaves(nodes) for mode, (nodes, _) in trees.items()}
        self.positions = {mode: 0 for mode in trees}
        self.search_position = 0
        self.target = self.manager.target.resolve()
        self.preview_offset = 0

    def rows(self):
        if self.searching:
            matches = []
            for index, row in enumerate(self.search_rows):
                score = fuzzy_score(self.query, row.split('\t', 1)[1])
                if score is not None:
                    skill = self.skills[index]
                    label = '{} / {} [{}]'.format(skill['namespace'], skill['name'], skill['source'])
                    matches.append((score, index, label))
            return [(index, label) for _, index, label in sorted(matches)]
        nodes, roots = self.trees[self.group_by]
        return visible_tree(nodes, roots, self.collapsed[self.group_by])

    @property
    def position(self):
        return self.search_position if self.searching else self.positions[self.group_by]

    @position.setter
    def position(self, value):
        if self.searching:
            self.search_position = value
        else:
            self.positions[self.group_by] = value

    def selected(self):
        rows = self.rows()
        if not rows:
            return None
        self.position = min(self.position, len(rows) - 1)
        return rows[self.position][0]

    def move(self, delta):
        rows = self.rows()
        if rows:
            self.position = (self.position + delta) % len(rows)
            self.preview_offset = 0

    def switch(self):
        self.group_by = 'provider' if self.group_by == 'use-case' else 'use-case'
        self.preview_offset = 0

    def search(self):
        self.searching, self.query, self.search_position = True, '', 0
        self.preview_offset = 0

    def leave_search(self):
        self.searching, self.query, self.search_position = False, '', 0
        self.preview_offset = 0

    def edit_query(self, value):
        self.query = value
        self.search_position, self.preview_offset = 0, 0

    def activate(self, expand_only=False):
        identity = self.selected()
        if identity is None:
            return None
        nodes, _ = self.trees[self.group_by]
        if not self.searching and nodes[identity]['kind'] != 'skill':
            collapsed = self.collapsed[self.group_by]
            if identity in collapsed:
                collapsed.remove(identity)
            elif not expand_only:
                collapsed.add(identity)
            self.preview_offset = 0
            return None
        skill = self.skills[identity]
        path = self.target / skill['installed_name'] / 'SKILL.md'
        if not path.is_file():
            self.notice = 'Skill is not installed. Press r to refresh before opening it.'
            return None
        return path

    def collapse_or_parent(self):
        if self.searching:
            return
        identity = self.selected()
        if identity is None:
            return
        nodes, _ = self.trees[self.group_by]
        collapsed = self.collapsed[self.group_by]
        if nodes[identity]['children'] and identity not in collapsed:
            collapsed.add(identity)
            return
        parent = next((key for key, node in nodes.items() if identity in node['children']), None)
        if parent is not None:
            collapsed.add(parent)
            self.position = next(i for i, row in enumerate(self.rows()) if row[0] == parent)
        self.preview_offset = 0

    def preview(self):
        identity = self.selected()
        if identity is None:
            return 'No matching skills. Esc returns to the tree.'
        nodes, _ = self.trees[self.group_by]
        if self.searching or nodes[identity]['kind'] == 'skill':
            return self.previews[identity]
        node = nodes[identity]
        return '{}\n{} skills\n\nEnter or Right: expand/collapse\n/: search all skills\nTab: switch tree view'.format(
            node['label'], node['count'])

    def refresh(self):
        try:
            with self.manager.exclusive():
                lock = self.manager.locked()
                self.manager.refresh(lock)
                data = snapshot(self.manager, lock, self.namespace)
            self._install(data)
            self.lock = lock
            self.notice = 'Refreshed {} skills.'.format(len(self.skills))
            return True
        except (Error, OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
            self.notice = 'Refresh failed: ' + clean(str(exc))
            return False


def open_editor(screen, path):
    editor = shutil.which('nvim')
    if editor is None:
        return 'nvim is not installed; install it to open skill files.'
    curses.def_prog_mode()
    curses.endwin()
    try:
        result = subprocess.run([editor, '-R', '--', str(path)])
        return 'Returned from nvim.' if result.returncode == 0 else 'nvim exited with status {}.'.format(result.returncode)
    except OSError as exc:
        return 'Could not open nvim: ' + clean(str(exc))
    finally:
        curses.reset_prog_mode()
        screen.keypad(True)
        screen.touchwin()
        try:
            curses.curs_set(0)
        except curses.error:
            pass


def put(screen, y, x, text, width, attribute=0):
    height, columns = screen.getmaxyx()
    if y < 0 or y >= height or x < 0 or x >= columns or width <= 0:
        return
    try:
        screen.addnstr(y, x, clean(text), min(width, columns - x - 1), attribute)
    except curses.error:
        pass


def draw(screen, state):
    height, width = screen.getmaxyx()
    screen.erase()
    mode = 'Use case' if state.group_by == 'use-case' else 'Provider'
    put(screen, 0, 0, '{} | Tab view | / search | r refresh | Enter open/expand | q quit'.format(mode), width,
        curses.A_BOLD)
    prompt = '/ ' + state.query if state.searching else 'skills >'
    put(screen, 1, 0, prompt, width, curses.A_BOLD)
    if height < 6 or width < 24:
        put(screen, 2, 0, 'Enlarge terminal to browse.', width)
        screen.noutrefresh()
        curses.doupdate()
        return
    body_height = height - 4
    list_width, list_height = width, body_height
    preview_box = None
    if state.show_preview:
        if width >= 110:
            list_width = width // 2
            preview_box = (2, list_width + 1, body_height, width - list_width - 1)
            for y in range(2, height - 2):
                put(screen, y, list_width, '│', 1)
        elif height >= 16:
            list_height = max(5, body_height // 2)
            preview_box = (3 + list_height, 0, body_height - list_height - 1, width)
            put(screen, 2 + list_height, 0, '─' * (width - 1), width)
    rows = state.rows()
    selected = state.selected()
    start = max(0, min(state.position - list_height // 2, len(rows) - list_height))
    for offset, (identity, label) in enumerate(rows[start:start + list_height]):
        attribute = curses.A_REVERSE if identity == selected else 0
        put(screen, 2 + offset, 0, ('> ' if identity == selected else '  ') + label, list_width, attribute)
    if not rows:
        put(screen, 2, 0, 'No matching skills.', list_width)
    if preview_box:
        y, x, count, columns = preview_box
        lines = []
        for line in state.preview().splitlines():
            lines.extend(textwrap.wrap(line.expandtabs(4), max(1, columns - 2),
                                       replace_whitespace=False, drop_whitespace=False) or [''])
        state.preview_offset = max(0, min(state.preview_offset, max(0, len(lines) - count)))
        for index, line in enumerate(lines[state.preview_offset:state.preview_offset + count]):
            put(screen, y + index, x, line, columns)
    put(screen, height - 2, 0, state.notice, width)
    put(screen, height - 1, 0, '{} rows | Arrows/j/k move | Left/Right fold | Ctrl-D/U preview | F2 preview'.format(len(rows)), width)
    if state.searching:
        try:
            curses.curs_set(1)
            screen.move(1, min(width - 2, len(prompt)))
        except curses.error:
            pass
    else:
        try:
            curses.curs_set(0)
        except curses.error:
            pass
    screen.noutrefresh()
    curses.doupdate()


def session(screen, state):
    screen.keypad(True)
    curses.nonl()
    try:
        curses.set_escdelay(25)
    except AttributeError:
        pass
    while True:
        draw(screen, state)
        key = screen.get_wch()
        if key == curses.KEY_RESIZE:
            continue
        if key in (curses.KEY_DOWN, '\x0a') or (not state.searching and key == 'j'):
            # Ctrl-J remains down; Enter arrives as carriage return or KEY_ENTER.
            state.move(1)
        elif key in (curses.KEY_UP, '\x0b') or (not state.searching and key == 'k'):
            state.move(-1)
        elif key == curses.KEY_NPAGE:
            state.move(max(1, screen.getmaxyx()[0] - 5))
        elif key == curses.KEY_PPAGE:
            state.move(-max(1, screen.getmaxyx()[0] - 5))
        elif key == curses.KEY_HOME:
            state.position = 0
        elif key == curses.KEY_END:
            state.position = max(0, len(state.rows()) - 1)
        elif key in ('\r', curses.KEY_ENTER):
            path = state.activate()
            if path:
                state.notice = open_editor(screen, path)
                identity = state.selected()
                skill = state.skills[identity]
                state.previews[identity] = detail(skill, state.lock['sources'][skill['source']],
                                                  state.manager.active(), state.target)
        elif key == curses.KEY_RIGHT and not state.searching:
            state.activate(expand_only=True)
        elif key == curses.KEY_LEFT and not state.searching:
            state.collapse_or_parent()
        elif key == '\x04':
            state.preview_offset += 8
        elif key == '\x15':
            state.preview_offset = max(0, state.preview_offset - 8)
        elif key == curses.KEY_F2:
            state.show_preview = not state.show_preview
        elif state.searching:
            if key == '\x1b':
                state.leave_search()
            elif key in ('\x7f', '\b', curses.KEY_BACKSPACE):
                state.edit_query(state.query[:-1])
            elif isinstance(key, str) and key.isprintable():
                state.edit_query(state.query + key)
        elif key in ('\x1b', 'q', '\x03'):
            return
        elif key == '/':
            state.search()
        elif key == '\t':
            state.switch()
        elif key == 'r':
            state.notice = 'Refreshing locked skills...'
            draw(screen, state)
            state.refresh()


def run(manager, lock, namespace=None, query='', group_by='use-case'):
    if os.environ.get('TERM', '') in ('', 'dumb', 'unknown'):
        raise ValueError('Terminal viewer requires a cursor-capable TERM; use skill list --plain')
    state = BrowserState(manager, lock, namespace, query, group_by)
    if not state.skills:
        print('No skills match this namespace.')
        return
    try:
        curses.wrapper(session, state)
    except KeyboardInterrupt:
        return
    except curses.error as exc:
        raise ValueError('Cannot initialize terminal viewer; check TERM or use skill list --plain') from exc
