import pathlib
import subprocess
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from stage_pilot import BUNDLE, MODULES, digest, stage
from build_pilot import verify_desktop_inputs, load_stage, validator_summary, pin, native_test_receipt, verify_sdk_metadata, sdk_case_receipt, output_paths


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

    def test_omit_exact_windows_decoration(self):
        b = self.fixture('win32')
        decorations = {'PlugIn.ico': b'fixture icon', 'desktop.ini': b'fixture ini'}
        for k, v in decorations.items():
            (b / k).write_bytes(v)
        expected = {k: digest(v) for k, v in decorations.items()}
        with patch('stage_pilot.WINDOWS_DECORATION', expected):
            p = self.invoke(b, 'win32')
        self.assertEqual(p.read_bytes(), self.binary)
        scan = p.parents[2]
        import json
        receipt = json.loads((self.root / 'out-win32' / 'qa-receipt.json').read_text())
        self.assertEqual(receipt['omitted_sdk_folder_decoration'], expected)
        with zipfile.ZipFile(self.root / 'out-win32' / 'Formant-Insert-QA-HOLD.zip') as z:
            for k, v in decorations.items():
                self.assertEqual((b / k).read_bytes(), v)
                self.assertFalse((scan / k).exists())
                self.assertNotIn(BUNDLE + '/' + k, z.namelist())
                self.assertNotIn(k, receipt['bundle_files'])

    def test_reject_partial_or_changed_decoration(self):
        b = self.fixture('win32')
        (b / 'PlugIn.ico').write_bytes(b'icon')
        expected = {'PlugIn.ico': digest(b'icon'), 'desktop.ini': digest(b'ini')}
        with patch('stage_pilot.WINDOWS_DECORATION', expected):
            with self.assertRaisesRegex(ValueError, 'folder decoration'):
                self.invoke(b, 'win32')
            (b / 'desktop.ini').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'folder decoration'):
                self.invoke(b, 'win32')

    def test_reject_linux_decoration(self):
        b = self.fixture('linux')
        for k, v in {'PlugIn.ico': b'icon', 'desktop.ini': b'ini'}.items():
            (b / k).write_bytes(v)
        with patch('stage_pilot.WINDOWS_DECORATION', {'PlugIn.ico': digest(b'icon'), 'desktop.ini': digest(b'ini')}):
            with self.assertRaisesRegex(ValueError, 'folder decoration'):
                self.invoke(b, 'linux')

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

    def test_reject_unreviewed_payload(self):
        for platform in MODULES:
            b = self.fixture(platform)
            for rel in ('Contents/Resources/unreviewed.wav',
                        'Contents/Resources/helper.exe',
                        'Contents/Resources/libextra.so.1',
                        'Contents/Resources/NOTICE.txt'):
                with self.subTest(platform=platform, rel=rel):
                    p = b / rel
                    p.write_bytes(b'unreviewed synthetic fixture')
                    with self.assertRaisesRegex(ValueError, 'Unexpected bundle payload'):
                        self.invoke(b, platform)
                    self.assertFalse((self.root / ('out-' + platform)).exists())
                    self.assertEqual(p.read_bytes(), b'unreviewed synthetic fixture')
                    p.unlink()

    def test_reject_symlink(self):
        b = self.fixture('linux')
        (b / 'link').symlink_to(b / 'Contents', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Nonordinary'):
            self.invoke(b, 'linux')


class OutputPathTest(unittest.TestCase):
    def test_fresh_disjoint_output_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp).resolve()
            root, sdk = base / 'desktop', base / 'sdk'
            root.mkdir()
            sdk.mkdir()
            build, handoff = base / 'build', base / 'qa'
            self.assertEqual(output_paths(root, sdk, build, handoff), (build, handoff))
            self.assertEqual(output_paths(root, sdk, build, None), (build, None))
            occupied = base / 'occupied'
            occupied.mkdir()
            file = base / 'file'
            file.write_bytes(b'preserve')
            for b, h, message in (
                (root / 'build', handoff, 'outside pinned'),
                (build, root / 'qa', 'outside pinned'),
                (sdk / 'build', handoff, 'outside pinned'),
                (build, sdk / 'qa', 'outside pinned'),
                (occupied, handoff, 'new build'),
                (build, occupied, 'new handoff'),
                (build, build, 'disjoint'),
                (build, build / 'qa', 'disjoint'),
                (handoff / 'build', handoff, 'disjoint'),
                (file / 'build', handoff, 'parent is not a directory'),
                (build, file / 'qa', 'parent is not a directory'),
            ):
                with self.subTest(build=b, handoff=h):
                    with self.assertRaisesRegex(SystemExit, message):
                        output_paths(root, sdk, b, h)
            self.assertEqual(file.read_bytes(), b'preserve')
            self.assertEqual(set(base.iterdir()), {root, sdk, occupied, file})


class DesktopInputTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.git('init', '-q')
        self.git('config','user.email','fixture@example.invalid')
        self.git('config','user.name','Fixture')
        self.git('config','core.autocrlf','false')
        for rel, data in {'plugins/formant-insert/input.hpp':b'line\n', 'catalogue.json':b'{}\n', 'tools/build_pilot.py':b'# build\n', 'tools/stage_pilot.py':b'# stage\n', '.gitattributes':b'*.hpp text eol=lf\n', '.gitignore':b'*.generated\n'}.items():
            p=self.root/rel
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(data)
        self.git('add','.')
        self.git('commit','-qm','fixture')
        self.head=self.git('rev-parse','HEAD').decode().strip()
        self.input=self.root/'plugins/formant-insert/input.hpp'
    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.root),*args])
    def check(self):
        verify_desktop_inputs(self.root,self.head)
    def test_clean(self): self.check()
    def test_source_only_stage_loader(self):
        import os
        import py_compile
        p = self.root / 'tools/stage_pilot.py'
        p.write_bytes(b'def stage(): return "old"\n')
        st = p.stat()
        py_compile.compile(str(p), doraise=True)
        p.write_bytes(b'def stage(): return "new"\n')
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.git('add', str(p))
        self.git('commit', '-qm', 'source only')
        self.head = self.git('rev-parse', 'HEAD').decode().strip()
        self.check()
        self.assertEqual(load_stage(self.root)(), 'new')
    def test_normalized_crlf(self):
        self.input.write_bytes(b'line\r\n')
        self.assertEqual(self.git('hash-object', str(self.input)).strip(), self.git('rev-parse', 'HEAD:plugins/formant-insert/input.hpp').strip())
        with self.assertRaisesRegex(SystemExit,'raw input mismatch'): self.check()
    def test_dirty_driver(self):
        (self.root/'tools/build_pilot.py').write_bytes(b'# changed\n')
        with self.assertRaisesRegex(SystemExit,'raw input mismatch'): self.check()
    def test_missing(self):
        self.input.unlink()
        with self.assertRaisesRegex(SystemExit,'Nonordinary'): self.check()
    def test_ignored_extra(self):
        self.input.with_name('extra.generated').write_bytes(b'extra')
        self.assertEqual(self.git('status','--porcelain'),b'')
        with self.assertRaisesRegex(SystemExit,'Unexpected'): self.check()
    def test_staged_only(self):
        self.input.write_bytes(b'changed\n'); self.git('add',str(self.input)); self.input.write_bytes(b'line\n')
        with self.assertRaisesRegex(SystemExit,'Staged'): self.check()
    def test_other_head(self):
        self.git('commit','--allow-empty','-qm','new')
        with self.assertRaisesRegex(SystemExit,'checkout changed'): self.check()
    def test_unrelated_output(self):
        (self.root/'research-intake').mkdir(); (self.root/'research-intake'/'output').write_bytes(b'output')
        self.check()


