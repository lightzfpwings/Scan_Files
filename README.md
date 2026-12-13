<div align="center">
  <img src="assets/app_icon.png" alt="Scan_Files Icon" width="96" height="96" />
  <h1>Scan_Files</h1>
  <p><strong>Windows 文件夹逻辑树、分类透视与图片质检工具</strong></p>
  <p><em>Logical Folder Tree, Category Pivot &amp; Intra-Folder Image Quality Inspector for Windows</em></p>
  <p>
    <strong>简体中文</strong> &nbsp;|&nbsp; <a href="README.en.md">English</a>
  </p>
</div>

---

## 功能特性

- **双模式高速扫描**：
  - **极速建树 (`Fast Tree`)**：基于 `os.scandir` 零多余系统调用遍历，秒级构建多目录逻辑树与倒排索引（保留空目录）。
  - **完整质检 (`Full Check`)**：并发执行图片像素级破损校验与同目录压缩对比；也支持先极速建树，切换完整模式后再按需补检图片。
- **逻辑目录树 & 分类透视剪枝**：
  - 展示目录层级、类型分布、文件数、占用体积与体积占比条，支持按名称/体积/文件数/命中数排序、层级展开与仅看目录骨架。
  - 侧边分类透视支持**全局 / 当前目录**双视角，按语义大类、扩展名或异常状态单击剪枝（`Ctrl` 多选），并支持文件名/路径/通配符（如 `*.pdf`）实时搜索。
- **深度图片质检引擎**：
  - 破损检测：0 字节空文件、无效文件头/签名、PNG `IEND` / JPEG `EOI` 截断、Pillow 像素流解码失败、畸形 SVG XML。
  - 同目录横向压缩识别：以同目录同类完好光栅图为基准，综合评估分辨率骤降、像素码率 (BPP) 偏低、EXIF/ICC 元数据丢失及 JPEG 量化步长损失（支持 `HEIC`/`HEIF`/`AVIF`）。
- **安全批量清理**：
  - 独立的异常图片核对与批量清理对话框，双击直达资源管理器定位原图；默认通过 `send2trash` / Windows API 移入回收站，并自动拦截网络共享路径防止静默永久删除。
- **垃圾文件分析（新）**：
  - 基于规则识别临时文件、系统/应用缓存、日志与崩溃转储、空文件夹、下载目录中的旧安装包、大且久未修改的文件，以及内容完全相同的**重复文件**（大小 → 首尾采样哈希 → 全文件哈希，自动排除硬链接）。
  - 每项都标注风险等级：「可清理」默认勾选，「需确认」默认不勾选；重复组会保留最早的一份。内置保护名单（系统目录、Program Files、`.git`、Gradle/Maven 缓存、Chrome 本地 AI 模型等），可通过 `junk_rules.json` 追加。
  - 清理前逐项复核（文件被修改过、位于保护名单、是扫描根目录都会拒绝），且**只移入回收站**。
- **命令行模式（新）**：`python -m scan_files` / `Scan_Files_CLI.exe` 无界面出报告，方便脚本或 AI 助手调用。
- **扫描更准确（新）**：跳过 NTFS 目录联接（junction）避免体积重复统计；统计并提示无权限跳过的目录和文件。
- **多格式导出 & 现代桌面体验**：
  - 逻辑树支持导出 Unicode 文本 (`.txt`)、Markdown (`.md`) 与结构化层级表格 (`.csv`)；文件夹汇总与文件明细支持导出 Excel 兼容 UTF-8 BOM `.csv`。
  - 内置中/英双语即时切换、Per-Monitor DPI 自适应、高刷新率平滑动画与 4x 超采样双色矢量图标。

---

## 项目结构

