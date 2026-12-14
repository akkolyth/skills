import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from skill_manager.cli import Error, Manager, metadata


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.DEVNULL).decode().strip()


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.upstream = self.root / 'upstream'
        self.upstream.mkdir()
        git(self.upstream, 'init', '-b', 'main')
        git(self.upstream, 'config', 'user.email', 'test@example.invalid')
        git(self.upstream, 'config', 'user.name', 'Test')
        self.skill('alpha')
        (self.upstream / 'LICENSE').write_text('Example license')
        self.commit()
        self.project = self.root / 'project'
        self.project.mkdir()
        self.manifest = self.project / 'skills.json'
        self.config = {'version': 1, 'target': '.agents/skills', 'sources': {
            'test': {'repo': str(self.upstream), 'ref': 'main', 'discover': 'skills/*/SKILL.md'}},
            'namespaces': {'code': ['test/*']}}
        self.save()

    def save(self):
        self.manifest.write_text(json.dumps(self.config))
        self.manager = Manager(self.manifest)

    def skill(self, name, text=None):
        folder = self.upstream / 'skills' / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(text or '---\nname: {}\ndescription: Useful skill.\n---\nBody\n'.format(name))
        (folder / 'references').mkdir(exist_ok=True)
        (folder / 'references' / 'guide.md').write_text('Useful reference')

    def commit(self):
        git(self.upstream, 'add', '.')
        git(self.upstream, 'commit', '-m', 'fixture')

    def activate(self):
        lock = self.manager.update()
        self.manager.refresh(lock)
        return lock

    def test_install_preserves_resources_license_and_renames_header(self):
        self.activate()
        target = self.manager.target
        self.assertTrue(target.is_symlink())
        folder = target / 'code-test-alpha'
        self.assertEqual(metadata((folder / 'SKILL.md').read_text())['name'], 'code-test-alpha')
        self.assertEqual((folder / 'LICENSE').read_text(), 'Example license')
        self.assertEqual((folder / 'references/guide.md').read_text(), 'Useful reference')
        self.assertEqual(json.loads((target / 'catalog.json').read_text())[0]['id'], 'test/alpha')

    def test_refresh_is_pinned_update_discovers_new_skill(self):
        lock = self.activate()
        self.skill('beta')
        self.commit()
        self.manager.refresh(lock)
        self.assertFalse((self.manager.target / 'code-test-beta').exists())
        new_lock = self.manager.update()
        self.assertEqual(self.manager.plan(new_lock)['add'], ['code-test-beta'])
        self.manager.refresh(new_lock)
        self.assertTrue((self.manager.target / 'code-test-beta').exists())
        self.assertEqual(self.manager.plan(new_lock), {'add': [], 'remove': [], 'change': []})

    def test_cold_refresh_fetches_only_locked_revision(self):
        self.skill('beta')
        self.commit()
        lock = self.manager.update()
        repo = self.manager.repository(self.config['sources']['test'])
        self.assertEqual(git(repo, 'rev-list', '--count', lock['sources']['test']['commit']), '1')
        import shutil
        shutil.rmtree(self.manager.cache)
        self.manager.refresh(lock)
        repo = self.manager.repository(self.config['sources']['test'])
        self.assertEqual(git(repo, 'rev-list', '--count', lock['sources']['test']['commit']), '1')
        self.assertTrue((self.manager.target / 'code-test-beta/SKILL.md').exists())

    def test_namespaced_sibling_links_resolve_without_rewriting_ancestor_links(self):
        self.skill('beta')
        path = self.upstream / 'skills/alpha/SKILL.md'
        path.write_text(path.read_text() + '\nRead [beta](../beta/SKILL.md).\nKeep ../../beta/file.md.\n')
        self.commit()
        self.activate()
        folder = self.manager.target / 'code-test-alpha'
        text = (folder / 'SKILL.md').read_text()
        self.assertIn('../code-test-beta/SKILL.md', text)
        self.assertTrue((folder / '../code-test-beta/SKILL.md').is_file())
        self.assertIn('../../beta/file.md', text)

    def test_new_unclassified_skills_use_fallback_without_duplicating_explicit_matches(self):
        self.config['namespaces'] = {'code': ['test/alpha']}
        self.config['fallbacks'] = {'test': 'general'}
        self.save()
        self.activate()
        self.skill('beta')
        self.commit()
        lock = self.manager.update()
        selected = {s['id']: s['namespace'] for s in self.manager.selected(lock)}
        self.assertEqual(selected, {'test/alpha': 'code', 'test/beta': 'general'})
        self.assertEqual(len(self.manager.selected(lock)), 2)
        self.manager.refresh(lock)
        self.assertTrue((self.manager.target / 'general-test-beta/SKILL.md').exists())

    def test_namespace_shortcut_renames_installation_and_filters_by_either_name(self):
        self.skill('beta')
        path = self.upstream / 'skills/alpha/SKILL.md'
        path.write_text(path.read_text() + '\nRead ../general-test-beta/SKILL.md and ../beta/SKILL.md.\n')
        self.commit()
        self.config['namespaces'] = {'code': ['test/alpha']}
        self.config['fallbacks'] = {'test': 'general'}
        self.save()
        self.activate()
        self.config['namespace_shortcuts'] = {'general': 'ge'}
        self.save()
        lock = self.manager.update()
        plan = self.manager.refresh(lock)
        self.assertEqual(plan['remove'], ['general-test-beta'])
        self.assertEqual(plan['add'], ['ge-test-beta'])

        target = self.manager.target
        self.assertEqual(metadata((target / 'ge-test-beta/SKILL.md').read_text())['name'], 'ge-test-beta')
        self.assertIn('Read ../ge-test-beta/SKILL.md and ../ge-test-beta/SKILL.md.',
                      (target / 'code-test-alpha/SKILL.md').read_text())
        beta = next(item for item in self.manager.selected(lock) if item['name'] == 'beta')
        self.assertEqual((beta['namespace'], beta['id']), ('general', 'test/beta'))

        cli = [sys.executable, str(Path(__file__).resolve().parents[1] / 'skill'),
               '--manifest', str(self.manifest)]
        for command in (['list', '--plain'], ['tree']):
            full = subprocess.check_output(cli + command + ['--namespace', 'general'], text=True)
            short = subprocess.check_output(cli + command + ['-n', 'ge'], text=True)
            self.assertEqual(short, full)
            self.assertIn('beta', short)
            self.assertNotIn('alpha', short)

    def test_namespace_shortcuts_reject_unknown_names_and_collisions(self):
        self.config['namespaces']['review'] = ['test/*']
        for shortcuts, error in (
            ({'missing': 'mi'}, 'Unknown namespace'),
            ({'code': 'review'}, 'shortcut collision'),
            ({'code': 'co', 'review': 'co'}, 'shortcut collision'),
        ):
            with self.subTest(shortcuts=shortcuts), self.assertRaisesRegex(Error, error):
                self.config['namespace_shortcuts'] = shortcuts
                self.save()

    def test_reclassification_removes_old_names_and_preserves_cross_namespace_links(self):
        self.skill('beta')
        path = self.upstream / 'skills/alpha/SKILL.md'
        path.write_text(path.read_text() + '\nRead ../beta/SKILL.md.\n')
        self.commit()
        self.activate()
        self.config['namespaces'] = {'code': ['test/alpha'], 'review': ['test/beta']}
        self.save()
        lock = self.manager.update()
        self.assertIn('code-test-beta', self.manager.plan(lock)['remove'])
        self.manager.refresh(lock)
        self.assertFalse((self.manager.target / 'code-test-beta').exists())
        self.assertIn('../review-test-beta/SKILL.md',
                      (self.manager.target / 'code-test-alpha/SKILL.md').read_text())
        self.assertTrue((self.manager.target / 'review-test-beta/SKILL.md').is_file())

    def test_empty_desired_state_removes_all(self):
        self.activate()
        self.config['namespaces'] = {}
        self.save()
        lock = self.manager.update()
        self.assertEqual(self.manager.plan(lock)['remove'], ['code-test-alpha'])
        self.manager.refresh(lock)
        self.assertFalse((self.manager.target / 'code-test-alpha').exists())

    def test_failure_leaves_active_generation_unchanged(self):
        lock = self.activate()
        previous = os.readlink(self.manager.target)
        with patch('skill_manager.cli.rename_skill', side_effect=Error('simulated failure')):
            with self.assertRaises(Error):
                self.manager.refresh(lock)
        self.assertEqual(os.readlink(self.manager.target), previous)
        self.assertEqual(len(list((self.manager.state / 'generations').iterdir())), 1)

    def test_unmanaged_directory_and_foreign_symlink_preserved(self):
        lock = self.manager.update()
        self.manager.target.mkdir(parents=True)
        (self.manager.target / 'personal').write_text('mine')
        with self.assertRaisesRegex(Error, 'unmanaged'):
            self.manager.refresh(lock)
        self.assertEqual((self.manager.target / 'personal').read_text(), 'mine')
        (self.manager.target / 'personal').unlink()
        self.manager.target.rmdir()
        self.manager.target.symlink_to(self.upstream)
        with self.assertRaisesRegex(Error, 'foreign'):
            self.manager.refresh(lock)

    def test_manifest_change_requires_update(self):
        self.activate()
        self.config['namespaces']['writing'] = ['test/*']
        self.save()
        with self.assertRaisesRegex(Error, 'stale'):
            self.manager.locked()

    def test_refresh_repairs_modified_files(self):
        lock = self.activate()
        skill = self.manager.target / 'code-test-alpha/SKILL.md'
        skill.write_text('modified')
        self.manager.refresh(lock)
        self.assertIn('name: code-test-alpha', skill.read_text())

    def test_unmatched_selector_does_not_replace_lock(self):
        self.activate()
        previous = self.manager.lock_path.read_bytes()
        self.config['namespaces'] = {'code': ['test/typo']}
        self.save()
        with self.assertRaisesRegex(Error, 'matches no'):
            self.manager.update()
        self.assertEqual(self.manager.lock_path.read_bytes(), previous)

    def test_symlink_resource_rejected_before_switch(self):
        self.activate()
        previous = os.readlink(self.manager.target)
        (self.upstream / 'skills/alpha/escape').symlink_to('/etc/passwd')
        self.commit()
        lock = self.manager.update()
        with self.assertRaisesRegex(Error, 'symlink'):
            self.manager.refresh(lock)
        self.assertEqual(os.readlink(self.manager.target), previous)

    def test_collision_rejected(self):
        self.config['sources']['x-test'] = dict(self.config['sources']['test'])
        self.config['namespaces'] = {'code-x': ['test/*'], 'code': ['x-test/*']}
        self.save()
        with self.assertRaisesRegex(Error, 'collision'):
            self.manager.update()

    def test_tampered_inventory_rejected(self):
        lock = self.activate()
        lock['sources']['test']['skills'][0]['description'] = 'tampered'
        previous = os.readlink(self.manager.target)
        with self.assertRaisesRegex(Error, 'inventory differs'):
            self.manager.refresh(lock)
        self.assertEqual(os.readlink(self.manager.target), previous)

    def test_root_discovery_only_matches_root(self):
        (self.upstream / 'SKILL.md').write_text('---\nname: root\ndescription: Root skill.\n---\nRoot\n')
        self.commit()
        self.config['sources']['test']['discover'] = 'SKILL.md'
        self.save()
        lock = self.manager.update()
        self.assertEqual([s['name'] for s in lock['sources']['test']['skills']], ['root'])

    def test_relative_local_source_is_not_github_shorthand(self):
        self.config['sources']['test']['repo'] = '../upstream'
        self.save()
        self.assertEqual(self.manager.source_url(self.config['sources']['test']), str(self.upstream))
        self.activate()
        self.assertTrue((self.manager.target / 'code-test-alpha/SKILL.md').exists())

    def test_target_expands_home_before_resolving_relative_path(self):
        self.config['target'] = '~/managed-skills'
        with patch.dict(os.environ, {'HOME': str(self.root)}):
            self.save()
        self.assertEqual(self.manager.target, self.root / 'managed-skills')


class MetadataTests(unittest.TestCase):
    def test_multiline_description(self):
        value = metadata('---\nname: example\ndescription: >\n  First line\n  next line\nlicense: MIT\n---\n')
        self.assertEqual(value['description'], 'First line next line')


if __name__ == '__main__':
    unittest.main()