class SDKMetadataTest(unittest.TestCase):
    def test_exact_lock_and_catalogue_binding(self):
        from copy import deepcopy
        root = '9fad9770f2ae8542ab1a548a68c1ad1ac690abe0'
        links = {'base': '3d2e82f8e6bff59c1d8b7a27491a29c2286b5206',
                 'cmake': 'de6e54eeaaab35b7145f5c32c279b5e892146e04',
                 'doc': '6d4737c9e70750056e731d88d49aa06eefc8a1a4',
                 'pluginterfaces': '31d6eeba6daaa3e2a8bfbe3e7a90ca0b7fbfbc1c',
                 'public.sdk': 'a3911a4615dabbfdfd9d181ee26b05c70c289a95',
                 'tutorials': '33b73dfbb87f3fde3bce8c0a10cae934dc66ad34',
                 'vstgui4': '76823bdbe286e4bdb9f79ab8986af5ce7202336c'}
        meta = {'version': '3.8.0 build 66', 'root': root, 'gitlinks': links}
        lock = ('VST3 SDK: 3.8.0 build 66\nroot=' + root + '\n'
                + ''.join(k + '=' + v + '\n' for k, v in sorted(links.items()))).encode()
        tree = (b'100644 blob ' + b'a'*40 + b'\tLICENSE.txt\0'
                + b''.join(('160000 commit ' + v + '\t' + k + '\0').encode() for k, v in links.items()))
        verify_sdk_metadata(meta, lock, tree)
        cases = []
        for field, value in [('version', '3.8.1'), ('root', '0'*40)]:
            bad = deepcopy(meta); bad[field] = value
            cases.append((field, bad, lock, tree, 'version/root'))
        for kind in ('missing', 'extra', 'wrong'):
            bad = deepcopy(meta)
            if kind == 'missing': del bad['gitlinks']['doc']
            elif kind == 'extra': bad['gitlinks']['extra'] = '0'*40
            else: bad['gitlinks']['base'] = '0'*40
            cases.append((kind, bad, lock, tree, 'gitlink inventory'))
        cases += [('empty tree', meta, lock, b'', 'gitlink inventory'),
                  ('wrong tree', meta, lock, tree.replace(links['base'].encode(), b'0'*40), 'gitlink inventory'),
                  ('wrong lock', meta, lock.replace(root.encode(), b'0'*40), tree, 'packaged lock'),
                  ('missing lock line', meta, lock.split(b'doc=')[0], tree, 'packaged lock'),
                  ('duplicate lock line', meta, lock + lock.splitlines()[-1] + b'\n', tree, 'packaged lock'),
                  ('CRLF lock', meta, lock.replace(b'\n', b'\r\n'), tree, 'packaged lock')]
        for name, m, l, t, error in cases:
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, error):
                verify_sdk_metadata(m, l, t)


class SDKInputTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.leaf = self.repo('leaf')
        self.middle = self.repo('middle')
        self.add_submodule(self.middle, self.leaf, 'nested leaf')
        self.sdk = self.repo('sdk')
        self.add_submodule(self.sdk, self.middle, 'first level')
        self.git(self.sdk, '-c', 'protocol.file.allow=always', 'submodule', 'update', '--init', '--recursive')
        self.head = self.git(self.sdk, 'rev-parse', 'HEAD').decode().strip()
        self.nested = self.sdk / 'first level' / 'nested leaf'
    def git(self, repo, *args):
        return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.STDOUT)
    def repo(self, name):
        repo = self.root / name
        repo.mkdir()
        self.git(repo, 'init', '-q')
        self.git(repo, 'config', 'user.name', 'Fixture')
        self.git(repo, 'config', 'user.email', 'fixture@example.invalid')
        (repo / '.gitignore').write_bytes(b'ignored.hpp\n')
        (repo / 'tracked.hpp').write_bytes(b'original\n')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'fixture')
        return repo
    def add_submodule(self, repo, child, path):
        self.git(repo, '-c', 'protocol.file.allow=always', 'submodule', 'add', str(child), path)
        self.git(repo, 'commit', '-qam', 'add submodule')
    def check(self):
        pin(self.sdk, self.head, recurse=True)
    def test_clean_recursive(self):
        self.check()
    def test_untracked_root(self):
        (self.sdk / 'extra.hpp').write_text('unexpected', encoding='utf-8')
        with self.assertRaisesRegex(SystemExit, 'Unexpected SDK source entries'):
            self.check()
    def test_ignored_nested(self):
        (self.nested / 'ignored.hpp').write_text('unexpected', encoding='utf-8')
        self.assertEqual(self.git(self.sdk, 'status', '--porcelain', '--untracked-files=no'), b'')
        with self.assertRaisesRegex(SystemExit, 'Unexpected SDK source entries'):
            self.check()
    def test_tracked_nested(self):
        (self.nested / 'tracked.hpp').write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(SystemExit, 'SDK tracked changes'):
            self.check()
    def test_wrong_head(self):
        with self.assertRaisesRegex(SystemExit, 'SDK pin mismatch'):
            pin(self.sdk, '0'*40, recurse=True)

    def test_assume_unchanged_nested(self):
        self.git(self.nested, 'update-index', '--assume-unchanged', 'tracked.hpp')
        (self.nested / 'tracked.hpp').write_bytes(b'changed\n')
        self.assertEqual(self.git(self.nested, 'status', '--porcelain'), b'')
        with self.assertRaisesRegex(SystemExit, 'SDK index flags'):
            self.check()
    def test_skip_worktree_nested(self):
        self.git(self.nested, 'update-index', '--skip-worktree', 'tracked.hpp')
        (self.nested / 'tracked.hpp').write_bytes(b'changed\n')
        self.assertEqual(self.git(self.nested, 'status', '--porcelain'), b'')
        with self.assertRaisesRegex(SystemExit, 'SDK index flags'):
            self.check()
    def test_raw_normalized_nested(self):
        with patch.dict('os.environ', {'GIT_CONFIG_COUNT':'2',
                'GIT_CONFIG_KEY_0':'core.autocrlf', 'GIT_CONFIG_VALUE_0':'true',
                'GIT_CONFIG_KEY_1':'core.eol', 'GIT_CONFIG_VALUE_1':'crlf'}):
            (self.nested / 'tracked.hpp').unlink()
            self.git(self.nested, 'checkout-index', '-f', '-u', 'tracked.hpp')
            self.assertEqual((self.nested / 'tracked.hpp').read_bytes(), b'original\r\n')
            self.assertEqual(self.git(self.nested, 'status', '--porcelain'), b'')
            with self.assertRaisesRegex(SystemExit, 'SDK raw input mismatch'):
                self.check()
    def test_clean_flag_root(self):
        self.git(self.sdk, 'update-index', '--assume-unchanged', 'tracked.hpp')
        with self.assertRaisesRegex(SystemExit, 'SDK index flags'):
            self.check()


