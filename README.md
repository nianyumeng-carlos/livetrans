# livetrans — 看电影时的实时字幕翻译

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

浏览器里没有字幕的生肉日剧、美剧、电影，播放时自动在屏幕底部显示**原文 + 中文（或其他语言）翻译**。
源语言由 Whisper 自动识别（支持 99 种），译文可选 32 种主流语言。

不需要浏览器插件，不需要下载片源：程序直接抓取系统正在播放的声音（WASAPI loopback），
所以 Netflix、Disney+、B 站、YouTube、本地播放器全都能用，全屏也不影响。

```
┌──────────────────────────────────────────────────────────┐
│                                                          │
│                     （电影画面）                          │
│                                                          │
│          ちょっと待ってください、すぐ戻ります。            │
│                请稍等一下，我马上回来。                    │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

## 特点

- **实时**：GPU 上 Whisper large-v3-turbo 转写一句约 0.2 秒，说完一句约 0.5~2 秒出字幕
- **多语言**：自动识别 99 种源语言，可翻译成 32 种目标语言（中文 / 英语 / 日语 / 韩语 / 法语 / 德语 / 西班牙语 / 俄语 / 阿拉伯语……）
- **自动识别语种**：默认自动判断，也可以用 `--lang ja` 手动锁定
- **多脚本字体**：日文、韩文、阿拉伯文、希伯来文等自动切换 Windows 自带字体（含 RTL 从右到左排版），不会出现方框
- **自动过滤 BGM**：用 Silero VAD 判断片段里有没有人声，纯音乐/音效不会变成假字幕
- **跟得上换设备**：中途把声音切到耳机，会自动跟着新的默认输出设备走
- **悬浮字幕**：无底色、文字带黑色描边，置顶、鼠标穿透、不抢焦点，全屏播放也显示
- **GPU 加速 + CPU 兜底**：没有 N 卡也能跑（自动换成 small 模型）
- **翻译可换**：DeepSeek（推荐，便宜且上下文翻得准）/ OpenAI 兼容接口 / 免费 Google
- **顺带能离线转字幕**：把整部电影丢进去，输出双语 `.srt`
- **托盘版 exe**：单个 `livetrans.exe` 双击即用，不弹黑框，驻留系统托盘；右键菜单切目标语言、暂停、显示原文、字号、退出

## 支持的语言

**识别源语言（`--lang`，默认 `auto` 自动识别）**：Whisper 支持的 99 种语言 + 粤语（`yue`），
常用如 `ja` 日语、`en` 英语、`ko` 韩语、`fr` 法语、`de` 德语、`es` 西班牙语、`ru` 俄语、`zh` 中文。
完整列表：`run.bat --list-languages`。

**翻译目标语言（`--to`，默认 `zh-CN`）**：

| 代码 | 语言 | 代码 | 语言 | 代码 | 语言 |
| --- | --- | --- | --- | --- | --- |
| `zh-CN` | 简体中文 | `zh-TW` | 繁体中文（台湾） | `zh-HK` | 繁体中文（香港） |
| `en` | 英语 | `ja` | 日语 | `ko` | 韩语 |
| `fr` | 法语 | `de` | 德语 | `es` | 西班牙语 |
| `pt` | 葡萄牙语 | `pt-BR` | 葡萄牙语（巴西） | `it` | 意大利语 |
| `ru` | 俄语 | `uk` | 乌克兰语 | `ar` | 阿拉伯语 |
| `fa` | 波斯语 | `ur` | 乌尔都语 | `he` | 希伯来语 |
| `tr` | 土耳其语 | `vi` | 越南语 | `id` | 印度尼西亚语 |
| `ms` | 马来语 | `nl` | 荷兰语 | `pl` | 波兰语 |
| `sv` | 瑞典语 | `da` | 丹麦语 | `fi` | 芬兰语 |
| `no` | 挪威语 | `cs` | 捷克语 | `ro` | 罗马尼亚语 |
| `el` | 希腊语 | `sw` | 斯瓦希里语 | | |

也接受语言名别名，例如 `--to english`、`--to 日语`、`--to 繁體中文`。

```bat
run.bat --to en                 :: 日语/英语等 → 英语
run.bat --lang ja --to ko       :: 日语 → 韩语
run.bat --list-languages        :: 列出全部代码
```

> 阿拉伯语、波斯语、乌尔都语、希伯来语依赖 `arabic-reshaper` 与 `python-bidi`（已在 requirements.txt 中）做字形连写和从右到左排版。

## 快速开始

环境要求：Windows 10/11、Python 3.10+、能联网（首次会下载约 1.6 GB 模型）。

1. 双击 **`setup.bat`**（自动建虚拟环境、装依赖、生成 `config.toml`）
2. 双击 **`run.bat`** 启动
3. 打开浏览器播放视频，字幕条会自动出现在屏幕底部

停止：`Ctrl+Alt+Q`。

> 第一次启动会下载 Whisper 模型，视网络 1~10 分钟；之后再启动只要 2~3 秒。
> 国内网络如果 HuggingFace 下载很慢，先执行 `set HF_ENDPOINT=https://hf-mirror.com` 再运行。

