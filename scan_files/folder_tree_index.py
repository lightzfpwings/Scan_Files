"""Pure-Python logical folder tree, inverted file index, category pivot, and tree pruning engine."""

from __future__ import annotations

import fnmatch
import os
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from .constants import SEMANTIC_GROUP_ORDER


def norm_dir_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.normpath(path)))


@dataclass(slots=True)
class DirNode:
    node_id: str
    path: str
    name: str
    parent_id: str | None
    root_id: str
    depth: int
    child_dir_ids: list[str] = field(default_factory=list)
    direct_file_ids: list[int] = field(default_factory=list)

    direct_files: int = 0
    direct_bytes: int = 0
    subtree_dirs: int = 0
    subtree_files: int = 0
    subtree_bytes: int = 0
    subtree_group_counts: dict[str, int] = field(default_factory=dict)
    subtree_group_bytes: dict[str, int] = field(default_factory=dict)
    subtree_ext_counts: dict[str, int] = field(default_factory=dict)
    subtree_ext_bytes: dict[str, int] = field(default_factory=dict)
    subtree_corrupt: int = 0
    subtree_compressed: int = 0
    latest_mtime_ts: float = 0.0
    latest_mtime_str: str = "-"


@dataclass(slots=True)
class PrunedResult:
    active: bool
    kept_dir_ids: set[str]
    direct_matched_files: dict[str, list[int]]
    matched_counts: dict[str, int]
    matched_bytes: dict[str, int]
    matched_dir_hits: set[str]
    total_matched_files: int
    total_matched_bytes: int
    total_matched_dirs: int


@dataclass(slots=True)
class PivotExtStat:
    ext: str
    group: str
    count: int
    size_bytes: int


@dataclass(slots=True)
class PivotGroupStat:
    group: str
    count: int
    size_bytes: int
    exts: list[PivotExtStat]


@dataclass(slots=True)
class PivotSummary:
    scope_node_id: str | None
    scope_label: str
    total_files: int
    total_bytes: int
    corrupt_count: int
    compressed_count: int
    groups: list[PivotGroupStat]


def _match_tokens(tokens: list[str], name_lower: str, folder_lower: str) -> bool:
    """Match all space-separated tokens; tokens containing * or ? use glob matching on filename."""
    for tok in tokens:
        if "*" in tok or "?" in tok:
            if not fnmatch.fnmatchcase(name_lower, tok):
                return False
        else:
            if tok not in name_lower and tok not in folder_lower:
                return False
    return True


def _match_dir_tokens(tokens: list[str], dir_name_lower: str, path_lower: str) -> bool:
    for tok in tokens:
        if "*" in tok or "?" in tok:
            if not fnmatch.fnmatchcase(dir_name_lower, tok):
                return False
        else:
            if tok not in path_lower:
                return False
    return True


