import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unittest

import test_manager

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from skill_manager import runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_manager.ReconciliationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture

    def configure(self, **config):
        self.f.config['sources']['test']['runtime'] = config
        self.f.save()

    def test_runtime_preparation_paths_environment_git_revision_and_catalog(self):
        f = self.f
        skill = f.upstream / 'skills/alpha/SKILL.md'
        skill.write_text(skill.read_text() + '\nRun ~/.example/bin/tool.\n')
        (f.upstream / 'shared.md').write_text('Use ~/.example/bin/tool.')
        f.commit()
        program = 'import os,pathlib; pathlib.Path("built").write_text(os.environ["MANAGED_ROOT"])'
        self.configure(prepare=[[sys.executable, '-c', program]], git=True,
                       env={'MANAGED_ROOT': '{runtime}', 'PATH': '{runtime}/bin:{PATH}'}, paths=['~/.example'])
        lock = f.manager.update()
        self.assertEqual(f.manager.plan(lock)['runtimes']['add'], ['test'])
        f.manager.refresh(lock)
        info = f.manager.active()['runtimes']['test']
        root = Path(info['path'])
        self.assertEqual((root / 'built').read_text(), str(root))
        self.assertEqual(test_manager.git(root, 'rev-parse', 'HEAD'), lock['sources']['test']['commit'])
        self.assertIn(str(root / 'bin/tool'), (root / 'shared.md').read_text())
        installed = (f.manager.target / 'code-test-alpha/SKILL.md').read_text()
        self.assertIn(str(root / 'bin/tool'), installed)
        self.assertIn('runtime test -- COMMAND', installed)
        catalog = json.loads((f.manager.target / 'catalog.json').read_text())
        self.assertEqual(catalog[0]['runtime']['path'], str(root))
        self.assertEqual(f.manager.plan(lock)['runtimes'], {'add': [], 'remove': [], 'change': []})
        self.assertEqual(f.manager.plan(lock)['change'], [])
        env = runtime.environment(f.config['sources']['test']['runtime'], root, f.project)
        self.assertEqual(env['PATH'], str(root / 'bin') + ':' + os.environ['PATH'])

    def test_failed_prepare_preserves_active_generation_and_cleans_stage(self):
        f = self.f
        f.activate()
        previous = os.readlink(f.manager.target)
        self.configure(prepare=[[sys.executable, '-c', 'raise SystemExit(42)']])
        lock = f.manager.update()
        with self.assertRaisesRegex(ValueError, 'exit 42'):
            f.manager.refresh(lock)
        self.assertEqual(os.readlink(f.manager.target), previous)
        self.assertEqual(len(list((f.manager.state / 'generations').iterdir())), 1)

    def test_removing_runtime_deactivates_shared_tools_without_removing_skill(self):
        f = self.f
        self.configure()
        f.activate()
        del f.config['sources']['test']['runtime']
        f.save()
        lock = f.manager.update()
        self.assertEqual(f.manager.plan(lock)['runtimes']['remove'], ['test'])
        f.manager.refresh(lock)
        self.assertFalse((f.manager.target / '.runtimes').exists())
        self.assertTrue((f.manager.target / 'code-test-alpha/SKILL.md').exists())
        self.assertEqual(f.manager.active()['runtimes'], {})

    def test_unselected_runtime_never_runs_prepare(self):
        f = self.f
        self.configure(prepare=[[sys.executable, '-c', 'raise SystemExit(42)']])
        f.config['namespaces'] = {}
        f.save()
        f.activate()
        self.assertEqual(f.manager.active()['runtimes'], {})

    def test_safe_runtime_symlinks_preserved_and_escaping_link_rejected(self):
        f = self.f
        (f.upstream / 'shared').write_text('runtime resource')
        (f.upstream / 'alias').symlink_to('shared')
        f.commit()
        self.configure()
        f.activate()
        root = Path(f.manager.active()['runtimes']['test']['path'])
        self.assertTrue((root / 'alias').is_symlink())
        self.assertEqual((root / 'alias').read_text(), 'runtime resource')
        previous = os.readlink(f.manager.target)
        (f.upstream / 'escape').symlink_to('../../outside')
        f.commit()
        lock = f.manager.update()
        with self.assertRaisesRegex(ValueError, 'escapes'):
            f.manager.refresh(lock)
        self.assertEqual(os.readlink(f.manager.target), previous)

    def test_generated_skill_selected_and_source_resources_available(self):
        f = self.f
        program = ('from pathlib import Path; p=Path("generated/alpha"); p.mkdir(parents=True); '
                   'p.joinpath("SKILL.md").write_text(' + repr(
                       '---\nname: generated-alpha\ndescription: Generated skill.\n---\nNative host instructions.\n') + ')')
        self.configure(prepare=[[sys.executable, '-c', program]], skill_path='generated/{name}')
        f.activate()
        installed = (f.manager.target / 'code-test-alpha/SKILL.md').read_text()
        self.assertIn('name: code-test-alpha', installed)
        self.assertIn('Native host instructions.', installed)
        root = Path(f.manager.active()['runtimes']['test']['path'])
        self.assertTrue((root / 'skills/alpha/references/guide.md').exists())
        self.assertEqual((f.manager.target / 'code-test-alpha/references/guide.md').read_text(),
                         'Useful reference')

    def test_runtime_validation_rejects_shell_strings_and_unsafe_templates(self):
        for config in ({'prepare': ['echo unsafe']}, {'skill_path': '../outside'},
                       {'env': {'BAD-NAME': 'x'}}, {'timeout': 0}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                runtime.validate(config)

    def test_runtime_cli_uses_configured_environment_and_keeps_project_working_directory(self):
        f = self.f
        self.configure(env={'MANAGED_ROOT': '{runtime}', 'PATH': '{runtime}/bin:{PATH}'})
        f.activate()
        context = (f.manager.target / 'code-test-alpha/SKILL.md').read_text()
        launcher = shlex.split(re.search(r'using `([^`]+)`', context).group(1))[:-1]
        program = ('import os,json,pathlib; pathlib.Path("result.json").write_text('
                   'json.dumps({"cwd":os.getcwd(),"root":os.environ["MANAGED_ROOT"],'
                   '"path":os.environ["PATH"]}))')
        result = subprocess.run(launcher + [sys.executable, '-c', program],
                                cwd=f.project, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((f.project / 'result.json').read_text())
        root = f.manager.active()['runtimes']['test']['path']
        self.assertEqual(data['cwd'], str(f.project))
        self.assertEqual(data['root'], root)
        self.assertTrue(data['path'].startswith(root + '/bin:'))

    def test_refresh_keeps_runtime_pinned_after_upstream_changes(self):
        f = self.f
        (f.upstream / 'shared').write_text('locked')
        f.commit()
        self.configure(git=True)
        lock = f.activate()
        (f.upstream / 'shared').write_text('new upstream content')
        f.commit()
        f.manager.refresh(lock)
        root = Path(f.manager.active()['runtimes']['test']['path'])
        self.assertEqual((root / 'shared').read_text(), 'locked')
        self.assertEqual(test_manager.git(root, 'rev-parse', 'HEAD'), lock['sources']['test']['commit'])

    def test_identical_runtime_reused_and_changed_config_prepared_again(self):
        f = self.f
        marker = f.project / 'preparations.txt'
        program = 'from pathlib import Path; p=Path({}); p.write_text(p.read_text()+"x" if p.exists() else "x")'.format(repr(str(marker)))
        self.configure(prepare=[[sys.executable, '-c', program]])
        lock = f.activate()
        original = Path(f.manager.active()['runtimes']['test']['path'])
        f.manager.refresh(lock)
        self.assertEqual(marker.read_text(), 'x')
        self.assertEqual(Path(f.manager.active()['runtimes']['test']['path']), original)
        self.assertTrue((f.manager.target / '.runtimes/test').is_symlink())
        self.assertEqual((f.manager.target / '.runtimes/test').resolve(), original)
        f.config['sources']['test']['runtime']['env'] = {'PREPARE_VARIANT': 'second'}
        f.save()
        lock = f.manager.update()
        self.assertEqual(f.manager.plan(lock)['runtimes']['change'], ['test'])
        f.manager.refresh(lock)
        self.assertEqual(marker.read_text(), 'xx')
        self.assertNotEqual(Path(f.manager.active()['runtimes']['test']['path']), original)

    def test_runtime_reuse_rejects_foreign_location(self):
        f = self.f
        spec = {'commit': 'a' * 40, 'config': {}}
        self.assertIsNone(runtime.reusable_path({'path': str(f.upstream), 'spec': spec},
                                              spec, f.project / '.state/generations', 'test'))

    def test_explicit_rebuild_restores_deleted_runtime_files(self):
        f = self.f
        self.configure(prepare=[[sys.executable, '-c', 'from pathlib import Path; Path("built").write_text("ready")']])
        lock = f.activate()
        original = Path(f.manager.active()['runtimes']['test']['path'])
        (original / 'built').unlink()
        f.manager.refresh(lock, rebuild_runtimes=True)
        current = Path(f.manager.active()['runtimes']['test']['path'])
        self.assertNotEqual(current, original)
        self.assertEqual((current / 'built').read_text(), 'ready')


if __name__ == '__main__':
    unittest.main()
