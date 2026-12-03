"""Image integrity verification, metadata extraction (Pillow + stdlib fallback), and sort helpers."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET

from .constants import PIL_FORMAT_TO_GROUP

try:
    from PIL import Image, ImageFile, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = 300_000_000
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    Image.init()
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    PIL_SUPPORTED_EXTS = {ext.lower() for ext in Image.registered_extensions().keys()}
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False
    PIL_SUPPORTED_EXTS = set()


def is_real_os_io_error(exc: BaseException) -> bool:
    """Distinguish OS-level disk/network I/O errors from Pillow stream truncation errors."""
    return isinstance(exc, OSError) and (
        exc.errno is not None or getattr(exc, "winerror", None) is not None
    )


def format_exc_detail(exc: BaseException, limit: int = 34) -> str:
    msg = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    return msg[:limit]


def _parse_header_stdlib(full_path: str, size_bytes: int) -> dict | None:
    """Pure-stdlib parser for PNG/JPEG/GIF/BMP/WebP dimensions, EXIF, and ICC flags."""
    if size_bytes < 16:
        return None

    try:
        with open(full_path, "rb") as fp:
            head = fp.read(32)

            # 1. PNG
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                fp.seek(8)
                w = h = 0
                has_exif = False
                has_icc = False
                while True:
                    chunk_hdr = fp.read(8)
                    if len(chunk_hdr) < 8:
                        break
                    length, ctype = struct.unpack(">I4s", chunk_hdr)
                    if ctype == b"IHDR" and length >= 8:
                        ihdr = fp.read(8)
                        if len(ihdr) < 8:
                            break
                        w, h = struct.unpack(">II", ihdr)
                        fp.seek(length - 8 + 4, 1)
                    elif ctype == b"eXIf":
                        has_exif = length > 8
                        fp.seek(length + 4, 1)
                    elif ctype == b"iCCP":
                        has_icc = True
                        fp.seek(length + 4, 1)
                    elif ctype == b"IEND":
                        break
                    else:
                        fp.seek(length + 4, 1)
                if w > 0 and h > 0:
                    return {
                        "w": w,
                        "h": h,
                        "has_exif": has_exif,
                        "exif_count": 1 if has_exif else 0,
                        "has_icc": has_icc,
                        "q_step": None,
                    }
                return None

            # 2. JPEG
            if head.startswith(b"\xff\xd8\xff"):
                fp.seek(2)
                w = h = 0
                has_exif = False
                has_icc = False
                sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
                while True:
                    b = fp.read(1)
                    if not b:
                        break
                    if b != b"\xff":
                        continue
                    while b == b"\xff":
                        b = fp.read(1)
                    if not b:
                        break
                    marker = b[0]
                    if marker in {0xD8, 0xD9, 0x01} or (0xD0 <= marker <= 0xD7):
                        continue
                    if marker == 0xDA:
                        break
                    len_bytes = fp.read(2)
                    if len(len_bytes) < 2:
                        break
                    seg_len = struct.unpack(">H", len_bytes)[0]
                    if seg_len < 2:
                        break
                    payload_len = seg_len - 2

                    if marker == 0xE1 and payload_len >= 6:
                        sig = fp.read(6)
                        if len(sig) < 6:
                            break
                        if sig == b"Exif\x00\x00" and payload_len > 26:
                            has_exif = True
                        fp.seek(payload_len - 6, 1)
                    elif marker == 0xE2 and payload_len >= 12:
                        sig = fp.read(12)
                        if len(sig) < 12:
                            break
                        if sig == b"ICC_PROFILE\x00":
                            has_icc = True
                        fp.seek(payload_len - 12, 1)
                    elif marker in sof_markers and payload_len >= 5:
                        sof = fp.read(5)
                        if len(sof) < 5:
                            break
                        _, h, w = struct.unpack(">BHH", sof)
                        fp.seek(payload_len - 5, 1)
                    else:
                        fp.seek(payload_len, 1)

                if w > 0 and h > 0:
                    return {
                        "w": w,
                        "h": h,
                        "has_exif": has_exif,
                        "exif_count": 1 if has_exif else 0,
                        "has_icc": has_icc,
                        "q_step": None,
                    }
                return None

            # 3. GIF
            if head.startswith((b"GIF87a", b"GIF89a")) and len(head) >= 10:
                w, h = struct.unpack("<HH", head[6:10])
                if w > 0 and h > 0:
                    return {"w": w, "h": h, "has_exif": False, "exif_count": 0, "has_icc": False, "q_step": None}

            # 4. BMP
            if head.startswith(b"BM") and len(head) >= 26:
                dib_size = struct.unpack("<I", head[14:18])[0]
                if dib_size == 12 and size_bytes >= 26:
                    w, h = struct.unpack("<HH", head[18:22])
                    if w > 0 and h > 0:
                        return {"w": w, "h": h, "has_exif": False, "exif_count": 0, "has_icc": False, "q_step": None}
                elif dib_size >= 40 and size_bytes >= 54:
                    w, h = struct.unpack("<ii", head[18:26])
                    if w > 0 and abs(h) > 0:
                        return {"w": w, "h": abs(h), "has_exif": False, "exif_count": 0, "has_icc": False, "q_step": None}

            # 5. WebP
            if len(head) >= 30 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                fp.seek(12)
                w = h = 0
                has_exif = False
                has_icc = False
                while True:
                    ch = fp.read(8)
                    if len(ch) < 8:
                        break
                    fourcc, csize = struct.unpack("<4sI", ch)
                    if fourcc == b"VP8X" and csize >= 10:
                        data = fp.read(10)
                        if len(data) < 10:
                            break
                        flags = data[0]
                        if flags & 0x08:
                            has_exif = True
                        if flags & 0x20:
                            has_icc = True
                        w = 1 + int.from_bytes(data[4:7], "little")
                        h = 1 + int.from_bytes(data[7:10], "little")
                        fp.seek(csize - 10 + (csize & 1), 1)
                    elif fourcc == b"VP8 " and csize >= 10 and w == 0:
                        data = fp.read(10)
                        if len(data) < 10:
                            break
                        if data[3:6] == b"\x9d\x01\x2a":
                            w = struct.unpack("<H", data[6:8])[0] & 0x3FFF
                            h = struct.unpack("<H", data[8:10])[0] & 0x3FFF
                        fp.seek(csize - 10 + (csize & 1), 1)
                    elif fourcc == b"VP8L" and csize >= 5 and w == 0:
                        data = fp.read(5)
                        if len(data) < 5:
                            break
                        if data[0] == 0x2F:
                            bits = struct.unpack("<I", data[1:5])[0]
                            w = (bits & 0x3FFF) + 1
                            h = ((bits >> 14) & 0x3FFF) + 1
                        fp.seek(csize - 5 + (csize & 1), 1)
                    elif fourcc == b"EXIF":
                        has_exif = csize > 8
                        fp.seek(csize + (csize & 1), 1)
                    elif fourcc == b"ICCP":
                        has_icc = True
                        fp.seek(csize + (csize & 1), 1)
                    else:
                        fp.seek(csize + (csize & 1), 1)

                if w > 0 and h > 0:
                    return {
                        "w": w,
                        "h": h,
                        "has_exif": has_exif,
                        "exif_count": 1 if has_exif else 0,
                        "has_icc": has_icc,
                        "q_step": None,
                    }
    except (struct.error, IndexError, ValueError):
        return None

    return None


def inspect_image_file(full_path: str, ext: str, size_bytes: int, verify_integrity: bool = True) -> dict:
    """Verify image integrity and extract resolution/EXIF/ICC/BPP/quantization metrics in one pass."""
    info = {
        "valid_metrics": False,
        "is_vector": False,
        "w": 0,
        "h": 0,
        "pixels": 0,
        "bpp": 0.0,
        "has_exif": False,
        "exif_count": 0,
        "has_icc": False,
        "q_step": None,
        "ext_group": (
            ".jpg" if ext in {".jpg", ".jpeg", ".jfif"}
            else (".tif" if ext in {".tif", ".tiff"}
                  else (".heic" if ext in {".heic", ".heif"} else ext))
        ),
        "corrupt_checked": verify_integrity,
        "raw_corrupt": False,
        "corrupt_code": None,
        "skip_code": None,
    }

    if size_bytes == 0:
        info["corrupt_checked"] = True
        info["raw_corrupt"] = True
        info["corrupt_code"] = ("corrupt_zero", {})
        return info

    # 1. SVG vector
    if ext == ".svg":
        info["is_vector"] = True
        if verify_integrity:
            try:
                tree = ET.parse(full_path)
                if "svg" not in tree.getroot().tag.lower():
                    info["raw_corrupt"] = True
                    info["corrupt_code"] = ("corrupt_svg_root", {})
                else:
                    info["valid_metrics"] = True
            except (PermissionError, FileNotFoundError):
                info["skip_code"] = ("skip_perm", {})
            except OSError as exc:
                if is_real_os_io_error(exc):
                    info["skip_code"] = ("skip_io", {"detail": format_exc_detail(exc)})
                else:
                    info["raw_corrupt"] = True
                    info["corrupt_code"] = ("corrupt_svg_xml", {})
            except Exception:
                info["raw_corrupt"] = True
                info["corrupt_code"] = ("corrupt_svg_xml", {})
        else:
            info["valid_metrics"] = True
        return info

    # 2. Pillow deep mode
    if HAS_PILLOW:
        if ext not in PIL_SUPPORTED_EXTS:
            info["skip_code"] = ("skip_plugin", {})
            try:
                parsed = _parse_header_stdlib(full_path, size_bytes)
                if parsed:
                    px = parsed["w"] * parsed["h"]
                    info.update({
                        "valid_metrics": True,
                        "w": parsed["w"],
                        "h": parsed["h"],
                        "pixels": px,
                        "bpp": (size_bytes * 8.0) / px if px > 0 else 0.0,
                        "has_exif": parsed["has_exif"],
                        "exif_count": parsed["exif_count"],
                        "has_icc": parsed["has_icc"],
                    })
            except Exception:
                pass
            return info

        try:
            if verify_integrity:
                with Image.open(full_path) as v_img:
                    v_img.verify()

            with Image.open(full_path) as img:
                w, h = img.size
                if w > 0 and h > 0:
                    info["w"] = w
                    info["h"] = h

                fmt_key = (getattr(img, "format", None) or "").upper()
                if fmt_key in PIL_FORMAT_TO_GROUP:
                    info["ext_group"] = PIL_FORMAT_TO_GROUP[fmt_key]

                exif_cnt = 0
                try:
                    exif_obj = img.getexif()
                    if exif_obj:
                        exif_cnt += len(exif_obj)
                        for sub_ifd_id in (0x8769, 0x8825):
                            try:
                                sub = exif_obj.get_ifd(sub_ifd_id)
                                if sub:
                                    exif_cnt += len(sub)
                            except Exception:
                                pass
                except Exception:
                    raw_exif = img.info.get("exif")
                    if raw_exif and len(raw_exif) > 26:
                        exif_cnt = 1

                has_icc = bool(img.info.get("icc_profile"))
                q_step = None
                qtables = getattr(img, "quantization", None)
                if isinstance(qtables, dict) and 0 in qtables and len(qtables[0]) > 0:
                    q_step = sum(qtables[0]) / len(qtables[0])

                if verify_integrity:
                    img.load()

                if w > 0 and h > 0:
                    px = w * h
                    info.update({
                        "valid_metrics": True,
                        "w": w,
                        "h": h,
                        "pixels": px,
                        "bpp": (size_bytes * 8.0) / px,
                        "has_exif": exif_cnt > 0,
                        "exif_count": exif_cnt,
                        "has_icc": has_icc,
                        "q_step": q_step,
                    })
            return info

        except (PermissionError, FileNotFoundError):
            info["skip_code"] = ("skip_perm", {})
            return info
        except (Image.DecompressionBombError, MemoryError):
            info["skip_code"] = ("skip_too_large", {})
            return info
        except UnidentifiedImageError:
            if verify_integrity:
                info["raw_corrupt"] = True
                info["corrupt_code"] = ("corrupt_header", {})
            else:
                info["skip_code"] = ("skip_plugin", {})
            return info
        except OSError as exc:
            if is_real_os_io_error(exc):
                info["skip_code"] = ("skip_io", {"detail": format_exc_detail(exc)})
            elif verify_integrity:
                info["raw_corrupt"] = True
                info["corrupt_code"] = ("corrupt_stream", {"detail": format_exc_detail(exc)})
            return info
        except Exception as exc:
            if verify_integrity:
                info["raw_corrupt"] = True
                info["corrupt_code"] = ("corrupt_stream", {"detail": format_exc_detail(exc)})
            return info

    # 3. Stdlib fallback
    try:
        with open(full_path, "rb") as fp:
            head = fp.read(32)
            is_known_sig = (
                head.startswith(b"\xff\xd8\xff")
                or head.startswith(b"\x89PNG\r\n\x1a\n")
                or head.startswith((b"GIF87a", b"GIF89a"))
                or (head.startswith(b"BM") and size_bytes >= 26)
                or (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP")
                or head.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"))
                or head.startswith(b"\x00\x00\x01\x00")
                or (len(head) >= 12 and head[4:8] == b"ftyp")
            )
            if verify_integrity and not is_known_sig:
                info["raw_corrupt"] = True
                info["corrupt_code"] = ("corrupt_sig", {})
                return info

            if verify_integrity and head.startswith(b"\x89PNG\r\n\x1a\n"):
                fp.seek(max(0, size_bytes - 65536))
                if b"IEND" not in fp.read():
                    info["raw_corrupt"] = True
                    info["corrupt_code"] = ("corrupt_png_iend", {})
                    return info

            if verify_integrity and head.startswith(b"\xff\xd8\xff"):
                fp.seek(max(0, size_bytes - 65536))
                if b"\xff\xd9" not in fp.read():
                    info["raw_corrupt"] = True
                    info["corrupt_code"] = ("corrupt_jpg_eoi", {})
                    return info

        parsed = _parse_header_stdlib(full_path, size_bytes)
        if parsed:
            px = parsed["w"] * parsed["h"]
            info.update({
                "valid_metrics": True,
                "w": parsed["w"],
                "h": parsed["h"],
                "pixels": px,
                "bpp": (size_bytes * 8.0) / px if px > 0 else 0.0,
                "has_exif": parsed["has_exif"],
                "exif_count": parsed["exif_count"],
                "has_icc": parsed["has_icc"],
            })
        else:
            info["skip_code"] = ("skip_plugin", {})
    except (PermissionError, FileNotFoundError):
        info["skip_code"] = ("skip_perm", {})
    except OSError as exc:
        info["skip_code"] = ("skip_io", {"detail": format_exc_detail(exc)})
    except Exception as exc:
        if verify_integrity:
            info["raw_corrupt"] = True
            info["corrupt_code"] = ("corrupt_stream", {"detail": format_exc_detail(exc)})

    return info


def percentile_item(sorted_list: list, q: float):
    idx = round((len(sorted_list) - 1) * q)
    return sorted_list[max(0, min(len(sorted_list) - 1, idx))]


def safe_float(val: str) -> float:
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


_RES_RE = re.compile(r"^(\d+)\s*[xX×]\s*(\d+)$")
_BPP_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*bpp", re.IGNORECASE)


def sort_key_res(val: str) -> tuple[int, int, str]:
    s = str(val).strip()
    m = _RES_RE.match(s)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        return (1, w * h, s)
    return (0, 0, s.lower())


def sort_key_bpp(val: str) -> tuple[int, float, str]:
    s = str(val).strip()
    m = _BPP_RE.match(s)
    if m:
        return (1, float(m.group(1)), s.lower())
    return (0, 0.0, s.lower())