## 用打包好的 .exe（推荐，托盘版）

Release 里提供了单文件 `livetrans.exe`（Windows 10/11 64 位，内置 Python 和全部依赖）：

1. 把 `livetrans.exe` 放到项目根目录，也就是和 `config.toml`、`models\` 同一层（**已配好 Key 和模型的源码目录可直接用**）
2. 双击启动：不会弹出命令行黑框，只出现托盘图标和屏幕底部的字幕条
3. 右键托盘图标，菜单里可以：
   - **目标语言** → 32 种语言单选，**立即生效**，并写回 `config.toml` 记住下次启动的选择
   - **暂停识别 / 继续识别**（左键单击托盘图标也是这个快捷键）
   - **显示原文** 勾选 / 取消（只看译文）
   - **字幕字号** → 放大 / 缩小
   - **退出 livetrans**

说明：

- 同一时间只允许运行一个实例，重复双击会提示「已在运行」。
- exe 旁边的 `config.toml` 是它的配置；没有 `config.toml` 时用默认配置（Google 免费翻译 + 自动模型，首次会下载 Whisper 模型）。
- 日志写在 exe 旁边的 `livetrans.log`（写不了就放 `%LOCALAPPDATA%\livetrans\livetrans.log`），排查问题先看它。
- exe **没有内置约 2 GB 的 NVIDIA CUDA 运行库**：为了不把 exe 撑到 2 GB 以上，它会在 exe 旁边找 `cuda\` 或 `nvidia\` 文件夹、`.venv\Lib\site-packages\nvidia\`（源码目录里的 exe 会自动用到），或用环境变量 `LIVETRANS_CUDA_DIR` 指定；都找不到时自动退回 CPU（`small` 模型）。
- 命令行参数照样可用，例如 `livetrans.exe --to en`、`livetrans.exe --lang ja`、`livetrans.exe --no-tray`、`livetrans.exe --list-devices`（带参数时在终端里运行才能看到输出）。

### 自己构建 exe

```bat
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\pyinstaller livetrans.spec --noconfirm --clean
```

输出为 `dist\livetrans.exe`。把 `config.toml` 和 `models\` 放到 exe 同目录即可离线使用。

## 快捷键

| 快捷键 | 作用 |
| --- | --- |
| `Ctrl+Alt+P` | 暂停 / 继续（暂停时不再识别，适合接电话） |
| `Ctrl+Alt+O` | 显示 / 隐藏原文，只看译文 |
| `Ctrl+Alt+↑ / ↓` | 字幕字号变大 / 变小 |
| `Ctrl+Alt+Q` | 退出 |

字幕默认显示在屏幕底部居中，鼠标可以直接点穿它（不会挡住播放器控制条）。

字幕默认**没有底色**，只有带黑色描边的文字，不会遮挡画面。想换回黑底字幕条，
改 `config.toml`：

```toml
[overlay]
style = "transparent"   # transparent = 无底色描边；bar = 黑底字幕条
outline_width = 2       # 描边粗细 1~4
```

改完重启程序生效，也可以先 `run.bat --demo` 看一眼效果。

## 配置翻译 Key（推荐 DeepSeek）

不配 Key 也能用：程序会自动退回免费 Google 翻译，但速度慢、质量一般，
调用频繁还会被限流。配一个 DeepSeek Key 之后翻译更准、更稳定，成本极低。

### 1. 申请 Key

1. 打开 <https://platform.deepseek.com/> 注册 / 登录
2. 左侧「充值」充一点余额（最低 10 元；一部两小时的电影通常几分钱）
3. 左侧「API keys」→「创建 API key」→ 复制 `sk-` 开头的那串字符

### 2. 填到配置里（二选一）

**方法 A：写进 `config.toml`（推荐，双击 `run.bat` 一定能读到）**

打开 `config.toml`，找到 `[translate]`，取消注释并填上 Key：

```toml
[translate]
provider = "deepseek"
api_key = "sk-你的key"
```

**方法 B：用环境变量**

```bat
setx DEEPSEEK_API_KEY "sk-你的key"
```

`setx` 只对新启动的程序生效：**关掉所有命令行窗口**再重新双击 `run.bat`。
如果还是读不到（资源管理器缓存了旧环境变量），注销或重启一次即可。

### 3. 验证

```bat
run.bat --test-translate
```

会打印当前引擎、Key 来源（已打码）和一句真实翻译结果；
看到「翻译配置可用」就成功了。正常启动时日志里也会显示 `translate=deepseek`。

> `config.toml` 里是明文 Key，请不要把它发给别人或上传到网上。

想用 OpenAI 或其他兼容接口，改 `config.toml`：

```toml
[translate]
provider = "openai"
base_url = "https://api.openai.com/v1"
model = "gpt-4o-mini"
api_key = "sk-..."
```

## 离线：把整部电影转成字幕文件

```bat
run.bat --input "D:\Movies\movie.mkv"
```

会在同目录生成 `movie.zh-CN.srt`（原文 + 译文双语字幕）。
只要译文就加 `--mono`，指定输出路径用 `--srt`。

```bat
run.bat --input movie.mkv --srt movie.chs.srt --mono --provider deepseek
run.bat --input movie.mkv --to en --srt movie.en.srt
```

## 常用命令

```bat
run.bat                        :: 启动实时字幕
run.bat --lang ja              :: 锁定日语（auto 为自动识别，支持 99 种语言）
run.bat --to en                :: 翻译成英语（默认 zh-CN；支持 32 种目标语言）
run.bat --list-languages       :: 列出全部源语言 / 目标语言
run.bat --no-overlay           :: 不显示悬浮窗，字幕打印在终端
run.bat --no-tray              :: 不创建托盘图标（只保留悬浮字幕 + 热键）
run.bat --list-devices         :: 列出可用播放设备
run.bat --audio-device 耳机     :: 指定从哪个输出设备抓声音
run.bat --test-translate       :: 检查翻译 Key 是否配置成功
run.bat --diagnose             :: 诊断：设备、音量、人声、识别是否正常
run.bat --demo                 :: 预览字幕条样式
run.bat --whisper-model small  :: 换更小更快的模型
run.bat --help                 :: 全部参数
```

## 配置文件

`config.toml`（由 `config.example.toml` 复制而来）里可以调整：

- `[asr]` 模型、设备（cuda/cpu）、是否显示实时预览文字
- `[translate]` 翻译引擎、目标语言、上下文句数
- `[overlay]` 样式（无底色/黑底）、描边粗细、字号、位置、显示几行、停留时间
- `[vad]` 断句灵敏度：`end_silence_ms` 越小字幕越快，但句子容易被切碎

改完重启程序生效。

## 工作原理

```
系统声音 ──WASAPI loopback──▶ 重采样 16k ──VAD 断句──▶ Whisper 转写
                                                      │
                                              原文立刻上屏
                                                      ▼
                                            DeepSeek / Google 翻译
                                                      │
                                              译文更新到字幕条
