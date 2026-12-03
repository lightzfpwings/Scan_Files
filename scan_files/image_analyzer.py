"""Intra-folder image compression baseline analysis and flat folder summary aggregation."""

from __future__ import annotations

from typing import Callable

from .constants import EXIF_CAPABLE_GROUPS
from .image_inspector import HAS_PILLOW, percentile_item


def evaluate_all_images(
    all_files: list[dict],
    *,
    use_corrupt: bool,
    use_compress: bool,
    check_meta: bool,
    res_ratio_limit: float,
    bpp_ratio_limit: float,
    lang: str,
    tr: Callable[..., str],
    fast_tree_mode: bool = False,
) -> dict[str, str]:
    """Evaluate corruption and intra-folder compression flags in-memory; return folder baseline map."""
    dir_intact_rasters: dict[str, list[dict]] = {}

    for f in all_files:
        f["category_label"] = tr(f"cat_{f['cat_key']}")
        f["ext_label"] = f["raw_ext"] if f["raw_ext"] else tr("no_ext")
        f["is_corrupt"] = False
        f["is_compressed"] = False

        if f["cat_key"] != "img":
            f["res_str"] = "-"
            f["base_res_str"] = "-"
            f["meta_str"] = "-"
            f["status"] = "-"
            continue

        inf = f.get("img_info")
        if not inf:
            f["res_str"] = "-"
            f["base_res_str"] = "-"
            f["meta_str"] = "-"
            f["status"] = tr("tree_fast_skipped_status") if fast_tree_mode else "-"
            continue

        if use_corrupt and inf["raw_corrupt"] and inf["corrupt_code"]:
            c_key, c_kw = inf["corrupt_code"]
            f["is_corrupt"] = True
            f["res_str"] = f"{inf['w']}x{inf['h']}" if inf["w"] > 0 and inf["h"] > 0 else tr("unparsed_res")
            f["base_res_str"] = "-"
            f["meta_str"] = "-"
            f["status"] = tr(c_key, **c_kw)
            continue

        if inf["is_vector"]:
            f["res_str"] = tr("vec_res")
            f["base_res_str"] = "-"
            f["meta_str"] = "SVG"
            if inf["skip_code"]:
                s_key, s_kw = inf["skip_code"]
                f["status"] = tr(s_key, **s_kw)
            else:
                f["status"] = tr("vec_status_ok" if use_corrupt else "vec_status_unchecked")
            continue

        if not inf["valid_metrics"] or inf["pixels"] <= 0:
            f["res_str"] = f"{inf['w']}x{inf['h']}" if inf["w"] > 0 and inf["h"] > 0 else tr("unparsed_res")
            f["base_res_str"] = "-"
            f["meta_str"] = "-"
            if inf["skip_code"]:
                s_key, s_kw = inf["skip_code"]
                f["status"] = tr(s_key, **s_kw)
            elif inf["raw_corrupt"] and not use_corrupt:
                f["status"] = tr("status_corrupt_off")
            else:
                f["status"] = tr("skip_plugin")
            continue

        f["res_str"] = f"{inf['w']}x{inf['h']}"
        exif_desc = (
            tr("exif_n", n=inf["exif_count"])
            if (HAS_PILLOW and inf["has_exif"])
            else (tr("exif_yes") if inf["has_exif"] else tr("exif_no"))
        )
        icc_desc = " | ICC" if inf["has_icc"] else ""
        f["meta_str"] = f"{inf['bpp']:.2f} bpp | {exif_desc}{icc_desc}"

        dir_intact_rasters.setdefault(f["folder"], []).append(f)

    dir_base_res_map: dict[str, str] = {}
    sep = "；" if lang == "zh" else "; "

    for folder, imgs in dir_intact_rasters.items():
        n = len(imgs)
        if not use_compress:
            for f in imgs:
                f["base_res_str"] = "-"
                f["status"] = tr("status_img_intact") if use_corrupt else tr("status_img_detected", res=f["res_str"])
            continue

        if n < 2:
            only_res = imgs[0]["res_str"]
            dir_base_res_map[folder] = only_res
            imgs[0]["base_res_str"] = only_res
            imgs[0]["status"] = tr("single_raster")
            continue

        sorted_by_px = sorted(imgs, key=lambda x: x["img_info"]["pixels"])
        ref_img = percentile_item(sorted_by_px, 0.75)
        base_px = ref_img["img_info"]["pixels"]
        base_res_str = f"{ref_img['img_info']['w']}x{ref_img['img_info']['h']}"
        dir_base_res_map[folder] = base_res_str

        ext_groups: dict[str, list[dict]] = {}
        for x in imgs:
            ext_groups.setdefault(x["img_info"]["ext_group"], []).append(x)

        group_baselines = {}
        for g_ext, g_items in ext_groups.items():
            n_g = len(g_items)
            maj_thresh = (n_g + 1) // 2

            base_bpp = (
                percentile_item(sorted(x["img_info"]["bpp"] for x in g_items), 0.75)
                if n_g >= 2
                else None
            )

            exif_peers = [x for x in g_items if x["img_info"]["has_exif"]]
            base_exif_cnt = (
                percentile_item(sorted(x["img_info"]["exif_count"] for x in exif_peers), 0.75)
                if exif_peers
                else 0
            )
            group_has_exif = (
                g_ext in EXIF_CAPABLE_GROUPS
                and n_g >= 2
                and len(exif_peers) >= maj_thresh
                and (not HAS_PILLOW or n_g >= 3 or base_exif_cnt >= 4)
            )

            icc_cnt = sum(1 for x in g_items if x["img_info"]["has_icc"])
            strong_icc = n_g >= 3 and (icc_cnt / n_g) >= 0.70
            mod_icc = n_g >= 2 and icc_cnt >= maj_thresh

            q_list = sorted(x["img_info"]["q_step"] for x in g_items if x["img_info"]["q_step"] is not None)
            base_q_step = percentile_item(q_list, 0.25) if len(q_list) >= 2 else None
            group_baselines[g_ext] = (base_bpp, group_has_exif, base_exif_cnt, strong_icc, mod_icc, base_q_step)

        for f in imgs:
            inf = f["img_info"]
            f["base_res_str"] = base_res_str
            reasons = []

            px_ratio = inf["pixels"] / base_px if base_px > 0 else 1.0
            if px_ratio < res_ratio_limit:
                reasons.append(tr("rsn_low_res", pct=px_ratio * 100, base=base_res_str))

            base_bpp, group_has_exif, base_exif_cnt, strong_icc, mod_icc, base_q_step = group_baselines[inf["ext_group"]]

            if check_meta and group_has_exif:
                if not inf["has_exif"]:
                    if HAS_PILLOW and base_exif_cnt > 1:
                        reasons.append(tr("rsn_exif_zero_pil", cnt=base_exif_cnt))
                    else:
                        reasons.append(tr("rsn_exif_zero_std"))
                elif HAS_PILLOW and base_exif_cnt >= 6 and inf["exif_count"] <= max(2, int(base_exif_cnt * 0.25)):
                    reasons.append(tr("rsn_exif_part", cur=inf["exif_count"], cnt=base_exif_cnt))

            if base_q_step is not None and inf["q_step"] is not None:
                if inf["q_step"] >= max(20.0, base_q_step * 2.2):
                    reasons.append(tr("rsn_jpeg_q", q=inf["q_step"], bq=base_q_step))
                elif (
                    inf["q_step"] > max(12.0, base_q_step * 1.35)
                    and bpp_ratio_limit > 0
                    and base_bpp
                    and base_bpp > 0
                ):
                    bpp_ratio = inf["bpp"] / base_bpp
                    if bpp_ratio < bpp_ratio_limit and inf["bpp"] < 1.8:
                        reasons.append(tr("rsn_low_bpp", bpp=inf["bpp"], bbpp=base_bpp))
            elif bpp_ratio_limit > 0 and base_bpp and base_bpp > 0:
                bpp_ratio = inf["bpp"] / base_bpp
                if bpp_ratio < bpp_ratio_limit and inf["bpp"] < 1.8:
                    reasons.append(tr("rsn_low_bpp", bpp=inf["bpp"], bbpp=base_bpp))

            if check_meta and not inf["has_icc"]:
                if strong_icc or (mod_icc and bool(reasons)):
                    reasons.append(tr("rsn_icc_lost"))

            if reasons:
                f["is_compressed"] = True
                f["status"] = tr("status_comp_prefix") + sep.join(reasons)
            else:
                f["is_compressed"] = False
                norm_key = "status_normal_both" if use_corrupt else "status_normal_comp"
                f["status"] = tr(norm_key, base=base_res_str)

    return dir_base_res_map