class FolderTreeIndex:
    """Single-pass logical folder tree with multi-dimensional inverted indexes and pruning."""

    def __init__(self) -> None:
        self.root_ids: list[str] = []
        self.nodes: dict[str, DirNode] = {}
        self.all_files: list[dict] = []
        self.dir_records: list[dict] = []

        # Inverted indexes: key -> list[file_id]
        self.group_to_files: dict[str, list[int]] = defaultdict(list)
        self.ext_to_files: dict[str, list[int]] = defaultdict(list)
        self.cat_to_files: dict[str, list[int]] = defaultdict(list)
        self.issue_to_files: dict[str, list[int]] = defaultdict(list)
        self.ext_to_group: dict[str, str] = {}

        self.total_dirs: int = 0
        self.total_files: int = 0
        self.total_bytes: int = 0

    def clear(self) -> None:
        self.root_ids.clear()
        self.nodes.clear()
        self.all_files = []
        self.dir_records = []
        self.group_to_files.clear()
        self.ext_to_files.clear()
        self.cat_to_files.clear()
        self.issue_to_files.clear()
        self.ext_to_group.clear()
        self.total_dirs = 0
        self.total_files = 0
        self.total_bytes = 0

    def build(
        self,
        roots: list[str],
        dir_records: list[dict],
        all_files: list[dict],
    ) -> None:
        """Assemble the folder forest, attach files, build inverted indexes, and roll up stats."""
        self.clear()
        self.all_files = all_files
        self.dir_records = dir_records

        root_key_map: dict[str, str] = {}
        for r in roots:
            norm_r = os.path.normpath(r)
            rk = norm_dir_key(norm_r)
            if rk not in root_key_map:
                root_key_map[rk] = norm_r

        # 1. Create DirNodes from recorded directory topology (preserves empty dirs)
        for rec in dir_records:
            dpath = os.path.normpath(rec["path"])
            nid = norm_dir_key(dpath)
            if nid in self.nodes:
                continue
            parent_raw = rec.get("parent")
            parent_id = norm_dir_key(parent_raw) if parent_raw else None
            root_raw = rec.get("root") or dpath
            rid = norm_dir_key(root_raw)
            depth = int(rec.get("depth", 0))
            if parent_id is None:
                display_name = dpath
                if nid not in self.root_ids:
                    self.root_ids.append(nid)
            else:
                display_name = os.path.basename(dpath) or dpath
            self.nodes[nid] = DirNode(
                node_id=nid,
                path=dpath,
                name=display_name,
                parent_id=parent_id,
                root_id=rid,
                depth=depth,
            )

        # Ensure declared roots exist even if dir_records was empty or partial
        for rk, norm_r in root_key_map.items():
            if rk not in self.nodes and os.path.exists(norm_r):
                self.nodes[rk] = DirNode(
                    node_id=rk,
                    path=norm_r,
                    name=norm_r,
                    parent_id=None,
                    root_id=rk,
                    depth=0,
                )
                if rk not in self.root_ids:
                    self.root_ids.append(rk)

        # 2. Link parent -> children
        for nid, node in self.nodes.items():
            pid = node.parent_id
            if pid and pid in self.nodes:
                self.nodes[pid].child_dir_ids.append(nid)
            elif pid is not None:
                # Orphan fallback: promote to root
                node.parent_id = None
                node.depth = 0
                node.name = node.path
                if nid not in self.root_ids:
                    self.root_ids.append(nid)

        # 3. Attach files & populate inverted indexes
        for fid, f in enumerate(all_files):
            folder_path = os.path.normpath(f["folder"])
            nid = norm_dir_key(folder_path)
            if nid not in self.nodes:
                nid = self._ensure_node_chain(folder_path, root_key_map)
            node = self.nodes[nid]
            node.direct_file_ids.append(fid)

            grp = f.get("type_group", "others")
            ext = f.get("raw_ext", "")
            cat = f.get("cat_key", "normal")

            self.group_to_files[grp].append(fid)
            self.ext_to_files[ext].append(fid)
            self.cat_to_files[cat].append(fid)
            if ext not in self.ext_to_group:
                self.ext_to_group[ext] = grp

            if f.get("is_corrupt"):
                self.issue_to_files["corrupt"].append(fid)
            if f.get("is_compressed"):
                self.issue_to_files["compressed"].append(fid)

        # 4. Bottom-up single-pass rollup (iterative by descending depth)
        self._compute_rollups()

    def _ensure_node_chain(self, folder_path: str, root_key_map: dict[str, str]) -> str:
        """Fallback helper if a file's folder was not pre-registered in dir_records."""
        chain: list[str] = []
        cur = os.path.normpath(folder_path)
        while True:
            ck = norm_dir_key(cur)
            if ck in self.nodes:
                parent_node = self.nodes[ck]
                break
            chain.append(cur)
            parent = os.path.dirname(cur)
            if not parent or parent == cur or ck in root_key_map:
                parent_node = None
                break
            cur = parent

        for path_item in reversed(chain):
            nid = norm_dir_key(path_item)
            if parent_node is None:
                node = DirNode(
                    node_id=nid,
                    path=path_item,
                    name=path_item,
                    parent_id=None,
                    root_id=nid,
                    depth=0,
                )
                self.nodes[nid] = node
                if nid not in self.root_ids:
                    self.root_ids.append(nid)
            else:
                node = DirNode(
                    node_id=nid,
                    path=path_item,
                    name=os.path.basename(path_item) or path_item,
                    parent_id=parent_node.node_id,
                    root_id=parent_node.root_id,
                    depth=parent_node.depth + 1,
                )
                self.nodes[nid] = node
                parent_node.child_dir_ids.append(nid)
            parent_node = node
        return norm_dir_key(folder_path)

    def _compute_rollups(self) -> None:
        ordered = sorted(self.nodes.values(), key=lambda n: n.depth, reverse=True)
        for node in ordered:
            d_files = len(node.direct_file_ids)
            d_bytes = 0
            g_cnt: dict[str, int] = defaultdict(int)
            g_bytes: dict[str, int] = defaultdict(int)
            e_cnt: dict[str, int] = defaultdict(int)
            e_bytes: dict[str, int] = defaultdict(int)
            bad = 0
            comp = 0
            latest_ts = 0.0
            latest_str = "-"

            for fid in node.direct_file_ids:
                f = self.all_files[fid]
                sz = f["size_bytes"]
                d_bytes += sz
                grp = f.get("type_group", "others")
                ext = f.get("raw_ext", "")
                g_cnt[grp] += 1
                g_bytes[grp] += sz
                e_cnt[ext] += 1
                e_bytes[ext] += sz
                if f.get("is_corrupt"):
                    bad += 1
                if f.get("is_compressed"):
                    comp += 1
                ts = f.get("mtime_ts", 0.0)
                if ts > latest_ts:
                    latest_ts = ts
                    latest_str = f.get("mtime", "-")

            sub_dirs = len(node.child_dir_ids)
            sub_files = d_files
            sub_bytes = d_bytes

            for cid in node.child_dir_ids:
                ch = self.nodes[cid]
                sub_dirs += ch.subtree_dirs
                sub_files += ch.subtree_files
                sub_bytes += ch.subtree_bytes
                bad += ch.subtree_corrupt
                comp += ch.subtree_compressed
                if ch.latest_mtime_ts > latest_ts:
                    latest_ts = ch.latest_mtime_ts
                    latest_str = ch.latest_mtime_str
                for k, v in ch.subtree_group_counts.items():
                    g_cnt[k] += v
                for k, v in ch.subtree_group_bytes.items():
                    g_bytes[k] += v
                for k, v in ch.subtree_ext_counts.items():
                    e_cnt[k] += v
                for k, v in ch.subtree_ext_bytes.items():
                    e_bytes[k] += v

            node.direct_files = d_files
            node.direct_bytes = d_bytes
            node.subtree_dirs = sub_dirs
            node.subtree_files = sub_files
            node.subtree_bytes = sub_bytes
            node.subtree_group_counts = dict(g_cnt)
            node.subtree_group_bytes = dict(g_bytes)
            node.subtree_ext_counts = dict(e_cnt)
            node.subtree_ext_bytes = dict(e_bytes)
            node.subtree_corrupt = bad
            node.subtree_compressed = comp
            node.latest_mtime_ts = latest_ts
            node.latest_mtime_str = latest_str

        self.total_dirs = len(self.nodes)
        self.total_files = len(self.all_files)
        self.total_bytes = sum(self.nodes[rid].subtree_bytes for rid in self.root_ids if rid in self.nodes)

    def refresh_issues(self) -> None:
        """Fast in-memory update of corrupt/compressed indexes and subtree counts."""
        self.issue_to_files.clear()
        for fid, f in enumerate(self.all_files):
            if f.get("is_corrupt"):
                self.issue_to_files["corrupt"].append(fid)
            if f.get("is_compressed"):
                self.issue_to_files["compressed"].append(fid)

        ordered = sorted(self.nodes.values(), key=lambda n: n.depth, reverse=True)
        for node in ordered:
            bad = 0
            comp = 0
            for fid in node.direct_file_ids:
                f = self.all_files[fid]
                if f.get("is_corrupt"):
                    bad += 1
                if f.get("is_compressed"):
                    comp += 1
            for cid in node.child_dir_ids:
                ch = self.nodes[cid]
                bad += ch.subtree_corrupt
                comp += ch.subtree_compressed
            node.subtree_corrupt = bad
            node.subtree_compressed = comp

    def rebuild_after_file_change(self, roots: list[str], all_files: list[dict]) -> None:
        """Rebuild cleanly after batch deletion while keeping existing directory records."""
        saved_dirs = list(self.dir_records)
        self.build(roots, saved_dirs, all_files)

    def get_pivot_summary(self, scope_node_id: str | None = None) -> PivotSummary:
        """Return category -> extension distribution for either global roots or a specific folder."""
        if scope_node_id and scope_node_id in self.nodes:
            node = self.nodes[scope_node_id]
            g_cnt = node.subtree_group_counts
            g_bytes = node.subtree_group_bytes
            e_cnt = node.subtree_ext_counts
            e_bytes = node.subtree_ext_bytes
            total_files = node.subtree_files
            total_bytes = node.subtree_bytes
            bad = node.subtree_corrupt
            comp = node.subtree_compressed
            scope_label = node.name
        else:
            scope_node_id = None
            g_cnt = defaultdict(int)
            g_bytes = defaultdict(int)
            e_cnt = defaultdict(int)
            e_bytes = defaultdict(int)
            total_files = 0
            total_bytes = 0
            bad = 0
            comp = 0
            for rid in self.root_ids:
                rn = self.nodes.get(rid)
                if not rn:
                    continue
                total_files += rn.subtree_files
                total_bytes += rn.subtree_bytes
                bad += rn.subtree_corrupt
                comp += rn.subtree_compressed
                for k, v in rn.subtree_group_counts.items():
                    g_cnt[k] += v
                for k, v in rn.subtree_group_bytes.items():
                    g_bytes[k] += v
                for k, v in rn.subtree_ext_counts.items():
                    e_cnt[k] += v
                for k, v in rn.subtree_ext_bytes.items():
                    e_bytes[k] += v
            scope_label = ""

        exts_by_group: dict[str, list[PivotExtStat]] = defaultdict(list)
        for ext, cnt in e_cnt.items():
            if cnt <= 0:
                continue
            grp = self.ext_to_group.get(ext, "others")
            exts_by_group[grp].append(
                PivotExtStat(ext=ext, group=grp, count=cnt, size_bytes=e_bytes.get(ext, 0))
            )

        groups: list[PivotGroupStat] = []
        order_idx = {g: i for i, g in enumerate(SEMANTIC_GROUP_ORDER)}
        for grp, cnt in g_cnt.items():
            if cnt <= 0:
                continue
            ext_list = sorted(exts_by_group.get(grp, []), key=lambda x: (-x.count, -x.size_bytes, x.ext))
            groups.append(PivotGroupStat(group=grp, count=cnt, size_bytes=g_bytes.get(grp, 0), exts=ext_list))

        groups.sort(key=lambda g: (-g.count, -g.size_bytes, order_idx.get(g.group, 99)))
        return PivotSummary(
            scope_node_id=scope_node_id,
            scope_label=scope_label,
            total_files=total_files,
            total_bytes=total_bytes,
            corrupt_count=bad,
            compressed_count=comp,
            groups=groups,
        )

    def prune(
        self,
        keyword: str = "",
        selected_groups: set[str] | None = None,
        selected_exts: set[str] | None = None,
        pivot_issue_filter: str | None = None,
        global_cat_filter: str = "all",
    ) -> PrunedResult:
        """Compute pruned logical subtree using inverted indexes + ancestor rollup."""
        kw = keyword.strip().lower()
        tokens = [t for t in kw.split() if t]
        sel_groups = selected_groups or set()
        sel_exts = selected_exts or set()
        has_pivot = bool(sel_groups or sel_exts or pivot_issue_filter)
        has_global_cat = bool(global_cat_filter and global_cat_filter != "all")
        active = bool(tokens or has_pivot or has_global_cat)

        if not active:
            return PrunedResult(
                active=False,
                kept_dir_ids=set(self.nodes.keys()),
                direct_matched_files={},
                matched_counts={},
                matched_bytes={},
                matched_dir_hits=set(),
                total_matched_files=self.total_files,
                total_matched_bytes=self.total_bytes,
                total_matched_dirs=self.total_dirs,
            )

        # Step 1: Narrow candidate file IDs via inverted indexes
        candidate_ids: set[int] | None = None

        if has_pivot:
            pivot_ids: set[int] = set()
            for g in sel_groups:
                pivot_ids.update(self.group_to_files.get(g, ()))
            for e in sel_exts:
                pivot_ids.update(self.ext_to_files.get(e, ()))
            if pivot_issue_filter == "all_issues":
                pivot_ids.update(self.issue_to_files.get("corrupt", ()))
                pivot_ids.update(self.issue_to_files.get("compressed", ()))
            elif pivot_issue_filter in ("corrupt", "compressed"):
                pivot_ids.update(self.issue_to_files.get(pivot_issue_filter, ()))
            candidate_ids = pivot_ids

        if has_global_cat:
            gcat_ids = self._file_ids_for_global_cat(global_cat_filter)
            candidate_ids = gcat_ids if candidate_ids is None else (candidate_ids & gcat_ids)

        if candidate_ids is None:
            iter_ids = range(len(self.all_files))
        else:
            iter_ids = sorted(candidate_ids)

        # Step 2: Apply keyword filter
        matched_fids: list[int] = []
        if tokens:
            for fid in iter_ids:
                f = self.all_files[fid]
                if _match_tokens(tokens, f["name_lower"], f["folder_lower"]):
                    matched_fids.append(fid)
        else:
            matched_fids = list(iter_ids)

        # Step 3: Upward ancestor rollup -> pruned skeleton
        kept_dir_ids: set[str] = set()
        direct_matched: dict[str, list[int]] = defaultdict(list)
        matched_counts: dict[str, int] = defaultdict(int)
        matched_bytes: dict[str, int] = defaultdict(int)
        matched_dir_hits: set[str] = set()
        total_matched_bytes = 0

        for fid in matched_fids:
            f = self.all_files[fid]
            sz = f["size_bytes"]
            total_matched_bytes += sz
            nid = norm_dir_key(f["folder"])
            if nid not in self.nodes:
                continue
            direct_matched[nid].append(fid)
            cur: str | None = nid
            while cur is not None and cur in self.nodes:
                kept_dir_ids.add(cur)
                matched_counts[cur] += 1
                matched_bytes[cur] += sz
                cur = self.nodes[cur].parent_id

        # If pure keyword search (no type/issue filter), also keep directories whose own name matches
        if tokens and not has_pivot and not has_global_cat:
            for nid, node in self.nodes.items():
                if _match_dir_tokens(tokens, node.name.lower(), node.path.lower()):
                    matched_dir_hits.add(nid)
                    cur = nid
                    while cur is not None and cur in self.nodes:
                        kept_dir_ids.add(cur)
                        cur = self.nodes[cur].parent_id

        return PrunedResult(
            active=True,
            kept_dir_ids=kept_dir_ids,
            direct_matched_files=dict(direct_matched),
            matched_counts=dict(matched_counts),
            matched_bytes=dict(matched_bytes),
            matched_dir_hits=matched_dir_hits,
            total_matched_files=len(matched_fids),
            total_matched_bytes=total_matched_bytes,
            total_matched_dirs=len(kept_dir_ids),
        )

    def _file_ids_for_global_cat(self, cat_key: str) -> set[int]:
        if cat_key == "all_issues":
            return set(self.issue_to_files.get("corrupt", ())) | set(self.issue_to_files.get("compressed", ()))
        if cat_key in ("corrupt", "compressed"):
            return set(self.issue_to_files.get(cat_key, ()))
        if cat_key == "special":
            return (
                set(self.cat_to_files.get("img", ()))
                | set(self.cat_to_files.get("excel", ()))
                | set(self.cat_to_files.get("custom", ()))
            )
        if cat_key in ("img", "excel", "custom", "normal"):
            return set(self.cat_to_files.get(cat_key, ()))
        return set(range(len(self.all_files)))

    def format_dir_dist_summary(self, node: DirNode, tr: Callable[..., str], top_k: int = 2) -> str:
        if node.subtree_files == 0:
            return tr("tree_dir_summary_empty")
        items = sorted(node.subtree_group_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
        return " · ".join(f"{tr(f'grp_{g}')} {c}" for g, c in items)