```

- 断句用自适应能量 VAD，带 300ms 预卷和 380ms 尾静音，避免切掉字头
- 每段再用 Silero VAD 复核：纯 BGM / 音效片段直接丢弃，不会硬翻成歌词
- 中途切换默认输出设备（扬声器 <-> 耳机）会自动跟随
- 转写用 faster-whisper（CTranslate2），GPU 上 `float16`，CPU 上 `int8`
- 实时预览的刷新间隔会根据本机识别耗时自适应（0.8~2.5 秒），不会挤占正式识别
- 翻译带前 3 句上下文，人名和代词更连贯
- 字幕用 Pillow 渲染并按文字系统切换字体（中文雅黑、日文 Yu Gothic、韩文 Malgun、阿拉伯文用 reshaper + bidi 排成从右到左）

## 常见问题

**字幕完全不出现？**

播放视频时跑一次诊断：

```bat
run.bat --diagnose
```

它会打印实际抓到的设备、音量、Silero 检出的人声时长和一段真实识别结果：

- 提示「3 秒内没有采集到音频」：抓错设备，或视频本身没声音。
  用 `run.bat --list-devices` 看设备，再用 `--audio-device 耳机` 指定
- 平均电平低于 -55 dBFS：系统音量太小或静音
- 有电平但「人声 0%」：这段是纯音乐/环境声，换有台词的片段再试
- 识别文本正常：说明识别链路没问题，检查翻译 Key（`run.bat --test-translate`）

**小网站 / 日语片源效果不好？**

抓音和网站无关，任何网页、任何播放器走的都是同一条路。效果差一般是下面几种情况：

1. **锁定日语**：`run.bat --lang ja`，避免片头音乐或中文 OP 把语种判错
2. **确认是日语原声**：有些站点是国语配音或机器配音，不是日语
3. **BGM 太吵**：纯音乐段现在会被自动跳过；剩下对白仍不准的话，试试
   `run.bat --whisper-model medium` 或 `large-v3`（更慢，但对嘈杂音轨有时更稳）
4. **音轨本身太差**：低码率、单声道、爆音都会明显拉低识别率
5. 还不行就跑 `run.bat --diagnose`，把输出发我：
   诊断文本就错 = 识别问题；诊断文本对、字幕错 = 翻译问题

**字幕比台词慢半拍？**
- 翻译网络延迟是主要来源，DeepSeek 通常比免费 Google 快
- 把 `[vad] end_silence_ms` 调到 250，字幕会更早出现，但句子可能被切开
- 确认用的是 GPU：启动日志里应有 `whisper ready: large-v3-turbo on cuda`

**没有 NVIDIA 显卡能用吗？**
能。自动改用 `small` 模型 + CPU（i5 级别大约 0.3~0.6 倍实时），
想要更好效果可以手动 `--whisper-model base` 或 `medium`。

**翻译经常变成空白？**
免费 Google 接口被限流了（日志里是 429）。等一分钟，或换 DeepSeek。

**全屏游戏/独占全屏看不到字幕？**
浏览器全屏（F11）没问题；独占全屏的 3D 游戏需要改成无边框窗口模式。

**内存/显存占用？**
large-v3-turbo 显存约 1.5 GB；程序本身 CPU 占用很低，主要吃 GPU。

## 开发

```bat
.venv\Scripts\python.exe -m pytest        :: 单元测试
.venv\Scripts\python.exe -m ruff check .  :: 代码检查
.venv\Scripts\python.exe -m livetrans --help
```

也可以 `pip install -e .` 后直接使用 `livetrans` 命令。依赖与工具配置见 `pyproject.toml`。

目录结构：

```
livetrans/
  languages.py   源语言 / 目标语言元数据、别名、文字系统检测
  audio.py       WASAPI 循环录音 / 文件解码
  vad.py         自适应能量 VAD + 流式断句
  asr.py         faster-whisper 封装、幻觉过滤
  translate.py   DeepSeek / OpenAI 兼容 / Google
  render.py      Pillow 多字体字幕渲染（含 RTL 排版）
  overlay.py     Tk 悬浮字幕 + Win32 鼠标穿透 + 全局热键
  tray.py        系统托盘图标与右键菜单
  pipeline.py    实时管线与离线 SRT
  srt.py         SRT 写出
  __main__.py    命令行入口
assets/          托盘 / exe 图标
scripts/         开发 / 诊断辅助脚本
livetrans.spec   PyInstaller 打包配置（单文件、无控制台窗口）
tests/           单元测试
```