class NativeCTestReceiptTest(unittest.TestCase):
    def test_complete_and_adverse_receipts(self):
        import xml.etree.ElementTree as ET
        required = {"formant_automation", "formant_curve", "formant_rate_ingress", "formant_sdk_ingress"}
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "receipt.xml"
            with self.assertRaisesRegex(SystemExit, "Missing or malformed"):
                native_test_receipt(path, required)
            path.write_bytes(b"<broken")
            with self.assertRaisesRegex(SystemExit, "Missing or malformed"):
                native_test_receipt(path, required)
            for kind in ("complete", "disabled", "skipped", "failure", "missing", "duplicate", "extra", "child_failure"):
                with self.subTest(kind=kind):
                    suite = ET.Element("testsuite", tests="4", failures="0", disabled="0", skipped="0")
                    for name in sorted(required):
                        ET.SubElement(suite, "testcase", name=name, status="run")
                    case = suite[-1]
                    if kind == "disabled":
                        suite.set("disabled", "1")
                        case.set("status", "disabled")
                    elif kind == "skipped":
                        suite.set("skipped", "1")
                        case.set("status", "notrun")
                        ET.SubElement(case, "skipped")
                    elif kind == "failure":
                        suite.set("failures", "1")
                        ET.SubElement(case, "failure")
                    elif kind == "missing":
                        suite.remove(case)
                    elif kind == "duplicate":
                        case.set("name", suite[0].get("name"))
                    elif kind == "extra":
                        ET.SubElement(suite, "testcase", name="extra", status="run")
                    elif kind == "child_failure":
                        ET.SubElement(case, "failure")
                    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)
                    if kind == "complete":
                        native_test_receipt(path, required)
                    else:
                        with self.assertRaisesRegex(SystemExit, "Incomplete or unsuccessful"):
                            native_test_receipt(path, required)


    def test_direct_sdk_case_receipt(self):
        import xml.etree.ElementTree as ET
        lines = [prefix + str(i) for i in range(9) for prefix in (
            "PASS SDK adverse cold processing/flush refusal ",
            "PASS adverse prior-configuration diagnostic ",
            "PASS SDK disabled setup/retry lifecycle ")]
        lines.append("PASS SDK direct stopped all-four flush / exact FM01 / fresh restore / negative control (adverse diagnostic)")
        for rate in ("1234.57", "12345.7", "48000", "384000", "1.23457e+06"):
            lines.append("PASS actual SDK IParameterChanges / Effect::process rate " + rate
                         + " fractional offsets 31/1024/2047, zero-frame, malformed refusal")
        for rate in (44100, 48000, 96000, 192000):
            for ia, oa, form in ((0,0,0),(0,0,1),(0,0,2),(0,1,0),(0,1,1),(0,1,2),
                                 (1,0,0),(1,0,1),(1,0,2),(1,1,0)):
                lines.append(f"PASS SDK inactive bus lifecycle rate {rate} input {ia} output {oa} form {form} / six active refusals")
        self.assertEqual(len(lines), 73)
        self.assertEqual(len(set(lines)), 73)
        good = "\n".join(lines) + "\n"
        suite = ET.Element("testsuite")
        case = ET.SubElement(suite, "testcase", name="formant_sdk_ingress")
        out = ET.SubElement(case, "system-out")
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "receipt.xml"
            for text in (good, good.replace("e+06 ", "e+006 ")):
                out.text = text
                ET.ElementTree(suite).write(p, encoding="utf-8")
                sdk_case_receipt(p)
            for text in ("\n".join(lines[:-1]), good + lines[0] + "\n",
                         "\n".join([lines[1], lines[0], *lines[2:]]),
                         good.replace("refusal 8", "refusal 9"),
                         good.replace("rate 48000 ", "rate 44100 "), "",
                         good + "\n[This part of the test output was removed since it exceeds the threshold of 1024 bytes.]",
                         good.replace("negative control", "wrong control"),
                         "\n".join(lines[:33]),
                         "\n".join(lines[:33] + [lines[34], lines[33]] + lines[35:]),
                         "\n".join(lines[:-1] + [lines[-1].replace("form 0", "form 1")]),
                         "\n".join(lines[:-1] + [lines[-2]]),
                         good.replace("six active refusals", "five active refusals", 1)):
                out.text = text
                ET.ElementTree(suite).write(p, encoding="utf-8")
                with self.assertRaisesRegex(SystemExit, "Incomplete or unexpected direct SDK"):
                    sdk_case_receipt(p)


class ValidatorSummaryTest(unittest.TestCase):
    def test_exact_suite_and_adverse_receipts(self):
        cases = [
            (0, 'Result: 47 tests passed, 0 tests failed\n', True),
            (0, 'header\r\nResult: 47 tests passed, 0 tests failed\r\n', True),
            (0, 'Result: 1 tests passed, 0 tests failed\n', False),
            (0, 'Result: 46 tests passed, 0 tests failed\n', False),
            (0, 'Result: 48 tests passed, 0 tests failed\n', False),
            (0, 'Result: 47 tests passed, 0 tests failed\nResult: 2 tests passed, 1 tests failed\n', False),
            (0, 'Result: 47 tests passed, 0 tests failed\nResult: 47 tests passed, 0 tests failed\n', False),
            (0, 'prefix Result: 47 tests passed, 0 tests failed\n', False),
            (0, 'Result: 47 tests passed, 0 tests failed\nERROR: diagnostic\n', False),
            (1, 'Result: 47 tests passed, 0 tests failed\n', False),
            (0, 'no result\n', False),
        ]
        for rc, output, expected in cases:
            with self.subTest(rc=rc, output=output):
                self.assertEqual(validator_summary(rc, output), expected)


if __name__ == '__main__':
    unittest.main()