def build_folder_stats(
    all_files: list[dict],
    dir_base_res_map: dict[str, str],
    tr: Callable[..., str],
) -> list[dict]:
    """Aggregate flat per-folder summary rows for the Folder Summary tab."""
    grouped = {}
    for f in all_files:
        dpath = f["folder"]
        if dpath not in grouped:
            grouped[dpath] = {
                "folder": dpath,
                "folder_lower": f["folder_lower"],
                "names_list": [],
                "total": 0,
                "img": 0,
                "corrupt": 0,
                "compressed": 0,
                "base_res": dir_base_res_map.get(dpath, "-"),
                "excel": 0,
                "custom": 0,
                "corrupt_samples": [],
                "compress_samples": [],
                "special_samples": [],
            }
        g = grouped[dpath]
        g["total"] += 1
        g["names_list"].append(f["name_lower"])

        ck = f["cat_key"]
        if ck == "img":
            g["img"] += 1
            if f["is_corrupt"]:
                g["corrupt"] += 1
                if len(g["corrupt_samples"]) < 3:
                    g["corrupt_samples"].append(tr("sample_corrupt_tag", name=f["name"]))
            elif f["is_compressed"]:
                g["compressed"] += 1
                if len(g["compress_samples"]) < 3:
                    g["compress_samples"].append(tr("sample_comp_tag", res=f["res_str"], name=f["name"]))
            elif len(g["special_samples"]) < 4:
                g["special_samples"].append(f["name"])
        elif ck == "excel":
            g["excel"] += 1
            if len(g["special_samples"]) < 4:
                g["special_samples"].append(f["name"])
        elif ck == "custom":
            g["custom"] += 1
            if len(g["special_samples"]) < 4:
                g["special_samples"].append(f["name"])

    stats = []
    for g in grouped.values():
        special_total = g["img"] + g["excel"] + g["custom"]
        combined_samples = (g["corrupt_samples"] + g["compress_samples"] + g["special_samples"])[:5]
        sample_text = ", ".join(combined_samples)
        if special_total > len(combined_samples):
            sample_text += tr("sample_more", total=special_total)
        stats.append({
            "folder": g["folder"],
            "folder_lower": g["folder_lower"],
            "names_blob": " ".join(g["names_list"]),
            "total": g["total"],
            "img": g["img"],
            "corrupt": g["corrupt"],
            "compressed": g["compressed"],
            "base_res": g["base_res"],
            "excel": g["excel"],
            "custom": g["custom"],
            "special_total": special_total,
            "samples": sample_text,
        })
    return stats
