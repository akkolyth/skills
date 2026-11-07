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


def collapsed_groups(nodes):
    return {identity for identity, node in nodes.items() if node['children']}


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
        self.collapsed = {mode: collapsed_groups(nodes) for mode, (nodes, _) in trees.items()}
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
            self.notice = 'skill is not installed. press r to refresh before opening it.'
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

    def toggle_all(self):
        if self.searching:
            return
        identity = self.selected()
        nodes, _ = self.trees[self.group_by]
        groups = collapsed_groups(nodes)
        self.collapsed[self.group_by] = groups if groups - self.collapsed[self.group_by] else set()
        visible = {key: index for index, (key, _) in enumerate(self.rows())}
        parents = {child: key for key, node in nodes.items() for child in node['children']}
        while identity is not None and identity not in visible:
            identity = parents.get(identity)
        self.position = visible.get(identity, 0)
        self.preview_offset = 0

    def preview(self):
        identity = self.selected()
        if identity is None:
            return 'no matching skills. esc returns to the tree.'
        nodes, _ = self.trees[self.group_by]
        if self.searching or nodes[identity]['kind'] == 'skill':
            return self.previews[identity]
        node = nodes[identity]
        return '{}\n{} skills\n\nenter or right: expand/collapse\na: expand/collapse all\n/: search all skills\ntab: switch tree view'.format(
            node['label'], node['count'])

    def refresh(self):
        try:
            with self.manager.exclusive():
                lock = self.manager.locked()
                self.manager.refresh(lock)
                data = snapshot(self.manager, lock, self.namespace)
            self._install(data)
            self.lock = lock
            self.notice = 'refreshed {} skills.'.format(len(self.skills))
            return True
        except (Error, OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
            self.notice = 'refresh failed: ' + clean(str(exc))
            return False


def open_editor(screen, path):
    editor = shutil.which('nvim')
    if editor is None:
        return 'nvim is not installed; install it to open skill files.'
    curses.def_prog_mode()
    curses.endwin()
    try:
        result = subprocess.run([editor, '-R', '--', str(path)])
        return 'returned from nvim.' if result.returncode == 0 else 'nvim exited with status {}.'.format(result.returncode)
    except OSError as exc:
        return 'could not open nvim: ' + clean(str(exc))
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


def init_theme(screen):
    """Use an explicit black canvas, with a monochrome fallback."""
    theme = {'text': 0, 'prompt': curses.A_BOLD, 'selected': curses.A_BOLD,
             'border': curses.A_DIM, 'muted': 0}
    try:
        if curses.has_colors():
            curses.start_color()
            gray = 8 if curses.COLORS >= 16 else curses.COLOR_WHITE
            for pair, foreground in ((1, curses.COLOR_WHITE), (2, curses.COLOR_CYAN),
                                     (3, curses.COLOR_YELLOW), (4, gray)):
                curses.init_pair(pair, foreground, curses.COLOR_BLACK)
            theme = {'text': curses.color_pair(1),
                     'prompt': curses.color_pair(2) | curses.A_BOLD,
                     'selected': curses.color_pair(3) | curses.A_BOLD,
                     'border': curses.color_pair(4),
                     'muted': curses.color_pair(1)}
    except curses.error:
        pass
    screen.bkgd(' ', theme['text'])
    return theme


def draw(screen, state):
    height, width = screen.getmaxyx()
    screen.erase()
    theme = getattr(state, 'theme', {'text': 0, 'prompt': curses.A_BOLD,
                                   'selected': curses.A_BOLD, 'border': curses.A_DIM,
                                   'muted': 0})
    if height < 10 or width < 32:
        put(screen, 0, 0, 'skills >', width, theme['prompt'])
        put(screen, 2, 0, 'enlarge terminal to browse.', width, theme['text'])
        screen.noutrefresh()
        curses.doupdate()
        return
    right = width - 2
    content_x, content_width = 2, width - 5
    put(screen, 0, 0, '╭' + '─' * (right - 1) + '╮', width, theme['border'])
    put(screen, height - 1, 0, '╰' + '─' * (right - 1) + '╯', width, theme['border'])
    for y in range(1, height - 1):
        put(screen, y, 0, '│', 1, theme['border'])
        put(screen, y, right, '│', 1, theme['border'])
    mode = 'use case' if state.group_by == 'use-case' else 'provider'
    put(screen, 1, content_x, '{} | tab view | a toggle all | / search | r refresh | q quit'.format(mode),
        content_width, theme['text'])
    prompt = '/ ' + state.query if state.searching else 'skills >'
    put(screen, 2, content_x, prompt, content_width, theme['prompt'])
    put(screen, 3, 1, '─' * (right - 1), right - 1, theme['border'])
    body_top, body_height = 4, height - 8
    list_width, list_height = content_width, body_height
    preview_box = None
    if state.show_preview:
        if width >= 110:
            list_width = content_width // 2
            divider = content_x + list_width
            preview_box = (body_top, divider + 2, body_height, content_width - list_width - 2)
            for y in range(body_top, body_top + body_height):
                put(screen, y, divider, '│', 1, theme['border'])
        elif height >= 20:
            list_height = max(4, body_height // 2)
            preview_box = (body_top + list_height + 1, content_x,
                           body_height - list_height - 1, content_width)
            put(screen, body_top + list_height, 1, '─' * (right - 1), right - 1, theme['border'])
    rows = state.rows()
    selected = state.selected()
    roots = set(state.trees[state.group_by][1]) if not state.searching else set()
    start = max(0, min(state.position - list_height // 2, len(rows) - list_height))
    for offset, (identity, label) in enumerate(rows[start:start + list_height]):
        attribute = theme['text']
        if identity == selected:
            attribute = theme['selected']
        if identity in roots:
            attribute |= curses.A_BOLD
        put(screen, body_top + offset, content_x,
            ('› ' if identity == selected else '  ') + label, list_width, attribute)
    if not rows:
        put(screen, body_top, content_x, 'no matching skills.', list_width, theme['text'])
    if preview_box:
        y, x, count, columns = preview_box
        lines = []
        for line in state.preview().splitlines():
            lines.extend(textwrap.wrap(line.expandtabs(4), max(1, columns - 2),
                                       replace_whitespace=False, drop_whitespace=False) or [''])
        state.preview_offset = max(0, min(state.preview_offset, max(0, len(lines) - count)))
        for index, line in enumerate(lines[state.preview_offset:state.preview_offset + count]):
            put(screen, y + index, x, line, columns, theme['text'])
    put(screen, height - 4, 1, '─' * (right - 1), right - 1, theme['border'])
    put(screen, height - 3, content_x, state.notice, content_width, theme['text'])
    put(screen, height - 2, content_x,
        '{} rows | enter open/fold | arrows/j/k move | ctrl-d/u scroll | f2 preview'.format(len(rows)),
        content_width, theme['text'])
    if state.searching:
        try:
            curses.curs_set(1)
            screen.move(2, min(right - 2, content_x + len(prompt)))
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
    state.theme = init_theme(screen)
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
        elif key == 'a':
            state.toggle_all()
        elif key == 'r':
            state.notice = 'refreshing locked skills...'
            draw(screen, state)
            state.refresh()


def run(manager, lock, namespace=None, query='', group_by='use-case'):
    if os.environ.get('TERM', '') in ('', 'dumb', 'unknown'):
        raise ValueError('terminal viewer requires a cursor-capable TERM; use skill list --plain')
    state = BrowserState(manager, lock, namespace, query, group_by)
    if not state.skills:
        print('no skills match this namespace.')
        return
    try:
        curses.wrapper(session, state)
    except KeyboardInterrupt:
        return
    except curses.error as exc:
        raise ValueError('cannot initialize terminal viewer; check TERM or use skill list --plain') from exc
