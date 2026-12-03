<div align="center">
  <img src="assets/app_icon.png" alt="Scan_Files Icon" width="96" height="96" />
  <h1>Scan_Files</h1>
  <p><strong>Logical Folder Tree, Category Pivot &amp; Intra-Folder Image Quality Inspector for Windows</strong></p>
  <p><em>Windows 文件夹逻辑树、分类透视与图片质检工具</em></p>
  <p>
    <a href="README.md">简体中文</a> &nbsp;|&nbsp; <strong>English</strong>
  </p>
</div>

---

## Features

- **Dual-Mode High-Speed Scanner**:
  - **Fast Tree**: Single-pass `os.scandir` traversal leveraging cached `DirEntry.stat()` metadata on Windows to build multi-root logical folder trees and inverted indexes in seconds (preserving empty directories).
  - **Full Check**: Concurrent pixel-level image corruption verification and intra-folder compression comparison; also supports scanning in Fast Tree mode first and running on-demand verification later.
- **Logical Folder Tree & Category Pivot Pruning**:
  - Displays folder hierarchy, file-type distribution, file counts, disk usage, and visual size-share bars with flexible sorting (name, size, count, match count), depth expansion, and folders-only skeleton view.
  - Side Category Pivot panel supports both **Global** and **Current Folder** scopes — click to prune the tree by semantic group, file extension, or flagged image status (`Ctrl+Click` for multi-select), combined with live keyword and wildcard (`*.pdf`) search.
- **Deep Image Quality Inspector**:
  - **Corruption Detection**: Detects 0-byte empty files, invalid headers/magic signatures, truncated PNG `IEND` / JPEG `EOI` markers, Pillow pixel-stream decode failures, and malformed SVG XML.
  - **Intra-Folder Compression Detection**: Compares intact raster images against same-folder peer baselines across resolution drop, low bits-per-pixel (BPP), stripped EXIF/ICC metadata, and increased JPEG quantization step (supports `HEIC`/`HEIF`/`AVIF`).
- **Safe Batch Cleanup**:
  - Dedicated review dialog for corrupted and suspected compressed images with double-click Explorer reveal; defaults to moving files to the Windows Recycle Bin via `send2trash` / Win32 API and blocks silent permanent deletion on network shares.
- **Multi-Format Export & Modern Desktop UI**:
  - Exports logical trees as Unicode text (`.txt`), Markdown (`.md`), or hierarchical `.csv`, plus Excel-compatible UTF-8 BOM `.csv` reports for Folder Summary and File Details.
  - Instant Chinese / English UI switching, Per-Monitor DPI scaling, high-refresh-rate animations, and 4x supersampled duotone icons.

---

## Project Structure

```text
Scan_Files/
├── Scan_Files.pyw            # Application entry point (Windows DPI & AppUserModelID init)
├── Scan_Files.spec           # PyInstaller build specification
├── build_exe.bat             # One-click Windows EXE build script (outputs dist\Scan_Files.exe)
├── requirements.txt          # Runtime & build dependencies
├── README.md                 # Chinese documentation
├── README.en.md              # English documentation
├── LICENSE                   # MIT License
├── assets/
│   ├── app_icon.ico          # Multi-size Windows app & EXE icon
│   └── app_icon.png          # High-resolution icon source
├── scan_files/               # Modular core & custom UI package (25 modules)
│   ├── app.py                # Main application orchestrator (FolderScannerApp)
│   ├── scanner.py            # Single-pass os.scandir scanner & on-demand image verifier
│   ├── folder_tree_index.py  # Logical folder tree, inverted index & pruning engine
│   ├── image_inspector.py    # Pillow / stdlib image decoding & metadata extraction
│   ├── image_analyzer.py     # Intra-folder baseline resolution & compression evaluation
│   ├── exporter.py           # Tree / Folder Summary / File Details exporters
│   ├── tree_serializer.py    # Unicode box-drawing text & hierarchical CSV serializers
│   ├── clean_dialog.py       # Flagged image review & safe Recycle Bin cleanup dialog
│   ├── folder_tree_panel.py  # Logical tree panel & context menus
│   ├── pivot_panel.py        # Category pivot sidebar
│   ├── table_views.py        # Flat summary/detail table filtering & frame-paced rendering
│   ├── i18n.py               # Bilingual (ZH / EN) dictionary & translation helper
│   ├── win_platform.py       # Windows DPI, 1ms timer, Recycle Bin & Explorer select helpers
│   └── ui_*.py               # Theme, animations, supersampled rounded controls & duotone icons
└── tests/
    └── test_core.py          # Core scanning, image inspection, indexing & integrity unit tests
```

---

## Quick Start

### Standalone Executable (Recommended)

Download the prebuilt `Scan_Files.exe` from [GitHub Releases](https://github.com/lightzfpwings/Scan_Files/releases/latest) and run it directly on Windows 10/11 — no Python installation required.

### Running from Source

- Windows 10 / 11
- Python 3.10+ (3.12 recommended)

#### 1. Install dependencies

```bash
pip install -r requirements.txt
```

#### 2. Launch the app

```bash
python Scan_Files.pyw
```

#### 3. Run unit tests

```bash
python -m unittest discover -s tests -v
```

#### 4. Build standalone EXE

Run the build script (automatically resolves `SCAN_FILES_PYTHON`, active `CONDA_PREFIX`, `.venv` / `venv`, or system `python`):

```cmd
build_exe.bat
```

Or build directly from `Scan_Files.spec`:

```bash
pyinstaller --noconfirm --clean Scan_Files.spec
```

The standalone executable will be generated at `dist/Scan_Files.exe`.

---

## License

This project is licensed under the [MIT License](LICENSE).
