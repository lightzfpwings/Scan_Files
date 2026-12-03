"""Tree text (Unicode box-drawing) and hierarchical CSV row serializers for FolderTreeIndex."""

from __future__ import annotations

import os
from typing import Callable

from .constants import format_bytes
from .folder_tree_index import FolderTreeIndex, PrunedResult


def render_tree_text(
    index: FolderTreeIndex,
    pruned: PrunedResult | None = None,
    start_node_id: str | None = None,
    folders_only: bool = False,
) -> str:
    """Render a Unicode logical folder tree (full, pruned, or specific subtree)."""
    is_pruned = bool(pruned and pruned.active)
    roots = [start_node_id] if (start_node_id and start_node_id in index.nodes) else list(index.root_ids)
    lines: list[str] = []

    def _walk(nid: str, prefix: str, is_last: bool, is_root: bool) -> None:
        node = index.nodes.get(nid)
        if node is None:
            return
        if is_pruned and nid not in pruned.kept_dir_ids:  # type: ignore[union-attr]
            return

        connector = "" if is_root else ("└── " if is_last else "├── ")
        if is_pruned:
            m_cnt = pruned.matched_counts.get(nid, 0)  # type: ignore[union-attr]
            m_sz = format_bytes(pruned.matched_bytes.get(nid, 0))  # type: ignore[union-attr]
            meta = f"[{m_cnt}/{node.subtree_files} | {m_sz}]"
        else:
            meta = f"[{node.subtree_files} | {format_bytes(node.subtree_bytes)}]"
        lines.append(f"{prefix}{connector}📁 {node.name}  {meta}")

        child_prefix = "" if is_root else (prefix + ("    " if is_last else "│   "))

        child_dirs = [
            cid for cid in node.child_dir_ids
            if (not is_pruned or cid in pruned.kept_dir_ids)  # type: ignore[union-attr]
        ]
        child_dirs.sort(key=lambda c: index.nodes[c].name.lower())

        if folders_only:
            child_fids: list[int] = []
        elif is_pruned:
            child_fids = sorted(
                pruned.direct_matched_files.get(nid, []),  # type: ignore[union-attr]
                key=lambda fid: index.all_files[fid]["name_lower"],
            )
        else:
            child_fids = sorted(
                node.direct_file_ids,
                key=lambda fid: index.all_files[fid]["name_lower"],
            )

        total_entries = len(child_dirs) + len(child_fids)
        for idx_i, cid in enumerate(child_dirs):
            _walk(cid, child_prefix, idx_i == total_entries - 1, False)

        base_idx = len(child_dirs)
        for f_idx, fid in enumerate(child_fids):
            f = index.all_files[fid]
            f_last = (base_idx + f_idx) == total_entries - 1
            f_conn = "└── " if f_last else "├── "
            tag = ""
            if f.get("is_corrupt"):
                tag = " [CORRUPT]"
            elif f.get("is_compressed"):
                tag = " [COMPRESSED]"
            lines.append(f"{child_prefix}{f_conn}{f['name']}  ({format_bytes(f['size_bytes'])}){tag}")

    for r_idx, rid in enumerate(roots):
        _walk(rid, "", r_idx == len(roots) - 1, True)
        if r_idx < len(roots) - 1:
            lines.append("")

    return "\n".join(lines)


def build_tree_export_rows(
    index: FolderTreeIndex,
    tr: Callable[..., str],
    pruned: PrunedResult | None = None,
    start_node_id: str | None = None,
    folders_only: bool = False,
) -> list[list]:
    """Build hierarchical flat rows suitable for CSV export."""
    is_pruned = bool(pruned and pruned.active)
    roots = [start_node_id] if (start_node_id and start_node_id in index.nodes) else list(index.root_ids)
    rows: list[list] = []

    def _visit(nid: str, base_root_path: str, base_depth: int) -> None:
        node = index.nodes.get(nid)
        if node is None:
            return
        if is_pruned and nid not in pruned.kept_dir_ids:  # type: ignore[union-attr]
            return

        rel = os.path.relpath(node.path, base_root_path)
        if rel == ".":
            rel = node.name
        m_cnt = pruned.matched_counts.get(nid, 0) if is_pruned else node.subtree_files  # type: ignore[union-attr]
        sz_b = pruned.matched_bytes.get(nid, 0) if is_pruned else node.subtree_bytes  # type: ignore[union-attr]
        issue_str = ""
        if node.subtree_corrupt and node.subtree_compressed:
            issue_str = tr("tree_issue_badge", b=node.subtree_corrupt, c=node.subtree_compressed)
        elif node.subtree_corrupt:
            issue_str = tr("tree_issue_bad", b=node.subtree_corrupt)
        elif node.subtree_compressed:
            issue_str = tr("tree_issue_comp", c=node.subtree_compressed)

        rows.append([
            node.depth - base_depth,
            tr("kind_dir"),
            node.name,
            rel,
            node.path,
            node.subtree_files,
            node.direct_files,
            m_cnt,
            format_bytes(sz_b),
            sz_b,
            index.format_dir_dist_summary(node, tr),
            issue_str,
        ])

        child_dirs = [
            cid for cid in node.child_dir_ids
            if (not is_pruned or cid in pruned.kept_dir_ids)  # type: ignore[union-attr]
        ]
        child_dirs.sort(key=lambda c: index.nodes[c].name.lower())
        for cid in child_dirs:
            _visit(cid, base_root_path, base_depth)

        if not folders_only:
            fids = (
                pruned.direct_matched_files.get(nid, [])  # type: ignore[union-attr]
                if is_pruned
                else node.direct_file_ids
            )
            for fid in sorted(fids, key=lambda i: index.all_files[i]["name_lower"]):
                f = index.all_files[fid]
                f_rel = os.path.relpath(f["full_path"], base_root_path)
                ext_lbl = f["raw_ext"] if f["raw_ext"] else tr("no_ext")
                grp_lbl = tr(f"grp_{f.get('type_group', 'others')}")
                rows.append([
                    node.depth - base_depth + 1,
                    tr("kind_file"),
                    f["name"],
                    f_rel,
                    f["full_path"],
                    1,
                    1,
                    1,
                    format_bytes(f["size_bytes"]),
                    f["size_bytes"],
                    f"{grp_lbl} ({ext_lbl})",
                    f.get("status", "-"),
                ])

    for rid in roots:
        rn = index.nodes.get(rid)
        if rn is not None:
            _visit(rid, rn.path, rn.depth)
    return rows
