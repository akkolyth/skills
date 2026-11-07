import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from skill_manager.viewer import browse, clean, detail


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
            return subprocess.CompletedProcess(command, 0, '0\tcode\ttest/alpha\tignored\n')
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
