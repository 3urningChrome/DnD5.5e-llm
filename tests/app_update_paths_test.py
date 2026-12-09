"""App updates must preserve chosen folders and refuse to replace user data."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import server  # noqa: E402


class UpdatePathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.where = os.path.join(self.tmp.name, "app")
        self.settings = os.path.join(self.tmp.name, "settings")
        self.library = os.path.join(self.tmp.name, "library")
        self.files = os.path.join(self.tmp.name, "files")
        for folder in (self.where, self.settings, self.library, self.files):
            os.makedirs(folder)
        for folder in (self.library, self.files):
            with open(os.path.join(folder, "data.txt"), "w", encoding="utf-8") as f:
                f.write("keep")
        self.settings_file = os.path.join(self.settings, "settings.json")
        self.saved = {"library_dir": self.library, "files_dir": self.files, "memory_ai_writes": False}
        with open(self.settings_file, "w", encoding="utf-8") as f:
            json.dump(self.saved, f)
        for name, value in (("APP_DIR", self.settings), ("LIB", self.library), ("MY_DIR", self.files), ("DEV", None)):
            patcher = patch.object(server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.dict(os.environ, {"DND_LLM_APP_DIR": self.settings})
        env.start()
        self.addCleanup(env.stop)

    def test_blocks_data_inside_replaced_folders(self):
        for name in ("APP_DIR", "LIB", "MY_DIR"):
            with self.subTest(name=name), patch.object(server, name, os.path.join(self.where, "data")):
                self.assertIn("before updating", server.update_data_blocker(self.where))
        with patch.object(server.os, "name", "nt"):
            for suffix in (".old", ".update"):
                with self.subTest(suffix=suffix), patch.object(server, "LIB", self.where + suffix):
                    self.assertIn("before updating", server.update_data_blocker(self.where))
        with patch.object(server, "MY_DIR", os.path.join(self.settings, "update")):
            self.assertIn("Your files", server.update_data_blocker(self.where))
        with open(self.settings_file, "w", encoding="utf-8") as f:
            json.dump({**self.saved, "library_dir": os.path.join(self.where, "library")}, f)
        self.assertIn("saved library", server.update_data_blocker(self.where))

    @unittest.skipIf(os.name == "nt", "creating symlinks on Windows may require privileges")
    def test_resolves_symlinks_and_does_not_confuse_prefixes(self):
        link = os.path.join(self.tmp.name, "link")
        os.symlink(self.where, link)
        with patch.object(server, "MY_DIR", os.path.join(link, "files")):
            self.assertIn("Your files", server.update_data_blocker(self.where))
        with patch.object(server, "MY_DIR", self.where + "-other"):
            self.assertIsNone(server.update_data_blocker(self.where))

    def test_update_keeps_external_paths_and_rechecks_after_download(self):
        payload = b"update"
        package = {"url": "https://example.test/update.zip", "bytes": len(payload),
                   "sha256": hashlib.sha256(payload).hexdigest()}
        app = {"version": "9.0", "windows": package}

        def download(key, url, path, size):
            with open(path, "wb") as f:
                f.write(payload)

        def install(path, where):
            os.rename(where, where + ".replaced")
            os.mkdir(where)
            return {"cmd": ["helper"]}

        with patch.object(server, "newer_app", return_value=app), \
             patch.object(server, "platform_key", return_value="windows"), \
             patch.object(server, "install_location", return_value=self.where), \
             patch.object(server, "disk_free_gb", return_value=10), \
             patch.object(server.sys, "platform", "win32"), \
             patch.object(server, "_download", side_effect=download), \
             patch.object(server, "_update"), \
             patch.object(server, "install_windows", side_effect=install) as installer, \
             patch.object(server, "restart_into"):
            server.app_update_worker("app-update")
            self.assertEqual(installer.call_count, 1)
            with open(self.settings_file, encoding="utf-8") as f:
                self.assertEqual(json.load(f), self.saved)
            self.assertEqual(server.search.chosen_folder("library_dir"), self.library)
            self.assertEqual(server.search.chosen_folder("files_dir"), self.files)
            for folder in (self.library, self.files):
                with open(os.path.join(folder, "data.txt"), encoding="utf-8") as f:
                    self.assertEqual(f.read(), "keep")

            def change_during_download(key, url, path, size):
                download(key, url, path, size)
                server.MY_DIR = os.path.join(self.where, "files")

            with patch.object(server, "_download", side_effect=change_during_download):
                with self.assertRaisesRegex(RuntimeError, "Your files"):
                    server.app_update_worker("app-update")
            self.assertEqual(installer.call_count, 1)


if __name__ == "__main__":
    unittest.main()
