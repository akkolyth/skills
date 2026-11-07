import io
from contextlib import nullcontext
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from skill_manager.viewer import browse, clean, detail, render_tree, tree_nodes, visible_tree
from skill_manager.cli import Error


class Terminal(io.StringIO):
    def isatty(self):
        return True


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

    def test_sanitizes_terminal_sequences_and_rows(self):
        self.assertEqual(clean('one\t two\n\x1b[31mred\x1b[0m\x00'), 'one two red')
        self.assertEqual(clean('a\n\x1b]0;unsafe\x07b\x85', multiline=True), 'a\nb')

    def test_preview_status_description_provenance_and_bounded_installed_body(self):
        folder = self.target / 'code-test-alpha'
        folder.mkdir()
        (folder / 'SKILL.md').write_text('Body\x1b[31m\n' + 'x' * 70000)
        active = {'skills': [dict(self.skills[0], commit='b' * 40)]}
        text = detail(self.skills[0], self.source, active, self.target)
        self.assertIn('Update pending', text)
        self.assertLess(text.index('Description'), text.index('Repository:'))
        self.assertIn('Review code carefully.', text)
        self.assertIn('Preview truncated at 64 KiB', text)
        self.assertNotIn('\x1b', text)
        self.assertLess(len(text), 67000)

    def test_browser_filters_rows_and_preserves_safe_preview_paths(self):
        captured = {}
        def run(command, **kwargs):
            import shlex
            captured.update(command=command, **kwargs)
            preview = next(arg.split('=', 1)[1] for arg in command if arg.startswith('--preview='))
            args = shlex.split(preview.replace('{1}', '0'))
            preview_text = Path(args[2]).read_text()
            self.assertIn('Not installed', preview_text)
            self.assertNotIn('\x1b', preview_text)
            return subprocess.CompletedProcess(command, 0, 'enter\n0\tcode\ttest/alpha\tignored\n')
        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()) as output, \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run), \
                patch.dict(os.environ, {'FZF_DEFAULT_OPTS': '--filter=bad'}):
            browse(self.manager, self.lock, 'code', 'review')
            self.assertIn('code-test-alpha', output.getvalue())
        self.assertIn('--query=review', captured['command'])
        self.assertNotIn('FZF_DEFAULT_OPTS', captured['env'])
        self.assertEqual(captured['input'].count('\n'), 1)
        self.assertNotIn('\x1b', captured['input'])

    def test_cancel_is_normal_and_no_match_does_not_launch_fzf(self):
        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()) as output, \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run') as run:
            browse(self.manager, self.lock, 'writing')
            run.assert_not_called()
            self.assertIn('No skills', output.getvalue())
            run.return_value = subprocess.CompletedProcess([], 130, '')
            browse(self.manager, self.lock)

    def test_slash_search_escape_returns_to_navigation_and_preserves_selection(self):
        self.skills.append(dict(self.skills[0], name='beta', id='test/beta',
                                installed_name='code-test-beta'))
        commands = []
        replies = iter(['/\n1\tcode\ttest/beta\n', 'esc\n',
                        '/\n1\tcode\ttest/beta\n', 'enter\n1\tcode\ttest/beta\n'])

        def run(command, **kwargs):
            commands.append((command, kwargs['input']))
            return subprocess.CompletedProcess(command, 0, next(replies))

        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()) as output, \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run):
            browse(self.manager, self.lock)
        self.assertIn('code-test-beta', output.getvalue())
        self.assertIn('--disabled', commands[0][0])
        self.assertIn('change:clear-query,j:down,k:up', commands[0][0][-1])
        self.assertIn('--expect=enter,/,tab,r', commands[0][0])
        self.assertNotIn('--disabled', commands[1][0])
        self.assertIn('--expect=enter,esc', commands[1][0])
        self.assertTrue(commands[1][1].startswith('1\t'))
        self.assertIn('--disabled', commands[2][0])
        self.assertIn('--query=', commands[2][0])

    def test_initial_query_starts_search_and_escape_without_match_returns_to_navigation(self):
        calls = []
        replies = iter([subprocess.CompletedProcess([], 1, 'esc\n'),
                        subprocess.CompletedProcess([], 130, '')])

        def run(command, **kwargs):
            calls.append(command)
            return next(replies)

        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()), \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run):
            browse(self.manager, self.lock, query='unmatched')
        self.assertIn('--query=unmatched', calls[0])
        self.assertNotIn('--disabled', calls[0])
        self.assertIn('--disabled', calls[1])

    def test_tree_keeps_namespace_merges_repository_and_preserves_source_aliases(self):
        self.skills[0]['namespace'] = 'business'
        self.skills.append(dict(self.skills[0], name='beta', source='other', id='other/beta'))
        self.lock['sources']['other'] = dict(self.source)
        output = render_tree(self.manager, self.lock)
        self.assertIn('business (2)', output)
        self.assertEqual(output.count('example/repo'), 1)
        self.assertIn('alpha [test]', output)
        self.assertIn('beta [other]', output)
        self.assertNotIn('code (', output)
        self.assertEqual(render_tree(self.manager, self.lock, 'missing'), '')

    def test_group_enter_collapses_and_search_only_contains_skills(self):
        nodes, roots = tree_nodes(self.skills, self.lock)
        root = roots[0]
        self.assertEqual(len(visible_tree(nodes, roots, {root})), 1)
        calls = []
        replies = iter(['enter\n{}\tbusiness\n'.format(root),
                        '/\n{}\tbusiness\n'.format(root),
                        'enter\n0\tcode\ttest/alpha\n'])

        def run(command, **kwargs):
            calls.append((command, kwargs['input']))
            return subprocess.CompletedProcess(command, 0, next(replies))

        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()) as output, \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run):
            browse(self.manager, self.lock)
        self.assertEqual(calls[0][1].count('\n'), 3)
        self.assertEqual(calls[1][1].count('\n'), 1)
        self.assertIn('▸ code', calls[1][1])
        self.assertEqual(calls[2][1].count('\n'), 1)
        self.assertTrue(calls[2][1].startswith('0\tcode\ttest/alpha'))
        self.assertIn('code-test-alpha', output.getvalue())

    def test_provider_groups_multiple_repositories_and_keeps_use_cases(self):
        self.source['repo'] = 'https://github.com/anthropics/skills.git'
        self.lock['sources']['other'] = dict(self.source, repo='https://github.com/anthropics/knowledge-work-plugins.git')
        self.skills.append(dict(self.skills[0], name='beta', source='other', id='other/beta',
                                namespace='writing', installed_name='writing-other-beta'))
        nodes, roots = tree_nodes(self.skills, self.lock, 'provider')
        self.assertEqual(len(roots), 1)
        self.assertEqual(nodes[roots[0]]['kind'], 'provider')
        self.assertEqual(nodes[roots[0]]['label'], 'anthropics')
        self.assertEqual(nodes[roots[0]]['count'], 2)
        self.assertEqual(len(nodes[roots[0]]['children']), 2)
        output = render_tree(self.manager, self.lock, group_by='provider')
        self.assertIn('anthropics/skills', output)
        self.assertIn('anthropics/knowledge-work-plugins', output)
        self.assertIn('writing (1)', output)
        filtered = render_tree(self.manager, self.lock, 'writing', 'provider')
        self.assertIn('beta [other]', filtered)
        self.assertNotIn('alpha [test]', filtered)
        self.assertNotIn('anthropics/skills', filtered)

    def test_tab_switches_modes_and_retains_collapsed_branches_after_search(self):
        calls = []
        replies = iter([(0, 'enter\n1\tcode\n'), (0, 'tab\n1\tcode\n'),
                        (0, 'tab\n1\texample\n'), (0, '/\n1\tcode\n'),
                        (1, 'esc\n'), (130, '')])

        def run(command, **kwargs):
            calls.append((command, kwargs['input']))
            code, output = next(replies)
            return subprocess.CompletedProcess(command, code, output)

        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()), \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run):
            browse(self.manager, self.lock)
        self.assertIn('Use case | Tab provider', ' '.join(calls[0][0]))
        self.assertIn('Provider | Tab use case', ' '.join(calls[2][0]))
        self.assertEqual(calls[2][1].count('\n'), 4)
        self.assertEqual(calls[3][1].count('\n'), 1)
        self.assertIn('▸ code', calls[3][1])
        self.assertEqual(calls[4][1].count('\n'), 1)
        self.assertTrue(calls[4][1].startswith('0\tcode\ttest/alpha'))
        self.assertIn('▸ code', calls[5][1])

    def test_provider_mode_can_be_selected_initially(self):
        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()), \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run',
                      return_value=subprocess.CompletedProcess([], 130, '')) as run:
            browse(self.manager, self.lock, group_by='provider')
        self.assertIn('Provider | Tab use case', ' '.join(run.call_args.args[0]))
        self.assertIn('▾ example (1)', run.call_args.kwargs['input'])

    def test_refresh_reloads_catalog_and_preserves_mode_and_namespace_filter(self):
        beta = dict(self.skills[0], name='beta', installed_name='code-test-beta', id='test/beta')
        writing = dict(self.skills[0], name='gamma', namespace='writing', id='test/gamma')
        self.manager.locked = Mock(return_value=self.lock)
        self.manager.exclusive = Mock(side_effect=nullcontext)
        self.manager.refresh = Mock(side_effect=lambda lock: self.skills.extend([beta, writing]))
        calls = []
        replies = iter([(0, 'r\n1\texample\n'), (130, '')])

        def run(command, **kwargs):
            calls.append((command, kwargs['input']))
            code, output = next(replies)
            return subprocess.CompletedProcess(command, code, output)

        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()) as output, \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run):
            browse(self.manager, self.lock, namespace='code', group_by='provider')
        self.manager.refresh.assert_called_once_with(self.lock)
        self.manager.exclusive.assert_called_once()
        self.assertIn('Refreshing locked skills...', output.getvalue())
        self.assertIn('Provider | Tab use case', ' '.join(calls[1][0]))
        self.assertIn('beta [test]', calls[1][1])
        self.assertNotIn('gamma', calls[1][1])
        self.assertIn('Refreshed 2 skills.', ' '.join(calls[1][0]))

    def test_failed_refresh_keeps_snapshot_and_browser_open(self):
        self.manager.locked = Mock(return_value=self.lock)
        self.manager.exclusive = Mock(side_effect=nullcontext)
        self.manager.refresh = Mock(side_effect=Error('download failed'))
        calls = []
        replies = iter([(0, 'r\n1\tcode\n'), (130, '')])

        def run(command, **kwargs):
            calls.append((command, kwargs['input']))
            code, output = next(replies)
            return subprocess.CompletedProcess(command, code, output)

        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()), \
                patch('sys.stderr', io.StringIO()) as errors, \
                patch('skill_manager.viewer.shutil.which', return_value='/usr/bin/fzf'), \
                patch('skill_manager.viewer.subprocess.run', side_effect=run):
            browse(self.manager, self.lock)
        self.assertEqual(calls[0][1], calls[1][1])
        self.assertIn('Refresh failed: download failed', errors.getvalue())
        self.assertIn('Refresh failed: download failed', ' '.join(calls[1][0]))

    def test_missing_fzf_and_nonterminal_are_actionable(self):
        with patch('sys.stdin', io.StringIO()), self.assertRaisesRegex(ValueError, '--plain'):
            browse(self.manager, self.lock)
        with patch('sys.stdin', Terminal()), patch('sys.stdout', Terminal()), \
                patch('skill_manager.viewer.shutil.which', return_value=None), \
                self.assertRaisesRegex(ValueError, 'Install fzf'):
            browse(self.manager, self.lock)

    @unittest.skipUnless(shutil.which('fzf'), 'fzf not installed')
    def test_real_fzf_searches_namespaces_and_hides_index(self):
        result = subprocess.run(['fzf', '--delimiter=\t', '--with-nth=2..', '--filter=code'],
                                input='0\tcode\ttest/alpha\tReview things\n1\twriting\ttest/beta\tEdit prose\n',
                                text=True, stdout=subprocess.PIPE,
                                env=dict(os.environ, FZF_DEFAULT_OPTS=''))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.split('\t', 1)[0], '0')
        self.assertNotIn('beta', result.stdout)


if __name__ == '__main__':
    unittest.main()
