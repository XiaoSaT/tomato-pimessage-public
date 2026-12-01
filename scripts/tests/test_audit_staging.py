from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_release as audit


@unittest.skipUnless(shutil.which('git'), 'requires Git')
class AuditStagingTests(unittest.TestCase):
    def test_ignored_local_file_is_visible_if_force_added(self):
        with TemporaryDirectory() as temp, patch.object(audit, 'ROOT', Path(temp).resolve()):
            def git(*args):
                subprocess.run(['git', '-c', 'safe.directory=' + audit.ROOT.as_posix(), *args],
                               cwd=audit.ROOT, check=True, capture_output=True)
            git('init', '--quiet')
            (audit.ROOT / '.gitignore').write_text('.env\n', encoding='utf-8')
            (audit.ROOT / '.env').write_text('ONLY_SYNTHETIC=fixture\n', encoding='utf-8')
            readme = audit.ROOT / 'README.md'
            readme.write_bytes(b'Stagable source\n')
            git('add', '--', '.gitignore', 'README.md')
            readme.write_bytes(b'Unstaged working changes\n')
            self.assertNotIn('.env', [name for name, _, _ in audit.entries()])
            staged = {name: fetch() for name, _, fetch in audit.entries(staged=True)}
            self.assertEqual(b'Stagable source\n', staged['README.md'])
            git('add', '--force', '--', '.env')
            self.assertIn('.env', [name for name, _, _ in audit.entries(staged=True)])
            self.assertFalse(audit.public_path('.env'))
            self.assertTrue(audit.public_path('.env.example'))
            self.assertFalse(audit.public_path('scripts/config.local.py'))
