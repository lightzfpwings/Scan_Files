"""Command-line interface (no GUI):

  python -m scan_files junk  D:\\ C:\\Users\\me  [-o report.json] [--no-dupes] [--config rules.json]
  python -m scan_files clean report.json [--category temp,cache] [--apply] [--yes]
  python -m scan_files top   D:\\ [-n 30] [--depth 2]

`junk` only writes a report. `clean` is a dry run unless --apply is given, only touches items
marked "selected": true in the report (edit the JSON to change the selection), re-checks every
item before acting, and only ever moves things to the Recycle Bin.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import os
import sys
import threading
import time
import unicodedata

from .constants import format_bytes
from .i18n import translate
from .junk_rules import JUNK_CATEGORIES, load_rules

_lang = "zh"


def tr(key: str, **kw) -> str:
    return translate(_lang, key, **kw)


def _out(s: str = "") -> None:
    print(s, flush=True)


def _fix_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _cat_label(cat: str) -> str:
    return tr(f"jk_cat_{cat}")


def _pad(text: str, width: int) -> str:
    """Left-justify accounting for double-width CJK characters."""
    w = sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)
    return text + " " * max(0, width - w)


def _phase_printer():
    last = [0.0]

    def on_phase(phase: str, done: int, total: int) -> None:
        now = time.monotonic()
        if phase == "scan":
            _out(tr("cli_phase_scan"))
        elif phase == "analyze":
            _out(tr("cli_phase_analyze", dirs=done, files=total))
        elif phase == "dupes" and (now - last[0] > 2 or done == total):
            last[0] = now
            _out(tr("cli_phase_dupes", done=done, total=total))

    return on_phase


def cmd_junk(args) -> int:
    from .junk_scan import run_junk_scan

    roots = [os.path.abspath(r) for r in args.roots]
    for r in roots:
        if not os.path.isdir(r):
            _out(tr("cli_err_not_dir", path=r))
            return 2
    stop = threading.Event()
    t0 = time.monotonic()
    try:
        rep = run_junk_scan(
            roots, config_path=args.config, find_dupes=not args.no_dupes,
            stop_event=stop, on_phase=_phase_printer(), top_n=args.top,
        )
    except KeyboardInterrupt:
        stop.set()
        _out(tr("cli_interrupted"))
        return 130
    except ValueError as exc:
        _out(str(exc))
        return 2

    out_path = args.output or f"junk_report_{datetime.now():%Y%m%d_%H%M%S}.json"
    rep.save(out_path)
    d = rep.to_dict()

    _out()
    _out(tr("cli_scan_done", dirs=rep.dirs, files=rep.files, size=format_bytes(rep.total_bytes),
            sec=time.monotonic() - t0))
    if rep.config_path:
        _out(tr("cli_config_used", path=rep.config_path))
    if rep.skipped_dirs or rep.skipped_files or rep.junctions:
        _out(tr("cli_skipped", dirs=rep.skipped_dirs, files=rep.skipped_files, junc=rep.junctions))

    _out()
    _out(tr("cli_summary_hdr"))
    sel_n = sel_b = 0
    for it in rep.items:
        if it.selected and not it.keep:
            sel_n += 1
            sel_b += it.size
    for cat in JUNK_CATEGORIES:
        s = d["summary"].get(cat)
        if s:
            _out(f"  {_pad(_cat_label(cat), 16)} {s['count']:>7}   {format_bytes(s['bytes']):>10}")
    if not d["summary"]:
        _out("  " + tr("cli_no_junk"))
    _out(tr("cli_selected_safe", n=sel_n, size=format_bytes(sel_b)))

    biggest = sorted((it for it in rep.items if not it.keep), key=lambda it: it.size, reverse=True)[: args.show]
    if biggest:
        _out()
        _out(tr("cli_biggest_hdr", n=len(biggest)))
        for it in biggest:
            mark = "*" if it.selected else " "
            _out(f" {mark} {format_bytes(it.size):>10}  [{_cat_label(it.category)}] {it.path}")

    if rep.top_dirs:
        _out()
        _out(tr("cli_top_hdr", n=min(10, len(rep.top_dirs))))
        for row in rep.top_dirs[:10]:
            _out(f"   {format_bytes(row['size']):>10}  {row['path']}")

    _out()
    _out(tr("cli_report_saved", path=os.path.abspath(out_path)))
    _out(tr("cli_next_step", path=out_path))
    return 0


def cmd_clean(args) -> int:
    from .junk_scan import clean_targets, keep_paths_of, load_report, select_clean_targets
    from .win_platform import move_to_recycle_bin

    try:
        report = load_report(args.report)
        rules, _used = load_rules(args.config or report.get("config_path") or None)
    except (OSError, ValueError) as exc:
        _out(str(exc))
        return 2

    cats = None
    if args.category:
        cats = {c.strip() for c in args.category.split(",") if c.strip()}
        bad = cats - set(JUNK_CATEGORIES)
        if bad:
            _out(tr("cli_err_category", cats=", ".join(sorted(bad)), valid=", ".join(JUNK_CATEGORIES)))
            return 2
    if args.include_unselected and not cats:
        _out(tr("cli_err_unselected_needs_cat"))
        return 2
    targets = select_clean_targets(report, categories=cats, use_selected=not args.include_unselected)
    total_b = sum(int(t.get("size", 0)) for t in targets)
    _out(tr("cli_clean_plan", n=len(targets), size=format_bytes(total_b)))
    for t in targets[: args.show]:
        _out(f"   {format_bytes(int(t.get('size', 0))):>10}  [{_cat_label(t['category'])}] {t['path']}")
    if len(targets) > args.show:
        _out("   " + tr("cli_more", n=len(targets) - args.show))
    if not targets:
        return 0
    if not args.apply:
        _out()
        _out(tr("cli_dry_run_hint"))
        return 0
    if not args.yes:
        try:
            ans = input(tr("cli_confirm", n=len(targets))).strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            _out(tr("cli_cancelled"))
            return 1

    def on_item(i: int, n: int, res) -> None:
        if not res.ok:
            _out(f"   ✗ {res.path}: {tr('jk_refuse_' + res.message) if res.message in _REFUSALS else res.message}")
        elif i % 50 == 0 or i == n:
            _out(tr("cli_clean_progress", i=i, n=n))

    results = clean_targets(
        targets, roots=report.get("roots", []), rules=rules,
        recycle=lambda p: move_to_recycle_bin(p, lang=_lang), on_item=on_item,
        keep_paths=keep_paths_of(report.get("items", [])),
    )
    ok = [r for r in results if r.ok]
    _out(tr("cli_clean_done", ok=len(ok), size=format_bytes(sum(r.size for r in ok)), fail=len(results) - len(ok)))
    return 0 if len(ok) == len(results) else 1


_REFUSALS = {"is_scan_root", "is_drive_root", "protected", "missing", "changed", "contains_protected",
             "contains_link", "unreadable", "is_kept_copy", "keep_missing"}


def cmd_top(args) -> int:
    from .constants import SCAN_MODE_FAST
    from .junk_scan import compute_top_dirs
    from .scanner import ScanProgress, scan_folders_worker

    roots = [os.path.abspath(r) for r in args.roots]
    prog = ScanProgress()
    _out(tr("cli_phase_scan"))
    dir_records, all_files, _s, err = scan_folders_worker(
        roots, img_exts=set(), excel_exts=set(), custom_exts=set(), ignore_temp=False,
        scan_mode=SCAN_MODE_FAST, verify_corrupt=False, check_compress=False,
        stop_event=threading.Event(), is_closing=lambda: False, progress=prog,
    )
    if err is not None:
        _out(str(err))
        return 2
    rows = compute_top_dirs(roots, dir_records, all_files, n=args.n, max_depth=args.depth)
    total = sum(f["size_bytes"] for f in all_files)
    _out(tr("cli_scan_done_short", dirs=len(dir_records), files=len(all_files), size=format_bytes(total)))
    if prog.skipped_dirs or prog.junctions:
        _out(tr("cli_skipped", dirs=prog.skipped_dirs, files=prog.skipped_files, junc=prog.junctions))
    for row in rows:
        share = (row["size"] / total * 100) if total else 0
        indent = "  " * (row["depth"] - 1)
        _out(f"  {format_bytes(row['size']):>10} {share:5.1f}%  {indent}{row['path']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scan_files", description="Scan_Files command line (junk scan / clean / top)")
    from . import __version__

    p.add_argument("--version", action="version", version=f"Scan_Files {__version__}")
    p.add_argument("--lang", choices=["zh", "en"], default="zh")
    sub = p.add_subparsers(dest="cmd", required=True)

    j = sub.add_parser("junk", help="scan folders and write a junk report (never deletes)")
    j.add_argument("roots", nargs="+")
    j.add_argument("-o", "--output", help="report path (.json)")
    j.add_argument("--config", help="junk rules JSON")
    j.add_argument("--no-dupes", action="store_true", help="skip duplicate detection")
    j.add_argument("--top", type=int, default=20, help="number of largest folders in the report")
    j.add_argument("--show", type=int, default=15, help="largest items to print")
    j.set_defaults(func=cmd_junk)

    c = sub.add_parser("clean", help="move selected report items to the Recycle Bin (dry run by default)")
    c.add_argument("report")
    c.add_argument("--category", help="comma separated: " + ",".join(JUNK_CATEGORIES))
    c.add_argument("--include-unselected", action="store_true", help="ignore the 'selected' flag (use with --category)")
    c.add_argument("--config", help="junk rules JSON (protected list is re-checked)")
    c.add_argument("--apply", action="store_true", help="actually move items to the Recycle Bin")
    c.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    c.add_argument("--show", type=int, default=20)
    c.set_defaults(func=cmd_clean)

    t = sub.add_parser("top", help="print the largest folders")
    t.add_argument("roots", nargs="+")
    t.add_argument("-n", type=int, default=30)
    t.add_argument("--depth", type=int, default=2)
    t.set_defaults(func=cmd_top)
    return p


def main(argv: list[str] | None = None) -> int:
    global _lang
    _fix_stdout()
    args = build_parser().parse_args(argv)
    _lang = args.lang
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
