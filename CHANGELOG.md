# Changelog

## 0.3.0 — 2026-12-18

### 托盘与 exe

- 新增系统托盘图标（`livetrans/tray.py`）：右键菜单可 **切换目标语言**（32 种，单选，立即生效并写回 `config.toml`）、暂停/继续、显示原文、字幕字号、退出；左键单击切换暂停。
- 新增 `--no-tray` 参数；没有托盘时仍可用全局热键。
- 同一时间只能运行一个实时实例（命名互斥量），重复启动会提示已在运行。
- 新增 `livetrans.spec` 与 `scripts/build_entry.py`，可打包成单文件 `livetrans.exe`（无控制台窗口，自带图标）。exe 自动读取自身所在目录的 `config.toml` 与 `models\`，日志写入 exe 旁边的 `livetrans.log`。
- 在 exe 旁边自动寻找 cuBLAS / cuDNN 运行库（`cuda\`、`nvidia\`、源码目录的 `.venv` 或 `LIVETRANS_CUDA_DIR`），找不到时退回 CPU。
- 切换目标语言后，正在进行的旧译文会被丢弃，翻译上下文清空，不会串语言。
- 修复 `os.add_dll_directory` 句柄未保留导致 CUDA DLL 目录可能提前失效的问题。

## 0.2.0 — 2026-12-18

### 多语言

- 新增 `livetrans/languages.py`：Whisper 99 种源语言 + 粤语的中英文名称、语言别名与文字系统检测。
- 翻译目标从「中文」扩展为 32 种主流语言：简体/繁体中文、英语、日语、韩语、法语、德语、西班牙语、葡萄牙语（含巴西）、意大利语、俄语、乌克兰语、阿拉伯语、波斯语、乌尔都语、希伯来语、土耳其语、越南语、印尼语、马来语、荷兰语、波兰语、瑞典语、丹麦语、芬兰语、挪威语、捷克语、罗马尼亚语、希腊语、斯瓦希里语。
- `--to` 与 `--lang` 支持语言名别名（`english`、`日本語`、`繁體中文`…），非法值会给出中文错误提示。
- 新增 `--list-languages`，列出所有源语言 / 目标语言代码。
- `--test-translate` 会显示目标语言名，并在目标为日语时改用英文测试句。

### 字幕渲染

- 按文字系统自动选用 Windows 自带字体：日文 Yu Gothic、韩文 Malgun Gothic、中文微软雅黑、希腊/西里尔/阿拉伯文 Segoe UI。
- 阿拉伯语、波斯语、乌尔都语、希伯来语支持从右到左排版与字形连写（依赖 `arabic-reshaper`、`python-bidi`）。

### 优化

- 实时预览（partial）刷新间隔随识别耗时自适应（0.8–2.5 秒），慢机器上不再挤占正式识别。
- DeepSeek / OpenAI 兼容翻译的提示词使用准确的目标语言名称与源语言名称。

### 仓库整理

- 新增 MIT `LICENSE`、`pyproject.toml`（打包 / pytest / ruff 配置合一）、`CHANGELOG.md`。
- 移除根目录的 `pytest.ini`、`ruff.toml`（配置已并入 `pyproject.toml`）。
- README 增加支持语言表、示例与开发说明。

## 0.1.0 — 2026-10-23

- 首个版本：WASAPI 系统声音捕获 → 自适应能量 VAD → faster-whisper 转写 → DeepSeek / Google 翻译 → 无底色描边悬浮字幕。
- Silero VAD 纯音乐过滤、语种自动识别与锁定、设备自动跟随、`--diagnose` 诊断、离线 SRT、`--demo` 预览。
