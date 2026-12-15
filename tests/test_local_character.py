import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph import local_character as local


# Direct results of v0.26.0 runtime/lua/sha1/init.lua on UTF-8 bytes.
NAME = "Клинок_Ильи"
HASH = "fcb265628a58afa5fb3518bd3d4c5443cb35129d"
OTHER = "2352a22b9f352bd6116f3a24ade7af373ad079fa"  # Knight


def build(identity=HASH, level=17, tree="1_0"):
    link = "" if identity is None else (
        f'<Import lastCharacterHash="{identity}" lastAccountHash="private" importLink="private"/>'
    )
    return (f'<PathOfBuilding2><Build level="{level}" targetVersion="0_1"/>'
            f'<Tree><Spec classId="3" treeVersion="{tree}" nodes=""/></Tree>'
            f'{link}<Notes>private</Notes></PathOfBuilding2>')


class LocalCharacter(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.docs = self.home / "Перенаправлено"
        self.folder = self.home / "Documents" / "Path of Building (PoE2)" / "Builds"
        self.folder.mkdir(parents=True)
        for fake in (patch.object(Path, "home", return_value=self.home),
                     patch.object(local, "_redirected_documents", return_value=self.docs)):
            fake.start()
            self.addCleanup(fake.stop)

    def write(self, name, content, timestamp=100):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8-sig")
        os.utime(path, (timestamp, timestamp))
        return path

    def test_last_import_only_one_complete_poe2_character(self):
        exe = self.folder / "Path of Building-PoE2.exe"
        hero = dict(name=NAME, realm="poe2", level=25, **{"class": "Duelist"},
                    equipment=[], skills=[], passives={"hashes": []})
        valid = json.dumps({"character": hero})
        invalid = ["", "{", "[]", json.dumps(hero), json.dumps({"characters": [hero]}),
                   '{"character":{},' + valid[1:], '{"character":null}',
                   json.dumps({"character": hero, "characters": []})]
        for field, value in (("name", None), ("name", ""), ("name", "Secret#1234"),
                             ("realm", "pc"), ("passives", []), ("level", True),
                             ("equipment", {}), ("skills", None)):
            invalid.append(json.dumps({"character": {**hero, field: value}}))
        for body in invalid:
            self.write("poe_api_response.json", body)
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "Items and Skills"):
                local.last_import(exe)
        self.write("poe_api_response.json", valid)
        with self.assertRaisesRegex(ValueError, "другой герой"):
            local.last_import(exe, NAME.lower())
        with patch.object(Path, "open", side_effect=AssertionError("unexpected read")):
            for name, previous in [("../other", ""), (False, ""), ("", None), (NAME, "bad")]:
                with self.assertRaises(ValueError):
                    local.last_import(exe, name, previous)

    def test_last_import_never_follows_unsafe_paths(self):
        exe = self.folder / "Path of Building-PoE2.exe"
        original = self.write(self.home / "outside" / "poe_api_response.json", "{}")
        os.link(original, self.folder / original.name)
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(original.parent), str(self.home / "junction"))
        else:
            (self.home / "junction").symlink_to(original.parent, target_is_directory=True)
        huge = self.write(self.home / "huge" / original.name, " " * (local.MAX_JSON + 1))
        with patch.object(Path, "open", side_effect=AssertionError("unsafe file read")):
            for path in (None, Path(exe.name), exe, huge.parent / exe.name, self.home / "junction" / exe.name,
                         self.home / "missing" / exe.name):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    local.last_import(path)

    def test_prefer_hash_then_newest_current_tree(self):
        self.write(NAME + ".xml", build(None, 30), 600)
        self.write("old-league.xml", build(level=7, tree="0_5"), 500)
        self.write("other.xml", build(OTHER), 400)
        self.write("OldVersion.xml", build(level=3), 100)
        self.write("Вложенная/MyBuild.xml", build(level=26), 200)
        found = local.lookup(NAME)
        self.assertEqual((found["match"], found["file"], found["matches"]), ("hash", "MyBuild.xml", 2))
        self.assertEqual(ET.fromstring(found["build"]).find("Build").get("level"), "26")
        self.assertNotIn("private", found["build"])
        self.assertNotIn("Import", found["build"])
        self.assertNotIn(str(self.home), str(found))
        self.assertEqual(found["digest"], hashlib.sha256(found["build"].encode()).hexdigest())
        self.assertEqual(local.lookup(NAME, found["digest"]), {**found, "build": ""})
        self.write("Вложенная/MyBuild.xml", build(level=27), 200)
        self.assertIn('level="27"', local.lookup(NAME, found["digest"])["build"])

    def test_exact_filename_only_without_a_different_identity(self):
        self.write("prefix_" + NAME + ".xml", build(None))
        self.write(NAME + ".xml", build(OTHER))
        with self.assertRaises(ValueError):
            local.lookup(NAME)
        self.write(NAME + ".xml", build(None))
        found = local.lookup(NAME)
        self.assertEqual((found["file"], found["match"], found["matches"]), (NAME + ".xml", "filename", 1))
        with self.assertRaises(ValueError):
            local.lookup(NAME.lower())

    def test_redirected_documents_and_duplicate_roots(self):
        redirected = self.docs / "Path of Building (PoE2)" / "Builds"
        self.write(redirected / "custom.xml", build())
        self.assertEqual(local.lookup(NAME)["file"], "custom.xml")
        self.write("one.xml", build())
        with patch.object(local, "_redirected_documents", return_value=self.home / "Documents"):
            self.assertEqual(local.lookup(NAME)["matches"], 1)

    def test_invalid_queries_never_touch_the_filesystem(self):
        with patch.object(local, "_saves", side_effect=AssertionError):
            for name in ("", None, [], "../Knight", "..\\Knight", "C:\\build", "N.xml",
                         "Account#1234", "A\0B", "x" * 65):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    local.lookup(name)
            for previous in (None, 42, "not-a-digest"):
                with self.assertRaises(ValueError):
                    local.lookup(NAME, previous)

    def test_no_settings_or_unrelated_paths_and_no_oversized_reads(self):
        self.write("Settings.xml", build())
        self.write("file.xml.bak", build())
        self.write(self.folder.parent / "outside.xml", build())
        self.write("large.xml", build() + (" " * local.MAX_XML))
        with patch.object(Path, "open", side_effect=AssertionError("unexpected file read")):
            with self.assertRaisesRegex(ValueError, "Builds"):
                local.lookup(NAME)

    def test_old_ambiguous_malformed_or_unsafe_xml_never_returned(self):
        self.write("old.xml", build(tree="0_5"))
        self.write("dtd.xml", "<!DOCTYPE PathOfBuilding2>" + build())
        self.write("broken.xml", build()[:-1])
        self.write("notes.xml", build(None).replace("private", HASH))
        self.write("two.xml", build().replace("<Notes>", f'<Import lastCharacterHash="{OTHER}"/><Notes>'))
        self.write("bad-active.xml", build().replace("<Tree>", '<Tree activeSpec="2">'))
        with self.assertRaisesRegex(ValueError, "1.0"):
            local.lookup(NAME)

    def test_scan_limits_fail_closed(self):
        self.write("one.xml", build())
        self.write("two.xml", build())
        for field in ("_MAX_TOTAL", "_MAX_FILES", "_MAX_ENTRIES"):
            with self.subTest(field=field), patch.object(local, field, 1):
                with self.assertRaisesRegex(ValueError, "Слишком много"):
                    local.lookup(NAME)

    def test_no_linked_files_or_subfolders(self):
        outside = self.write(self.home / "elsewhere" / "outside.xml", build())
        os.link(outside, self.folder / "hard.xml")
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside.parent), str(self.folder / "junction"))
        else:
            (self.folder / "linked.xml").symlink_to(outside)
            (self.folder / "linked").symlink_to(outside.parent, target_is_directory=True)
        with patch.object(Path, "open", side_effect=AssertionError("linked file read")):
            with self.assertRaises(ValueError):
                local.lookup(NAME)

    def test_no_linked_build_root(self):
        outside = self.write(self.home / "elsewhere" / "outside.xml", build())
        self.folder.rmdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside.parent), str(self.folder))
        else:
            self.folder.symlink_to(outside.parent, target_is_directory=True)
        with patch.object(Path, "open", side_effect=AssertionError("linked root read")):
            with self.assertRaises(ValueError):
                local.lookup(NAME)


if __name__ == "__main__":
    unittest.main()
