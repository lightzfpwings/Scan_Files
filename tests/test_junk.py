"""Tests for junk rules, duplicate detection, report/clean pipeline and the CLI."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from scan_files.cli import main as cli_main
from scan_files.constants import SCAN_MODE_FAST
from scan_files.duplicates import duplicate_items, find_duplicates
from scan_files.junk_rules import DEFAULT_RULES, analyze_junk, expand_env, is_path_protected, load_rules
from scan_files.junk_scan import (
    clean_targets,
    compute_top_dirs,
    keep_paths_of,
    load_report,
    run_junk_scan,
    select_clean_targets,
    verify_target,
)
from scan_files.scanner import ScanProgress, scan_folders_worker

OLD = time.time() - 400 * 86400


def _scan(root: str):
    prog = ScanProgress()
    dirs, files, _stopped, err = scan_folders_worker(
        [root], img_exts=set(), excel_exts=set(), custom_exts=set(), ignore_temp=False,
        scan_mode=SCAN_MODE_FAST, verify_corrupt=False, check_compress=False,
        stop_event=threading.Event(), is_closing=lambda: False, progress=prog,
    )
    assert err is None
    return dirs, files, prog


class JunkTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "scan"
        r = self.root
        (r / "proj" / "__pycache__").mkdir(parents=True)
        (r / "proj" / "__pycache__" / "m.pyc").write_bytes(b"x" * 10)
        (r / "app" / "Cache").mkdir(parents=True)
        (r / "app" / "Cache" / "blob").write_bytes(b"c" * 50)
        (r / "empty" / "nested").mkdir(parents=True)
        (r / "keep_me" / "inner").mkdir(parents=True)  # protected empty dir
        (r / "Downloads").mkdir()
        (r / "Downloads" / "setup.exe").write_bytes(b"e" * 100)
        os.utime(r / "Downloads" / "setup.exe", (OLD, OLD))
        (r / "Downloads" / "fresh.exe").write_bytes(b"f" * 100)
        (r / "a.tmp").write_bytes(b"t")
        (r / "~$doc.docx").write_bytes(b"t")
        (r / "crash.dmp").write_bytes(b"d" * 30)
        (r / "video.mkv").write_bytes(b"v" * 4096)
        os.utime(r / "video.mkv", (OLD, OLD))
        (r / "docs").mkdir()
        (r / "docs" / "report.pdf").write_bytes(b"%PDF" + b"1" * 3000)
        (r / "fake_temp").mkdir()
        (r / "fake_temp" / "sess1").mkdir()
        (r / "fake_temp" / "sess1" / "x.bin").write_bytes(b"s" * 20)
        (r / "fake_temp" / "loose.dat").write_bytes(b"l" * 5)
        self.rules = json.loads(json.dumps(DEFAULT_RULES))
        self.rules["cache_roots"] = [str(r / "fake_temp")]
        self.rules["download_dirs"] = []
        self.rules["large_old_min_mb"] = 0.002  # ~2 KB
        self.rules["protected_paths"] = list(self.rules["protected_paths"]) + [str(r / "keep_me")]

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestJunkRules(JunkTestBase):
    def test_categories(self) -> None:
        dirs, files, _ = _scan(str(self.root))
        items = analyze_junk([str(self.root)], dirs, files, self.rules)
        by_path = {Path(it.path).relative_to(self.root).as_posix(): it for it in items}

        self.assertEqual(by_path["proj/__pycache__"].category, "cache")
        self.assertEqual(by_path["proj/__pycache__"].risk, "safe")
        self.assertEqual(by_path["app/Cache"].risk, "review")
        self.assertEqual(by_path["app/Cache"].size, 50)
        self.assertEqual(by_path["empty"].category, "empty_dir")
        self.assertNotIn("empty/nested", by_path)  # only the topmost empty dir
        self.assertNotIn("keep_me", by_path)  # protected
        self.assertEqual(by_path["Downloads/setup.exe"].category, "old_installer")
        self.assertNotIn("Downloads/fresh.exe", by_path)
        self.assertEqual(by_path["a.tmp"].category, "temp")
        self.assertEqual(by_path["~$doc.docx"].category, "temp")
        self.assertEqual(by_path["crash.dmp"].category, "log_dump")
        self.assertEqual(by_path["video.mkv"].category, "large_old")
        self.assertNotIn("docs/report.pdf", by_path)  # large but recent
        # cache root: children flagged, root itself kept
        self.assertEqual(by_path["fake_temp/sess1"].category, "cache")
        self.assertEqual(by_path["fake_temp/loose.dat"].category, "cache")
        self.assertNotIn("fake_temp", by_path)
        self.assertNotIn("fake_temp/sess1/x.bin", by_path)
        # safe items pre-selected, review items not
        self.assertTrue(by_path["a.tmp"].selected)
        self.assertFalse(by_path["crash.dmp"].selected)

    def test_cache_root_beats_broader_protection(self) -> None:
        rules = dict(self.rules)
        rules["protected_paths"] = [str(self.root)]
        dirs, files, _ = _scan(str(self.root))
        items = analyze_junk([str(self.root)], dirs, files, rules)
        paths = {Path(it.path).relative_to(self.root).as_posix() for it in items}
        self.assertEqual(paths, {"fake_temp/sess1", "fake_temp/loose.dat"})

    def test_expand_env_and_config_merge(self) -> None:
        with mock.patch.dict(os.environ, {"SF_TEST_DIR": "/x/y"}):
            self.assertEqual(expand_env("%SF_TEST_DIR%\\z"), os.path.join("/x/y", "z") if os.sep == "/" else "/x/y\\z")
        self.assertIsNone(expand_env("%SF_SURELY_UNDEFINED_VAR%\\a"))

        cfg = Path(self._tmp.name) / "rules.json"
        cfg.write_text(json.dumps({"_comment": "x", "protected_paths": ["/opt/mine"], "large_old_min_mb": 10}),
                       encoding="utf-8")
        rules, used = load_rules(str(cfg))
        self.assertEqual(used, str(cfg))
        self.assertIn("/opt/mine", rules["protected_paths"])
        self.assertIn("%WINDIR%\\System32", rules["protected_paths"])  # defaults kept
        self.assertEqual(rules["large_old_min_mb"], 10)
        with self.assertRaises(ValueError):
            load_rules(str(Path(self._tmp.name) / "missing.json"))

    def test_git_dirs_protected(self) -> None:
        (self.root / "repo" / ".git" / "objects").mkdir(parents=True)
        (self.root / "repo" / ".git" / "index.tmp").write_bytes(b"x")
        dirs, files, _ = _scan(str(self.root))
        items = analyze_junk([str(self.root)], dirs, files, self.rules)
        self.assertFalse(any(".git" in it.path for it in items))
        self.assertTrue(is_path_protected(str(self.root / "repo" / ".git" / "objects"), self.rules))


class TestDuplicates(unittest.TestCase):
    def test_find_and_keep_oldest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            data = os.urandom(300 * 1024)
            (d / "a.bin").write_bytes(data)
            (d / "b.bin").write_bytes(data)
            (d / "c.bin").write_bytes(data[:-1] + bytes([data[-1] ^ 1]))  # same size, differs at end
            (d / "small1").write_bytes(b"s" * 100)
            (d / "small2").write_bytes(b"s" * 100)
            os.utime(d / "b.bin", (OLD, OLD))
            try:
                os.link(d / "a.bin", d / "a_link.bin")  # hard link: same data, not a duplicate
            except OSError:
                pass
            _dirs, files, _ = _scan(td)
            groups = find_duplicates(files, min_size=1024)
            self.assertEqual(len(groups), 1)
            names = sorted(Path(f["full_path"]).name for f in groups[0])
            self.assertEqual(len(names), 2)
            self.assertIn("b.bin", names)
            items = duplicate_items(groups)
            keep = [it for it in items if it.keep]
            self.assertEqual(len(keep), 1)
            self.assertEqual(Path(keep[0].path).name, "b.bin")
            self.assertTrue(all(not it.selected for it in items))

            groups_small = find_duplicates(files, min_size=10)
            self.assertEqual(len(groups_small), 2)


class TestPipelineAndClean(JunkTestBase):
    def test_report_select_verify_clean(self) -> None:
        cfg = Path(self._tmp.name) / "rules.json"
        cfg.write_text(json.dumps(self.rules), encoding="utf-8")
        rep = run_junk_scan([str(self.root)], config_path=str(cfg))
        self.assertEqual(rep.config_path, str(cfg))
        out = Path(self._tmp.name) / "r.json"
        rep.save(str(out))
        data = load_report(str(out))
        self.assertIn("temp", data["summary"])
        self.assertTrue(data["top_dirs"])

        targets = select_clean_targets(data)
        self.assertTrue(targets)
        self.assertTrue(all(t["risk"] == "safe" for t in targets))
        only_temp = select_clean_targets(data, categories={"temp"})
        self.assertTrue(all(t["category"] == "temp" for t in only_temp))

        # Safety checks
        changed = next(t for t in targets if t["path"].endswith("a.tmp"))
        (self.root / "a.tmp").write_bytes(b"changed!")
        self.assertEqual(verify_target(changed, [str(self.root)], self.rules), "changed")
        self.assertEqual(verify_target({"path": str(self.root), "kind": "dir"}, [str(self.root)], self.rules),
                         "is_scan_root")
        self.assertEqual(verify_target({"path": str(self.root / "keep_me"), "kind": "dir"}, [], self.rules),
                         "protected")

        recycled: list[str] = []

        def fake_recycle(p: str):
            recycled.append(p)
            return True, "ok"

        results = clean_targets(targets, roots=[str(self.root)], rules=self.rules, recycle=fake_recycle)
        self.assertEqual(len(results), len(targets))
        self.assertNotIn(str(self.root / "a.tmp"), recycled)  # refused: modified after scan
        self.assertIn(str(self.root / "proj" / "__pycache__"), recycled)

    def test_top_dirs(self) -> None:
        dirs, files, _ = _scan(str(self.root))
        rows = compute_top_dirs([str(self.root)], dirs, files, n=3, max_depth=1)
        self.assertEqual(Path(rows[0]["path"]).name, "docs")  # 3004 B, the largest sub-folder
        self.assertTrue(rows[0]["size"] >= rows[-1]["size"])
        total_sub = sum(r["size"] for r in compute_top_dirs([str(self.root)], dirs, files, n=100, max_depth=1))
        loose = sum(f["size_bytes"] for f in files if Path(f["folder"]) == self.root)
        self.assertEqual(total_sub + loose, sum(f["size_bytes"] for f in files))

    def test_cli_junk_and_dry_run(self) -> None:
        out = Path(self._tmp.name) / "cli.json"
        cfg = Path(self._tmp.name) / "rules.json"
        cfg.write_text(json.dumps(self.rules), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_main(["--lang", "en", "junk", str(self.root), "-o", str(out), "--no-dupes", "--config", str(cfg)])
        self.assertEqual(rc, 0)
        self.assertTrue(out.is_file())
        self.assertIn("Report saved", buf.getvalue())

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch("scan_files.win_platform.move_to_recycle_bin") as mv:
            rc = cli_main(["--lang", "en", "clean", str(out), "--config", str(cfg)])
        self.assertEqual(rc, 0)
        mv.assert_not_called()
        self.assertIn("preview", buf.getvalue())
        self.assertTrue((self.root / "a.tmp").exists())


class TestRegressionsFromRealScan(JunkTestBase):
    """Issues found scanning a real D:\\Personal and %TEMP% on Windows."""

    def test_gaussian_chk_not_temp_and_empty_dirs_not_preselected(self) -> None:
        (self.root / "calc").mkdir()
        (self.root / "calc" / "S1_optfreq.chk").write_bytes(b"g" * 64)
        dirs, files, _ = _scan(str(self.root))
        items = analyze_junk([str(self.root)], dirs, files, self.rules)
        self.assertFalse(any(it.path.endswith(".chk") for it in items))
        empties = [it for it in items if it.category == "empty_dir"]
        self.assertTrue(empties)
        self.assertTrue(all(it.risk == "review" and not it.selected for it in empties))

    def test_protected_child_blocks_parent_dir_item(self) -> None:
        guarded = self.root / "tool" / "cache" / "precious"
        guarded.mkdir(parents=True)
        (guarded / "data.bin").write_bytes(b"p" * 10)
        (self.root / "tool" / "cache" / "junk.bin").write_bytes(b"j" * 10)
        (self.root / "skeleton" / "precious2").mkdir(parents=True)  # empty, but protected inside
        rules = dict(self.rules)
        rules["protected_paths"] = list(self.rules["protected_paths"]) + [str(guarded),
                                                                          str(self.root / "skeleton" / "precious2")]
        dirs, files, _ = _scan(str(self.root))
        items = analyze_junk([str(self.root)], dirs, files, rules)
        paths = {Path(it.path).relative_to(self.root).as_posix() for it in items}
        self.assertNotIn("tool/cache", paths)
        self.assertNotIn("skeleton", paths)
        self.assertFalse(any(p.startswith("tool/cache/precious") for p in paths))

        # Clean-time re-check also refuses a folder that contains a protected path.
        refusal = verify_target({"path": str(self.root / "tool" / "cache"), "kind": "dir"}, [str(self.root)], rules)
        self.assertEqual(refusal, "contains_protected")

    def test_junction_holder_not_empty_and_link_refused(self) -> None:
        (self.root / "holder").mkdir()
        dirs, files, _ = _scan(str(self.root))
        for rec in dirs:
            if Path(rec["path"]).name == "holder":
                rec["junctions"] = 1  # what the scanner records on Windows for a skipped junction
        items = analyze_junk([str(self.root)], dirs, files, self.rules)
        self.assertFalse(any(Path(it.path).name == "holder" for it in items))

        (self.root / "linkhost").mkdir()
        try:
            os.symlink(self.root / "docs", self.root / "linkhost" / "alias", target_is_directory=True)
        except (OSError, NotImplementedError):
            return
        refusal = verify_target({"path": str(self.root / "linkhost"), "kind": "dir"}, [str(self.root)], self.rules)
        self.assertEqual(refusal, "contains_link")

    def test_recent_temp_content_not_preselected(self) -> None:
        old_dir = self.root / "fake_temp" / "old_sess"
        old_dir.mkdir()
        (old_dir / "o.bin").write_bytes(b"o")
        os.utime(old_dir / "o.bin", (OLD, OLD))
        os.utime(old_dir, (OLD, OLD))
        (self.root / "fake_temp" / "new_empty").mkdir()  # empty but just created
        deep = self.root / "fake_temp" / "old_sess" / "pkg" / "__pycache__"
        deep.mkdir(parents=True)
        (deep / "m.pyc").write_bytes(b"c")
        dirs, files, _ = _scan(str(self.root))
        items = {Path(it.path).name: it for it in analyze_junk([str(self.root)], dirs, files, self.rules)}
        self.assertFalse(items["new_empty"].selected)
        self.assertEqual(items["new_empty"].reason, "cache_root_recent")
        # old_sess now holds a fresh file -> the whole folder is recent
        self.assertFalse(items["old_sess"].selected)
        self.assertEqual(items["sess1"].reason, "cache_root_recent")
        self.assertFalse(items["sess1"].selected)
        self.assertFalse(items["loose.dat"].selected)

    def test_old_temp_content_preselected(self) -> None:
        old_dir = self.root / "fake_temp" / "old_sess"
        old_dir.mkdir()
        (old_dir / "o.bin").write_bytes(b"o")
        os.utime(old_dir / "o.bin", (OLD, OLD))
        os.utime(old_dir, (OLD, OLD))
        dirs, files, _ = _scan(str(self.root))
        # utime() refreshes ctime on POSIX, so evaluate "3 days later" to make the content old everywhere.
        later = time.time() + 3 * 86400
        items = {Path(it.path).name: it for it in analyze_junk([str(self.root)], dirs, files, self.rules, now=later)}
        self.assertTrue(items["old_sess"].selected)

    def test_freshly_copied_old_file_not_preselected(self) -> None:
        # e.g. a DLL extracted into %TEMP% today that keeps its original (old) modification time
        copied = self.root / "fake_temp" / "shell32.dll"
        copied.write_bytes(b"MZ" * 10)
        os.utime(copied, (OLD, OLD))
        dirs, files, _ = _scan(str(self.root))
        rec = next(f for f in files if f["name"] == "shell32.dll")
        self.assertGreater(rec["ctime_ts"], OLD + 86400)
        items = {Path(it.path).name: it for it in analyze_junk([str(self.root)], dirs, files, self.rules)}
        self.assertEqual(items["shell32.dll"].reason, "cache_root_recent")
        self.assertFalse(items["shell32.dll"].selected)

    def test_recent_pycache_below_cache_root_tainted_child(self) -> None:
        # A cache-root child that cannot be flagged whole (holds a junction) -> deeper items evaluated alone
        host = self.root / "fake_temp" / "host"
        (host / "__pycache__").mkdir(parents=True)
        (host / "__pycache__" / "x.pyc").write_bytes(b"c")
        (host / "f.tmp").write_bytes(b"t")
        dirs, files, _ = _scan(str(self.root))
        for rec in dirs:
            if Path(rec["path"]).name == "host":
                rec["junctions"] = 1
        items = {Path(it.path).name: it for it in analyze_junk([str(self.root)], dirs, files, self.rules)}
        self.assertNotIn("host", items)
        self.assertEqual(items["__pycache__"].reason, "cache_root_recent")
        self.assertFalse(items["__pycache__"].selected)
        self.assertFalse(items["f.tmp"].selected)


class TestReviewRound(JunkTestBase):
    """Second review pass before publishing."""

    def test_unreadable_child_taints_parent(self) -> None:
        (self.root / "looks_empty").mkdir()
        dirs, files, _ = _scan(str(self.root))
        for rec in dirs:
            if Path(rec["path"]).name == "looks_empty":
                rec["unreadable"] = 1  # what the scanner records when a child folder cannot be opened
        items = analyze_junk([str(self.root)], dirs, files, self.rules)
        self.assertFalse(any(Path(it.path).name == "looks_empty" for it in items))

    def test_empty_dir_refused_if_files_appeared(self) -> None:
        item = {"path": str(self.root / "empty"), "kind": "dir", "category": "empty_dir"}
        (self.root / "empty" / "nested" / "Thumbs.db").write_bytes(b"x")
        self.assertIsNone(verify_target(item, [str(self.root)], self.rules))
        (self.root / "empty" / "nested" / "new_report.docx").write_bytes(b"x")
        self.assertEqual(verify_target(item, [str(self.root)], self.rules), "changed")

    def test_duplicate_copy_needs_kept_copy(self) -> None:
        data = os.urandom(4096)
        keep = self.root / "keep.bin"
        dup = self.root / "dup.bin"
        keep.write_bytes(data)
        dup.write_bytes(data)
        st = os.stat(dup)
        keep_item = {"category": "duplicate", "group": 1, "keep": True, "path": str(keep), "size": 4096}
        dup_item = {"category": "duplicate", "group": 1, "keep": False, "path": str(dup), "size": 4096,
                    "kind": "file", "mtime": st.st_mtime}
        kp = keep_paths_of([keep_item, dup_item])
        self.assertIsNone(verify_target(dup_item, [], self.rules, keep_paths=kp))
        self.assertEqual(verify_target(keep_item, [], self.rules, keep_paths=kp), "is_kept_copy")
        self.assertEqual(verify_target(dup_item, [], self.rules, keep_paths={}), "keep_missing")
        keep.unlink()
        self.assertEqual(verify_target(dup_item, [], self.rules, keep_paths=kp), "keep_missing")

    def test_cli_include_unselected_requires_category(self) -> None:
        out = Path(self._tmp.name) / "r.json"
        cfg = Path(self._tmp.name) / "rules.json"
        cfg.write_text(json.dumps(self.rules), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            cli_main(["junk", str(self.root), "-o", str(out), "--no-dupes", "--config", str(cfg)])
            rc = cli_main(["clean", str(out), "--include-unselected", "--config", str(cfg)])
        self.assertEqual(rc, 2)


@unittest.skipUnless(os.name == "nt", "real Recycle Bin test runs on Windows only")
class TestRealRecycleBin(unittest.TestCase):
    """Calls the real Windows Recycle Bin (regression: ctypes argtypes clash with Send2Trash)."""

    def test_recycle_file_and_folder(self) -> None:
        import send2trash  # noqa: F401  (imported first, as in the app, to reproduce the clash)
        from scan_files.win_platform import move_to_recycle_bin

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "sf_recycle_test.tmp"
            f.write_bytes(b"x")
            d = Path(td) / "sf_recycle_dir"
            (d / "sub").mkdir(parents=True)
            (d / "sub" / "a.txt").write_bytes(b"y")
            ok, msg = move_to_recycle_bin(str(f), lang="en")
            self.assertTrue(ok, msg)
            self.assertFalse(f.exists())
            ok, msg = move_to_recycle_bin(str(d), lang="en")
            self.assertTrue(ok, msg)
            self.assertFalse(d.exists())


class TestScannerSafety(unittest.TestCase):
    def test_symlinked_dir_not_followed_and_unreadable_counted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "real").mkdir()
            (d / "real" / "f.bin").write_bytes(b"x" * 10)
            try:
                os.symlink(d / "real", d / "alias", target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not available")
            dirs, files, prog = _scan(td)
            self.assertEqual(sum(1 for f in files if f["name"] == "f.bin"), 1)

            if os.name != "nt" and os.geteuid() != 0:
                locked = d / "locked"
                locked.mkdir()
                locked.chmod(0)
                try:
                    _dirs, _files, prog = _scan(td)
                    self.assertEqual(prog.skipped_dirs, 1)
                finally:
                    locked.chmod(0o755)


if __name__ == "__main__":
    unittest.main()