```text
Scan_Files/
├── Scan_Files.pyw            # 应用程序入口（优先初始化 Windows DPI 与任务栏标识）
├── Scan_Files_CLI.py         # 命令行版入口（打包为 Scan_Files_CLI.exe）
├── junk_rules.example.json   # 垃圾规则配置示例
├── Scan_Files.spec           # PyInstaller 打包配置
├── build_exe.bat             # Windows 一键打包脚本（输出 dist\Scan_Files.exe）
├── requirements.txt          # 运行与打包依赖
├── README.md                 # 中文说明文档
├── README.en.md              # English documentation
├── LICENSE                   # MIT 开源协议
├── assets/
│   ├── app_icon.ico          # Windows 窗口与可执行文件多尺寸图标
│   └── app_icon.png          # 应用高分辨率图标原图
├── scan_files/               # 核心功能与自定义 UI 模块包（31 个模块）
│   ├── app.py                # 主应用编排器 (FolderScannerApp)
│   ├── scanner.py            # 单趟 os.scandir 扫描器与按需图片校验器
│   ├── folder_tree_index.py  # 逻辑目录树、倒排索引与分类剪枝引擎
│   ├── image_inspector.py    # Pillow / 标准库图片解码与元数据提取
│   ├── image_analyzer.py     # 同目录基准分辨率与压缩判定分析
│   ├── exporter.py           # 逻辑树 / 汇总 / 明细多格式导出
│   ├── tree_serializer.py    # Unicode 树文本与层级 CSV 序列化
│   ├── clean_dialog.py       # 异常图片核对与安全回收站清理对话框
│   ├── junk_rules.py         # 垃圾识别规则、保护名单与 junk_rules.json 加载
│   ├── duplicates.py         # 重复文件检测（采样哈希 + 全量哈希）
│   ├── junk_scan.py          # 无界面扫描 → 分析 → 报告 → 复核清理流水线
│   ├── junk_dialog.py        # 垃圾分析结果核对与回收站清理对话框
│   ├── cli.py / __main__.py  # 命令行入口（junk / clean / top）
│   ├── folder_tree_panel.py  # 逻辑树面板与右键上下文菜单
│   ├── pivot_panel.py        # 分类透视侧栏
│   ├── table_views.py        # 汇总表 / 明细表筛选与分帧渲染
│   ├── i18n.py               # 中/英双语词典与翻译辅助
│   ├── win_platform.py       # Windows DPI、1ms 定时器、回收站与资源管理器定位
│   └── ui_*.py               # 主题、高刷动画、超采样圆角控件与双色图标库
└── tests/
    └── test_core.py          # 核心扫描、图片质检、索引与完整性单元测试
```

---

## 快速开始

### 直接下载独立可执行版（推荐）

前往 [GitHub Releases](https://github.com/lightzfpwings/Scan_Files/releases/latest) 下载封装好的 `Scan_Files.exe`，无需安装 Python 环境即可直接双击运行。

### 源码运行环境要求

- Windows 10 / 11
- Python 3.10+（推荐 3.12）

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 源码运行

```bash
python Scan_Files.pyw
```

### 3. 垃圾扫描（界面）

扫描完成后点击右上角「垃圾分析」，在弹出的对话框里按风险/类别筛选、勾选，确认后移入回收站；也可以「保存报告」为 JSON。

### 4. 垃圾扫描（命令行）

```bash
# 只出报告，不删除任何东西
python -m scan_files junk D:\ C:\Users\me -o report.json
# 预览将清理的内容（默认只处理报告中 "selected": true 的项，可直接编辑 JSON 调整）
python -m scan_files clean report.json
python -m scan_files clean report.json --category temp,cache
# 确认后执行（只移入回收站）
python -m scan_files clean report.json --apply
# 列出最大的文件夹
python -m scan_files top D:\ -n 30 --depth 2
```

自定义规则：复制 `junk_rules.example.json` 为 `junk_rules.json`，放在 exe 旁边（源码运行时放在仓库根目录）或 `%APPDATA%\Scan_Files\`。

### 5. 运行单元测试

```bash
python -m unittest discover -s tests -v
```

### 6. 封装独立 EXE

直接运行打包脚本（自动检测当前激活的 Conda / `.venv` / 系统 `python`，也可通过环境变量 `SCAN_FILES_PYTHON` 指定解释器）：

```cmd
build_exe.bat
```

或直接使用 `Scan_Files.spec`：

```bash
pyinstaller --noconfirm --clean Scan_Files.spec
```

构建完成后将在 `dist/` 生成 `Scan_Files.exe`（界面版）和 `Scan_Files_CLI.exe`（命令行版）。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
