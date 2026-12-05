import pathlib
import tempfile
import unittest
import zipfile
from stage_pilot import BUNDLE, MODULES, digest, stage


class StageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.lock, self.license, self.rights = b'lock', b'license', b'rights'
        self.binary = b'synthetic fixture, not a VST module'

    def fixture(self, platform):
        bundle = self.root / platform / BUNDLE
        for rel, data in {MODULES[platform]: self.binary,
                          'Contents/Resources/SDK-LOCK.txt': self.lock,
                          'Contents/Resources/LICENSE.txt': self.license,
                          'Contents/Resources/moduleinfo.json': b'{}'}.items():
            p = bundle / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return bundle

    def invoke(self, bundle, platform, **kwargs):
        args = dict(bundle=bundle, output=self.root / ('out-' + platform), source_sha='a'*40,
                    module_sha=digest(self.binary), sdk_lock=self.lock, sdk_license=self.license,
                    rights=self.rights, platform=platform)
        args.update(kwargs)
        return stage(**args)

    def test_both_layouts(self):
        for platform in MODULES:
            bundle = self.fixture(platform)
            p = self.invoke(bundle, platform)
            self.assertEqual(p.read_bytes(), self.binary)
            scan = p.parents[3]
            self.assertEqual([x.name for x in scan.iterdir()], [BUNDLE])
            with zipfile.ZipFile(scan.parent / 'Formant-Insert-QA-HOLD.zip') as z:
                self.assertEqual(z.read('RIGHTS-AND-NOTICES.md'), self.rights)
                self.assertEqual(z.read(BUNDLE + '/' + MODULES[platform]), self.binary)
            with self.assertRaises(FileExistsError):
                self.invoke(bundle, platform)

    def test_reject_wrong_module(self):
        with self.assertRaisesRegex(ValueError, 'module identity'):
            self.invoke(self.fixture('linux'), 'linux', module_sha='0'*64)

    def test_reject_wrong_notice(self):
        with self.assertRaisesRegex(ValueError, 'notice/lock'):
            self.invoke(self.fixture('linux'), 'linux', sdk_license=b'wrong')

    def test_reject_extra_module(self):
        b = self.fixture('linux')
        (b / 'extra.so').write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'additional module'):
            self.invoke(b, 'linux')

    def test_reject_symlink(self):
        b = self.fixture('linux')
        (b / 'link').symlink_to(b / 'Contents', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Nonordinary'):
            self.invoke(b, 'linux')


if __name__ == '__main__':
    unittest.main()
