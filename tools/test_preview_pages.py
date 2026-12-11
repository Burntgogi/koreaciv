"""미리보기, 판별 출력 경로, Pages 업로드 검사. python -m unittest tools.test_preview_pages"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from build_all import STEPS  # noqa: E402
from lib.profile import INTERNAL_MARKER  # noqa: E402
from verify_public import verify_public  # noqa: E402


class PreviewTests(unittest.TestCase):
    def test_launcher_binds_to_ipv4_loopback_and_serves_site_only(self):
        launcher = (ROOT / "serve.cmd").read_text(encoding="utf-8")
        commands = re.findall(r"^python\s+-m\s+http\.server\s+(.+)$", launcher, flags=re.M)
        self.assertEqual(commands, ['8000 --bind 127.0.0.1 --directory "%~dp0site"'])


class BuildTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.public = self.root / "site"
        self.internal = self.root / "site-internal"
        self.pipeline = self.root / "pipeline"
        (self.public / "data").mkdir(parents=True)
        (self.public / "index.html").write_text("shared frontend", encoding="utf-8")
        self.public_world = self.public / "data" / "world.json"
        self.public_world.write_text('{"build_profile": "public"}', encoding="utf-8")
        (self.root / "NOTICE.md").write_text("public notice", encoding="utf-8")

        shutil.copytree(ROOT / "pipeline" / "lib", self.pipeline / "lib", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("build_all.py", "build_notice.py"):
            shutil.copyfile(ROOT / "pipeline" / name, self.pipeline / name)
        for name in set(STEPS) - {"build_notice.py"}:
            (self.pipeline / name).touch()
        (self.pipeline / "build_world.py").write_text(
            'from lib.common import profile_cache, save_json, site\n'
            'from lib.profile import PROFILE\n'
            'save_json(site("world.json"), {"build_profile": PROFILE})\n'
            'save_json(profile_cache("terrain.json"), {"build_profile": PROFILE})\n', encoding="utf-8")
        (self.pipeline / "build_sources.py").write_text(
            'from lib.common import save_json, site\n'
            'from lib.profile import PROFILE\n'
            'save_json(site("sources.json"), {"profile": {"profile": PROFILE}})\n', encoding="utf-8")

    def build(self, *args):
        return subprocess.run([sys.executable, str(self.pipeline / "build_all.py"), *args],
                              cwd=self.root, env=dict(os.environ, PYTHONUTF8="1"),
                              capture_output=True, encoding="utf-8", timeout=30)

    def test_full_and_public_keep_separate_outputs(self):
        original = self.public_world.read_bytes()
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.public_world.read_bytes(), original)
        self.assertFalse((self.public / "data" / "sources.json").exists())
        self.assertEqual((self.root / "NOTICE.md").read_text(encoding="utf-8"), "public notice")
        self.assertEqual((self.internal / "index.html").read_text(encoding="utf-8"), "shared frontend")
        self.assertTrue((self.internal / INTERNAL_MARKER).is_file())
        self.assertIn("`full`", (self.internal / "NOTICE.md").read_text(encoding="utf-8"))
        internal_world = self.internal / "data" / "world.json"
        internal_data = internal_world.read_bytes()
        self.assertEqual(json.loads(internal_data)["build_profile"], "full")

        result = self.build("--profile", "public")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(internal_world.read_bytes(), internal_data)
        self.assertEqual(json.loads(self.public_world.read_bytes())["build_profile"], "public")
        self.assertIn("`public`", (self.root / "NOTICE.md").read_text(encoding="utf-8"))
        for profile in ("full", "public"):
            cache = self.root / "data" / "build" / "profiles" / profile / "terrain.json"
            self.assertEqual(json.loads(cache.read_bytes())["build_profile"], profile)

    def test_skip_world_uses_only_the_selected_profile(self):
        result = self.build("--skip-world")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--skip-world:", result.stderr)
        self.assertFalse(self.internal.exists())

        original = self.public_world.read_bytes()
        result = self.build("--profile=public", "--skip-world")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("=== build_world.py", result.stdout)
        self.assertIn("=== build_landstats_open.py", result.stdout)
        self.assertEqual(self.public_world.read_bytes(), original)

    def test_full_refuses_link_to_public_file(self):
        (self.internal / "data").mkdir(parents=True)
        os.link(self.public_world, self.internal / "data" / "world.json")
        original = self.public_world.read_bytes()
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("world.json", result.stderr)
        self.assertEqual(self.public_world.read_bytes(), original)

    def test_full_refuses_link_to_public_directory(self):
        if os.name == "nt":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(self.internal), str(self.public)],
                           check=True, capture_output=True, timeout=10)
        else:
            self.internal.symlink_to(self.public, target_is_directory=True)
        original = self.public_world.read_bytes()
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("site-internal", result.stderr)
        self.assertEqual(self.public_world.read_bytes(), original)
        self.assertFalse((self.public / INTERNAL_MARKER).exists())


class PagesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.sources = self.data / "sources.json"
        self.world = self.data / "world.json"
        self.sources.write_text('{"profile": {"profile": "public"}, "sources": []}', encoding="utf-8")
        self.world.write_text('{"build_profile": "public"}', encoding="utf-8")
        (self.data / "lenses.json").write_text('{"removed": {}}', encoding="utf-8")
        for name, contents in (("cities", "[]"), ("states", "[]"), ("nation", "{}"), ("resources", "{}")):
            (self.data / f"{name}.json").write_text(contents, encoding="utf-8")

    def test_checked_in_site_and_clean_fixture_pass(self):
        verify_public(ROOT / "site")
        verify_public(self.root)

    def test_internal_missing_and_malformed_profiles_fail(self):
        for invalid in (None, "{", "[]", "{}", '{"profile":null}', '{"profile":"public"}',
                        '{"profile":{}}', '{"profile":{"profile":true}}',
                        '{"profile":{"profile":"full"}}', '{"profile":{"profile":"PUBLIC"}}',
                        '{"profile":{"profile":" public "}}',
                        '{"profile":{"profile":"full","profile":"public"}}'):
            with self.subTest(invalid=invalid):
                if invalid is None:
                    self.sources.unlink()
                else:
                    self.sources.write_text(invalid, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "sources.json"):
                    verify_public(self.root)

    def test_mixed_build_and_internal_files_fail(self):
        self.world.write_text('{"build_profile":"full"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "world.json"):
            verify_public(self.root)
        self.world.write_text('{"build_profile":"public"}', encoding="utf-8")
        for name in (INTERNAL_MARKER, "site-internal", "site_data_full"):
            with self.subTest(name=name):
                path = self.data / name
                path.touch()
                with self.assertRaisesRegex(ValueError, re.escape(name)):
                    verify_public(self.root)
                path.unlink()
        notice = self.data / "NOTICE.md"
        notice.write_text("## 이 판: 전체판 (`full`)\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "NOTICE.md"):
            verify_public(self.root)

    def test_excluded_source_and_hardlink_fail(self):
        original = self.sources.read_text(encoding="utf-8")
        manifest = json.loads(original)
        manifest["sources"] = [{"key": "komir-mine-grid"}]
        self.sources.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "komir-mine-grid"):
            verify_public(self.root)
        self.sources.write_text(original, encoding="utf-8")
        os.link(self.world, self.data / "world-copy.json")
        with self.assertRaisesRegex(ValueError, "world.*json"):
            verify_public(self.root)

    def test_internal_data_fails_even_with_public_manifest(self):
        for name, contents in (("cities", '[{"housing": {}}]'), ("resources", '{"kinds":{"mine":{}}}')):
            with self.subTest(filename=name):
                path = self.data / f"{name}.json"
                original = path.read_text(encoding="utf-8")
                path.write_text(contents, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, f"{name}.json"):
                    verify_public(self.root)
                path.write_text(original, encoding="utf-8")

    def test_cli_exits_nonzero_when_manifest_is_missing(self):
        self.sources.unlink()
        result = subprocess.run([sys.executable, str(ROOT / "pipeline" / "verify_public.py"), str(self.root)],
                                env=dict(os.environ, PYTHONUTF8="1"), capture_output=True,
                                encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("sources.json", result.stderr)


if __name__ == "__main__":
    unittest.main()
