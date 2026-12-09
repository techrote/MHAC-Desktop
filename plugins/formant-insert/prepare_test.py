"""Run the real header generator against isolated fixtures (no SDK required)."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
GENERATOR = ROOT / 'prepare.py'
DONOR = ROOT / 'source' / 'formant_morph.cpp'
INSERT = ROOT / 'source' / 'insert.hpp'
CORE_BLOB = 'c61a8602730d108057bce0029527ead32ee1e03e'
INSERT_BLOB = '5e792a920036990072f269b9481c4930a790448b'


def blob(path):
    data = path.read_bytes()
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.build = self.root / 'build'
        self.build.mkdir()
        self.core = self.build / 'formant_core.hpp'
        self.insert = self.build / 'insert.hpp'
        self.canary = self.root / 'canary'
        self.canary.write_bytes(b'external bytes must survive')

    def run_prepare(self, donor=DONOR, insert=INSERT, out=None):
        return subprocess.run([sys.executable, str(GENERATOR), str(donor), str(insert),
                               str(self.build if out is None else out)],
                              capture_output=True, text=True)

    def assert_refused(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('generated header', result.stderr)
        self.assertEqual(self.canary.read_bytes(), b'external bytes must survive')

    def make_symlink(self, link, target):
        try:
            link.symlink_to(target)
        except OSError as e:
            if os.name == 'nt' and getattr(e, 'winerror', None) == 1314:
                self.skipTest('Windows symlink creation privilege unavailable')
            raise

    def test_clean_and_reconfigure(self):
        result = self.run_prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(blob(self.core), CORE_BLOB)
        self.assertEqual(blob(self.insert), INSERT_BLOB)
        timestamps = [p.stat().st_mtime_ns for p in (self.core, self.insert)]
        result = self.run_prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([p.stat().st_mtime_ns for p in (self.core, self.insert)], timestamps)

    def test_regular_regeneration(self):
        self.core.write_bytes(b'stale generated core')
        self.insert.write_bytes(b'stale generated insert')
        result = self.run_prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(blob(self.core), CORE_BLOB)
        self.assertEqual(blob(self.insert), INSERT_BLOB)

    def test_core_symlink(self):
        self.make_symlink(self.core, self.canary)
        self.assert_refused(self.run_prepare())
        self.assertTrue(self.core.is_symlink())
        self.assertFalse(self.insert.exists())

    def test_insert_symlink(self):
        self.core.write_bytes(b'first destination must survive')
        self.make_symlink(self.insert, self.canary)
        self.assert_refused(self.run_prepare())
        self.assertTrue(self.insert.is_symlink())
        self.assertEqual(self.core.read_bytes(), b'first destination must survive')

    def test_dangling_symlink(self):
        missing = self.root / 'must-not-appear'
        self.make_symlink(self.insert, missing)
        self.assert_refused(self.run_prepare())
        self.assertTrue(self.insert.is_symlink())
        self.assertFalse(missing.exists())
        self.assertFalse(self.core.exists())

    def test_hardlink(self):
        os.link(self.canary, self.insert)
        self.assert_refused(self.run_prepare())
        self.assertTrue(os.path.samefile(self.insert, self.canary))
        self.assertFalse(self.core.exists())

    def test_directory(self):
        self.insert.mkdir()
        self.assert_refused(self.run_prepare())
        self.assertTrue(self.insert.is_dir())
        self.assertFalse(self.core.exists())

    def test_donor_alias(self):
        self.insert.write_bytes(INSERT.read_bytes())
        self.assert_refused(self.run_prepare(insert=self.insert))
        self.assertEqual(blob(self.insert), INSERT_BLOB)
        self.assertFalse(self.core.exists())

    def test_bad_donor(self):
        bad = self.root / 'bad.cpp'
        bad.write_bytes(b'invalid donor')
        result = self.run_prepare(donor=bad)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('donor blob mismatch', result.stderr)
        self.assertFalse(self.core.exists())
        self.assertFalse(self.insert.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
