import curses
import io
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from skill_manager.viewer import browse, clean, detail, render_tree, tree_nodes, visible_tree
from skill_manager.interactive import BrowserState, collapsed_groups, draw, fuzzy_score, init_theme, open_editor, run, session
from skill_manager.cli import Error


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="viewer path ' ")
        self.addCleanup(self.temp.cleanup)
        self.target = Path(self.temp.name)
        self.skills = [{'name': 'alpha', 'installed_name': 'code-test-alpha',
                        'source': 'test', 'namespace': 'code', 'id': 'test/alpha',
                        'description': 'Review code carefully.\nSecond line.\x1b[31m',
                        'path': 'skills/alpha/SKILL.md'}]
        self.source = {'repo': 'example/repo', 'commit': 'a' * 40}
        self.manager = SimpleNamespace(target=self.target,
                                       selected=lambda lock: self.skills, active=lambda: None)
        self.lock = {'sources': {'test': self.source}}

    def state(self, **kwargs):
        return BrowserState(self.manager, self.lock, **kwargs)

    def install(self):
        path = self.target / 'code-test-alpha/SKILL.md'
        path.parent.mkdir(parents=True)
        path.write_text('Original skill')
        self.manager.active = lambda: {'skills': [dict(self.skills[0], commit='a' * 40)]}
        return path

    def test_sanitizes_terminal_sequences_and_rows(self):
        self.assertEqual(clean('one\t two\n\x1b[31mred\x1b[0m\x00'), 'one two red')
        self.assertEqual(clean('a\n\x1b]0;unsafe\x07b\x85', multiline=True), 'a\nb')

    def test_preview_status_description_provenance_and_bounded_installed_body(self):
        folder = self.target / 'code-test-alpha'
        folder.mkdir()
        (folder / 'SKILL.md').write_text('Body\x1b[31m\n' + 'x' * 70000)
        active = {'skills': [dict(self.skills[0], commit='b' * 40)]}
        text = detail(self.skills[0], self.source, active, self.target)
        self.assertIn('update pending', text)
        self.assertLess(text.index('description'), text.index('repository:'))
        self.assertIn('Review code carefully.', text)
        self.assertIn('preview truncated at 64 kib', text)
        self.assertNotIn('\x1b', text)
        self.assertLess(len(text), 67000)

    def test_tree_keeps_namespace_merges_repository_and_preserves_source_aliases(self):
        self.skills[0]['namespace'] = 'business'
        self.skills.append(dict(self.skills[0], name='beta', source='other', id='other/beta'))
        self.lock['sources']['other'] = dict(self.source)
        output = render_tree(self.manager, self.lock)
        self.assertIn('business (2)', output)
        self.assertEqual(output.count('example/repo'), 1)
        self.assertIn('alpha [test]', output)
        self.assertIn('beta [other]', output)
        self.assertEqual(render_tree(self.manager, self.lock, 'missing'), '')

    def test_provider_groups_multiple_repositories_and_keeps_use_cases(self):
        self.source['repo'] = 'https://github.com/anthropics/skills.git'
        self.lock['sources']['other'] = dict(self.source, repo='https://github.com/anthropics/knowledge-work-plugins.git')
        self.skills.append(dict(self.skills[0], name='beta', source='other', id='other/beta',
                                namespace='writing', installed_name='writing-other-beta'))
        nodes, roots = tree_nodes(self.skills, self.lock, 'provider')
        self.assertEqual(len(roots), 1)
        self.assertEqual(nodes[roots[0]]['label'], 'anthropics')
        self.assertEqual(len(nodes[roots[0]]['children']), 2)
        output = render_tree(self.manager, self.lock, 'writing', 'provider')
        self.assertIn('beta [other]', output)
        self.assertNotIn('alpha [test]', output)

    def test_initial_tree_shows_only_roots_and_expands_one_level_at_a_time(self):
        for mode in ('use-case', 'provider'):
            with self.subTest(mode=mode):
                state = self.state(group_by=mode)
                nodes, roots = state.trees[mode]
                self.assertEqual([key for key, _ in state.rows()], roots)
                self.assertEqual(state.collapsed[mode], collapsed_groups(nodes))
                while nodes[state.selected()]['kind'] != 'skill':
                    selected = state.selected()
                    state.activate(expand_only=True)
                    self.assertEqual(state.selected(), selected)
                    state.move(1)
                self.assertEqual(state.selected(), 0)
                self.assertEqual(len(visible_tree(nodes, roots, {roots[0]})), 1)

    def test_toggle_all_expands_and_collapses_preserving_visible_selection_or_ancestor(self):
        self.skills.append(dict(self.skills[0], name='beta', namespace='writing', id='test/beta'))
        for mode in ('use-case', 'provider'):
            with self.subTest(mode=mode):
                state = self.state(group_by=mode)
                nodes, roots = state.trees[mode]
                root = state.selected()
                state.toggle_all()
                self.assertEqual(state.selected(), root)
                self.assertEqual(len(state.rows()), len(nodes))
                state.position = next(index for index, row in enumerate(state.rows()) if row[0] == 0)
                parents = {child: key for key, node in nodes.items() for child in node['children']}
                ancestor = 0
                while ancestor in parents:
                    ancestor = parents[ancestor]
                state.toggle_all()
                self.assertEqual([key for key, _ in state.rows()], roots)
                self.assertEqual(state.selected(), ancestor)

    def test_toggle_all_collapses_partially_expanded_tree_and_search_a_is_literal(self):
        state = self.state()
        state.activate()
        self.assertGreater(len(state.rows()), 1)
        state.toggle_all()
        self.assertEqual(len(state.rows()), 1)
        state.search()
        state.edit_query('a')
        before = {key: set(value) for key, value in state.collapsed.items()}
        state.toggle_all()
        self.assertEqual(state.query, 'a')
        self.assertEqual(state.collapsed, before)

    def test_modes_keep_independent_collapse_and_cursor_states(self):
        state = self.state()
        state.move(1)
        state.activate()
        original = state.selected()
        expanded = set(state.collapsed['use-case'])
        state.switch()
        state.move(2)
        state.switch()
        self.assertEqual(state.selected(), original)
        self.assertEqual(state.collapsed['use-case'], expanded)

    def test_fuzzy_search_matches_metadata_and_escape_restores_tree(self):
        state = self.state()
        original = state.rows()
        state.search()
        state.edit_query('RVW')
        self.assertEqual(state.rows()[0][0], 0)
        state.edit_query('example/repo')
        self.assertEqual(state.rows()[0][0], 0)
        state.edit_query('code-test-alpha')
        self.assertEqual(state.rows()[0][0], 0)
        state.edit_query('not-found')
        self.assertEqual(state.rows(), [])
        state.leave_search()
        self.assertEqual(state.rows(), original)
        self.assertLess(fuzzy_score('ab', 'ab'), fuzzy_score('ab', 'a----b'))
        self.assertIsNone(fuzzy_score('z', 'alpha'))

    def test_skill_selection_opens_installed_file_without_exiting_state(self):
        path = self.install()
        state = self.state(query='alpha')
        self.assertEqual(state.activate(), path)
        self.assertEqual(state.selected(), 0)
        path.unlink()
        self.assertIsNone(state.activate())
        self.assertIn('not installed', state.notice)

    def test_editor_suspends_only_for_nvim_and_restores_screen_even_on_failure(self):
        screen = Mock()
        path = self.install()
        with patch('skill_manager.interactive.shutil.which', return_value='/usr/bin/nvim'), \
                patch('skill_manager.interactive.subprocess.run',
                      return_value=subprocess.CompletedProcess([], 0)) as run, \
                patch('skill_manager.interactive.curses.def_prog_mode') as save, \
                patch('skill_manager.interactive.curses.endwin') as end, \
                patch('skill_manager.interactive.curses.reset_prog_mode') as restore, \
                patch('skill_manager.interactive.curses.curs_set'):
            self.assertEqual(open_editor(screen, path), 'returned from nvim.')
            run.assert_called_once_with(['/usr/bin/nvim', '-R', '--', str(path)])
            save.assert_called_once()
            end.assert_called_once()
            restore.assert_called_once()
            screen.touchwin.assert_called_once()
            run.side_effect = OSError('failure')
            self.assertIn('could not open', open_editor(screen, path))
            self.assertEqual(restore.call_count, 2)

    def test_missing_editor_leaves_ui_active(self):
        with patch('skill_manager.interactive.shutil.which', return_value=None), \
                patch('skill_manager.interactive.curses.endwin') as end:
            self.assertIn('nvim is not installed', open_editor(Mock(), Path('missing')))
            end.assert_not_called()

    def test_refresh_reloads_catalog_keeps_mode_filter_and_hides_new_leaves(self):
        state = self.state(namespace='code', group_by='provider')
        beta = dict(self.skills[0], name='beta', installed_name='code-test-beta', id='test/beta')
        writing = dict(self.skills[0], name='gamma', namespace='writing', id='test/gamma')
        self.manager.locked = Mock(return_value=self.lock)
        self.manager.exclusive = Mock(side_effect=nullcontext)
        self.manager.refresh = Mock(side_effect=lambda lock: self.skills.extend([beta, writing]))
        self.assertTrue(state.refresh())
        self.assertEqual(state.group_by, 'provider')
        self.assertEqual(len(state.skills), 2)
        self.assertNotIn('gamma', ' '.join(label for _, label in state.rows()))
        self.assertEqual([key for key, _ in state.rows()], state.trees['provider'][1])
        self.manager.refresh.assert_called_once_with(self.lock)

    def test_failed_refresh_retains_previous_snapshot(self):
        state = self.state()
        previous = state.rows()
        self.manager.locked = Mock(return_value=self.lock)
        self.manager.exclusive = Mock(side_effect=nullcontext)
        self.manager.refresh = Mock(side_effect=Error('download failed'))
        self.assertFalse(state.refresh())
        self.assertEqual(state.rows(), previous)
        self.assertIn('download failed', state.notice)

    def test_navigation_and_search_use_one_session_without_subprocesses(self):
        state = self.state()
        screen = Mock()
        screen.get_wch.side_effect = ['a', '\t', '\r', '/', 'a', '\x1b', 'q']
        with patch('skill_manager.interactive.draw'), \
                patch('skill_manager.interactive.curses.nonl'), \
                patch('skill_manager.interactive.curses.set_escdelay'), \
                patch('skill_manager.interactive.subprocess.run') as run, \
                patch('skill_manager.interactive.curses.endwin') as end:
            session(screen, state)
        run.assert_not_called()
        end.assert_not_called()
        self.assertFalse(state.searching)

    def test_small_terminal_drawing_does_not_fail_or_clear_physical_screen(self):
        screen = Mock()
        screen.getmaxyx.return_value = (3, 12)
        with patch('skill_manager.interactive.curses.doupdate'):
            draw(screen, self.state())
        screen.clear.assert_not_called()
        screen.noutrefresh.assert_called_once()

    def test_dark_theme_uses_black_background_on_eight_color_terminals(self):
        screen = Mock()
        with patch('skill_manager.interactive.curses.has_colors', return_value=True), \
                patch('skill_manager.interactive.curses.start_color'), \
                patch('skill_manager.interactive.curses.COLORS', 8, create=True), \
                patch('skill_manager.interactive.curses.init_pair') as initialize, \
                patch('skill_manager.interactive.curses.color_pair', side_effect=lambda number: number << 8):
            theme = init_theme(screen)
        self.assertEqual(initialize.call_count, 4)
        self.assertTrue(all(call.args[2] == curses.COLOR_BLACK for call in initialize.call_args_list))
        screen.bkgd.assert_called_once_with(' ', theme['text'])
        self.assertFalse(theme['selected'] & curses.A_REVERSE)
        self.assertFalse(theme['text'] & curses.A_DIM)
        self.assertEqual(theme['muted'], theme['text'])

    def test_unselected_groups_and_help_use_normal_visible_text(self):
        screen = Mock()
        screen.getmaxyx.return_value = (30, 110)
        state = self.state()
        state.activate()
        state.theme = {'text': 256, 'prompt': 512, 'selected': 768,
                       'border': 1024, 'muted': curses.A_DIM}
        with patch('skill_manager.interactive.put') as write, \
                patch('skill_manager.interactive.curses.curs_set'), \
                patch('skill_manager.interactive.curses.doupdate'):
            draw(screen, state)
        group = next(call for call in write.call_args_list if 'example/repo' in call.args[3])
        self.assertEqual(group.args[5], state.theme['text'])
        header = next(call for call in write.call_args_list if 'tab view' in call.args[3])
        self.assertEqual(header.args[5], state.theme['text'])
        footer = next(call for call in write.call_args_list if 'arrows/j/k' in call.args[3])
        self.assertEqual(footer.args[5], state.theme['text'])

    def test_theme_falls_back_without_color_support(self):
        screen = Mock()
        with patch('skill_manager.interactive.curses.has_colors', return_value=False), \
                patch('skill_manager.interactive.curses.init_pair') as initialize:
            theme = init_theme(screen)
        initialize.assert_not_called()
        screen.bkgd.assert_called_once_with(' ', 0)
        self.assertEqual(theme['prompt'], curses.A_BOLD)

    def test_nonterminal_is_actionable(self):
        with patch('sys.stdin', io.StringIO()), self.assertRaisesRegex(ValueError, '--plain'):
            browse(self.manager, self.lock)

    def test_unsupported_terminal_fails_before_entering_screen(self):
        with patch.dict('os.environ', {'TERM': 'dumb'}), \
                patch('skill_manager.interactive.curses.wrapper') as wrapper, \
                self.assertRaisesRegex(ValueError, '--plain'):
            run(self.manager, self.lock)
        wrapper.assert_not_called()


if __name__ == '__main__':
    unittest.main()
