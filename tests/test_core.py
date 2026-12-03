"""Core functional and structural integrity tests for Scan_Files."""

from __future__ import annotations

import ast
from pathlib import Path
import string
import tempfile
import threading
import unittest

from PIL import Image

from scan_files import FolderScannerApp
from scan_files.constants import (
    ALIGN_KEYS,
    FILTER_KEYS,
    SCAN_MODE_FAST,
    SCAN_MODE_FULL,
    SEMANTIC_GROUP_ORDER,
    TREE_SORT_KEYS,
    classify_semantic_group,
    format_bytes,
    format_share_bar,
)
from scan_files.folder_tree_index import FolderTreeIndex
from scan_files.i18n import I18N, translate
from scan_files.image_analyzer import build_folder_stats, evaluate_all_images
from scan_files.scanner import ScanProgress, scan_folders_worker, verify_unchecked_worker
from scan_files.tree_serializer import build_tree_export_rows, render_tree_text
from scan_files.ui_icons import IconRegistry
from scan_files.ui_widgets import hex_to_rgba, lerp_hex_color

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestIntegrity(unittest.TestCase):
    def test_package_lazy_export(self) -> None:
        self.assertEqual(FolderScannerApp.__name__, "FolderScannerApp")

    def test_i18n_parity_placeholders_and_no_duplicate_keys(self) -> None:
        self.assertIn("zh", I18N)
        self.assertIn("en", I18N)
        self.assertEqual(set(I18N["zh"].keys()), set(I18N["en"].keys()))

        fmt = string.Formatter()
        for key in I18N["zh"]:
            zh_val = I18N["zh"][key]
            en_val = I18N["en"][key]
            self.assertTrue(isinstance(zh_val, str) and zh_val)
            self.assertTrue(isinstance(en_val, str) and en_val)
            zh_fields = sorted(f for _, f, _, _ in fmt.parse(zh_val) if f is not None)
            en_fields = sorted(f for _, f, _, _ in fmt.parse(en_val) if f is not None)
            self.assertEqual(zh_fields, en_fields, f"Placeholder mismatch for i18n key {key!r}")

        # Verify dynamic key groups exist
        for k in FILTER_KEYS:
            self.assertIn(f"filter_{k}", I18N["zh"])
        for k in ALIGN_KEYS:
            self.assertIn(f"align_{k}", I18N["zh"])
        for k in TREE_SORT_KEYS:
            self.assertIn(f"tree_sort_{k}", I18N["zh"])
        for g in SEMANTIC_GROUP_ORDER:
            self.assertIn(f"grp_{g}", I18N["zh"])

        # Verify no duplicate keys in i18n.py AST
        tree = ast.parse((REPO_ROOT / "scan_files" / "i18n.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                seen = set()
                for key_node in node.keys:
                    if isinstance(key_node, ast.Constant):
                        self.assertNotIn(key_node.value, seen, f"Duplicate dict key: {key_node.value!r}")
                        seen.add(key_node.value)

    def test_icon_handlers_cover_semantic_groups(self) -> None:
        for group in SEMANTIC_GROUP_ORDER:
            self.assertTrue(hasattr(IconRegistry, f"_draw_grp_{group}"), f"Missing icon handler for grp_{group}")

    def test_helpers(self) -> None:
        self.assertEqual(hex_to_rgba("#4F6BED"), (79, 107, 237, 255))
        self.assertEqual(hex_to_rgba("#4F6BED", 128), (79, 107, 237, 128))
        self.assertEqual(hex_to_rgba("bad", 90), (255, 255, 255, 90))
        self.assertEqual(lerp_hex_color("#000000", "#FFFFFF", 0.5), "#808080")
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(2048), "2.0 KB")
        self.assertIn("50.0%", format_share_bar(0.5))
        self.assertEqual(classify_semantic_group(".png", {".png"}, set(), set()), "images")
        self.assertEqual(classify_semantic_group(".xlsx", set(), {".xlsx"}, set()), "spreadsheets")
        self.assertEqual(classify_semantic_group(".pdf", set(), set(), set()), "documents")
        self.assertEqual(classify_semantic_group(".foo", set(), set(), {".foo"}), "custom")
        self.assertEqual(classify_semantic_group(".unknown", set(), set(), set()), "others")


class TestScanAndTreePipeline(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "empty_sub").mkdir()
        photos = self.root / "photos"
        photos.mkdir()

        # Two full-res baseline PNGs + one downscaled PNG + one 0-byte corrupt PNG + one temp file + one PDF
        for name, size in (("base_1.png", (1000, 1000)), ("base_2.png", (1000, 1000)), ("small.png", (200, 200))):
            Image.new("RGB", size, color=(64, 128, 192)).save(photos / name)
        (photos / "broken.png").write_bytes(b"")
        (photos / "Thumbs.db").write_bytes(b"temp")
        (photos / "~$draft.xlsx").write_bytes(b"temp")
        (self.root / "report.pdf").write_bytes(b"%PDF-1.4\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fast_tree_and_on_demand_verify(self) -> None:
        stop_ev = threading.Event()
        prog = ScanProgress()
        img_exts = {".png", ".jpg"}
        excel_exts = {".xlsx"}
        custom_exts: set[str] = set()

        dir_records, all_files, stopped, err = scan_folders_worker(
            [str(self.root)],
            img_exts=img_exts,
            excel_exts=excel_exts,
            custom_exts=custom_exts,
            ignore_temp=True,
            scan_mode=SCAN_MODE_FAST,
            verify_corrupt=True,
            check_compress=True,
            stop_event=stop_ev,
            is_closing=lambda: False,
            progress=prog,
        )
        self.assertIsNone(err)
        self.assertFalse(stopped)
        # Root + empty_sub + photos
        self.assertEqual(len(dir_records), 3)
        # Temp files Thumbs.db and ~$draft.xlsx ignored -> 5 real files
        self.assertEqual(len(all_files), 5)
        self.assertTrue(all(f["img_info"] is None for f in all_files))

        # On-demand verification including a nonexistent path to confirm resilient error handling
        specs = [
            (idx, f["full_path"], f["raw_ext"], f["size_bytes"])
            for idx, f in enumerate(all_files)
            if f["cat_key"] == "img"
        ]
        specs.append((999, str(self.root / "does_not_exist.png"), ".png", 123))

        updates, v_stopped, v_err = verify_unchecked_worker(
            specs,
            verify_integrity=True,
            stop_event=stop_ev,
            is_closing=lambda: False,
            on_progress=lambda *_: None,
        )
        self.assertIsNone(v_err)
        self.assertFalse(v_stopped)
        self.assertEqual(len(updates), len(specs))

    def test_full_scan_evaluation_pruning_and_serialization(self) -> None:
        stop_ev = threading.Event()
        prog = ScanProgress()
        tr = lambda k, **kw: translate("zh", k, **kw)

        dir_records, all_files, stopped, err = scan_folders_worker(
            [str(self.root)],
            img_exts={".png"},
            excel_exts={".xlsx"},
            custom_exts=set(),
            ignore_temp=True,
            scan_mode=SCAN_MODE_FULL,
            verify_corrupt=True,
            check_compress=True,
            stop_event=stop_ev,
            is_closing=lambda: False,
            progress=prog,
        )
        self.assertIsNone(err)
        self.assertFalse(stopped)

        base_map = evaluate_all_images(
            all_files,
            use_corrupt=True,
            use_compress=True,
            check_meta=False,
            res_ratio_limit=0.50,
            bpp_ratio_limit=0.35,
            lang="zh",
            tr=tr,
            fast_tree_mode=False,
        )
        by_name = {f["name"]: f for f in all_files}
        self.assertTrue(by_name["broken.png"]["is_corrupt"])
        self.assertTrue(by_name["small.png"]["is_compressed"])
        self.assertFalse(by_name["base_1.png"]["is_corrupt"])
        self.assertFalse(by_name["base_1.png"]["is_compressed"])

        stats = build_folder_stats(all_files, base_map, tr)
        self.assertEqual(len(stats), 2)  # root (has report.pdf) + photos

        idx = FolderTreeIndex()
        idx.build([str(self.root)], dir_records, all_files)
        self.assertEqual(idx.total_dirs, 3)
        self.assertEqual(idx.total_files, 5)

        pruned = idx.prune(selected_groups={"documents"})
        self.assertTrue(pruned.active)
        self.assertEqual(pruned.total_matched_files, 1)

        pruned_corrupt = idx.prune(pivot_issue_filter="corrupt")
        self.assertTrue(pruned_corrupt.active)
        self.assertEqual(pruned_corrupt.total_matched_files, 1)

        pruned_glob = idx.prune(keyword="*.pdf")
        self.assertTrue(pruned_glob.active)
        self.assertEqual(pruned_glob.total_matched_files, 1)

        tree_txt = render_tree_text(idx)
        self.assertIn("empty_sub", tree_txt)
        self.assertIn("report.pdf", tree_txt)

        csv_rows = build_tree_export_rows(idx, tr=tr)
        self.assertGreaterEqual(len(csv_rows), 8)  # 3 dirs + 5 files


if __name__ == "__main__":
    unittest.main()
