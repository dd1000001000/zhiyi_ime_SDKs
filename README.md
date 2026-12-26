# 知意输入法 SDK（皮肤和模型插件）

给[知意输入法](https://github.com/dd1000001000/zhiyi_ime)做扩展用的开发资料：文档、格式定义、模板、示例和工具。
[English](#english)

## 目录

| 路径 | 内容 |
|---|---|
| `plugins/docs/protocol.md` | 模型插件协议 0（[English](plugins/docs/protocol.en.md)） |
| `plugins/schema/` | `plugin.json` 和协议消息的 JSON Schema |
| `plugins/python/zhiyi_plugin.py` | Python 辅助模块（只用标准库，3.8 以上），复制到你的插件文件夹 |
| `plugins/template/` | 插件模板；带 `AGENTS.md`，整个文件夹交给 AI 编程助手即可接入你的模型 |
| `plugins/examples/` | `my-text-bigram`（只用标准库，联想 + 选词 + 组句）、`llama-cpp-rank`（选词 + 组句，需 llama-cpp-python 和 GGUF）、`ollama-next`（需 Ollama）、`openai-compatible`（DeepSeek、Ollama 等聊天接口，做高级模型的五项）、`faster-whisper`（语音，需 faster-whisper 和模型） |
| `plugins/tools/zhiyi_plugin_check.py` | 检查（`check`）和测速（`bench`）插件 |
| [`docs/windows.md`](docs/windows.md)、[`docs/macos.md`](docs/macos.md) | 随平台不同的部分：安装、数据和日志位置、命令和 Python 的查找、确认和状态文件、权限、皮肤工具、字体 |
| `skills/zhiyi-model-plugin/` | 给 AI 编程助手的说明：写模型插件 |
| `skills/zhiyi-skin/`、`skins/` | 给 AI 编程助手的皮肤说明，以及皮肤格式和模板 |

## 模型插件（实验性）

插件是知意后台服务启动的一个独立程序，做**联想**（上屏后推荐下一个词）、**选词**（给候选词重排）、**组句**（给知意默认拼好的整句打分，
也可以自己写出整句）、**翻译**（学习模式里候选旁的释义）和/或**语音**（语音识别），通过标准输入输出交换 JSON-RPC 消息，任何语言都能写。
选词、组句、联想三个场景互相独立，每个场景要么用知意内置模型，要么用一个插件；**选了插件的场景完全交给插件，不再经过内置模型**。
翻译和语音各有一行，选“内置模型 / 插件 / 不使用”（“不使用”就是关闭翻译 / 语音输入），见 `plugins/docs/protocol.md` 第 7 节。
**高级模型**（设置 > 实验室）的混输、改错、自动记忆、高级选词、高级联想也能各选一个插件，见第 8 节。
默认关闭，需要用户在设置里逐个确认。协议版本 0，以后可能有不兼容的改动。文档对应 Windows 版知意 1.9.4。
模型插件需要 1.8.0 或更新版本；高级模型的 `convert`、`correct`、`remember` 需要 1.9.4 或更新版本，更旧的版本会拒绝写了它们的插件。
知意的 macOS 版尚未发布。目录、命令写法等随平台不同的内容见 [Windows](docs/windows.md) 和 [macOS](docs/macos.md)。

> **给用户：**插件会收到用它时输入的编码、拼音和候选词，翻译插件收到要翻译的候选词，语音插件会收到麦克风录音；
> 光标前的文字按“设置 > 模型”里每一项的“上文”字数发送（0 = 不发送，语音不收上文）；
> 用在高级模型时还会收到光标后的文字，混输、改错、自动记忆在“记忆”打开时也会收到你的记忆。插件是以你的账户权限运行的程序，可能
> 联网、读写文件。知意不审查第三方插件，也无法对它们作任何保证。只运行你信得过的插件。

**交给 AI 助手做：**把 `plugins/template/` 整个文件夹交给 AI 编程助手，说“把我的模型接进知意输入法”。文件夹里的 `AGENTS.md`
告诉它怎么问你、怎么改、怎么自测、怎么打成 zip；你只需要在“设置 > 模型 > 已安装的模型 > 导入…”里选这个 zip（设置里只能导入 zip，
`plugin.json` 要直接在 zip 的最上层），在“设置 > 模型 > 使用哪个模型”的下拉框里选它，并自己确认对话框。

自己做，三步（Windows 上可照抄的命令见 [docs/windows.md](docs/windows.md)，macOS 见 [docs/macos.md](docs/macos.md)）：

1. 复制 `plugins/template/` 到你自己的工作文件夹，文件夹名就是插件 id。
2. 改 `main.py` 和 `plugin.json`，然后检查（会运行插件）：`python plugins/tools/zhiyi_plugin_check.py check <插件文件夹>`。
3. 打成 zip（`plugin.json` 在最上层，文件名 = 插件 id；现成的 Python / PowerShell 代码见 `plugins/template/AGENTS.md`），
   设置 > 模型 > 已安装的模型 > 导入… 选这个 zip；在“使用哪个模型”里为某个场景选中插件，确认，应用。

设置里只能导入 zip；想用文件夹的话，自己把它放进插件文件夹（`<id>` 子文件夹）再点“重新加载”。确认覆盖插件文件夹里的
每个文件：改了任何文件（脚本、模型、`plugin.json`）都要重新确认，所以插件运行时不能往自己的文件夹里写（写到 `initialize`
给的 `data_dir`）。改完在设置里点“重新加载”，或重新导入同名的 zip 来更新。日志是插件数据文件夹里的 `plugin.log`。
这些文件夹的位置见上面的平台说明。

最小的选词插件（组句同理，方法名换成 `compose`，候选是整句；组句还可以返回自己写的整句，见 `plugins/template/main.py`）：

```python
import zhiyi_plugin

class MyPlugin(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        pass  # 在这里 import 和加载模型

    def rank(self, request):
        # 每个候选一个分数（越大越好），或 None 表示没有意见
        return None

zhiyi_plugin.run(MyPlugin())
```

几条要紧的规则：

- 标准输出只能写协议消息。辅助模块在 `run()` 里把 `print` 和原生库的输出转到日志；大的库放在 `setup()` 里 import。
- 出错时抛异常，不要返回 `None`：`None` 是“没有意见”，会被缓存。
- 想保持默认顺序就返回 `None`（选了插件的场景没有内置模型顶替：选词、组句按词库顺序，联想不显示）。只给部分候选打分时，只有打了分的候选能排到第一位。
- 联想返回对象列表：`[{"text": "很好", "p": 0.31}, {"text": "不错"}]`（`p` 可选，辅助模块的 `Word("很好", 0.31)` 也行）。
- 英文单词补全也走 `rank`：`request.scheme == "english"`（`request.is_english`），`request.input` 是打的字母，没有 `pinyin`；有分数的候选稳定地按分数排到前面，没分数的跟在后面。不会处理的 scheme 返回 `None`，不要报错。
- 组句的 `sentences`：插件自己写的整句，知意逐个检查读音，和拼音对不上的丢掉；`plugin.json` 里写 `"generate": true`；只有最好的 5 个整句留在前面，提示没有分数时排在你写的句子后面。
- 选词、组句、联想没有速度限制：先显示默认顺序，插件答复后刷新。只有启动超过 120 秒或 60 秒毫无答复才会被结束。翻译和语音插件有各自的
  `timeout_ms`（见协议 7.1、7.4）。
- 示例和文档里不要用 `python -I`：它会让 Python 忽略 `PYTHONUTF8` 等环境变量，也让它导入不到插件文件夹里的模块。

## 许可

本仓库以 Apache-2.0 发布（见 [LICENSE](LICENSE)）。示例用到的第三方软件和模型各有自己的许可，本仓库不包含
也不下载它们。知意输入法本体以 GPL-3.0 发布；插件是单独的程序，通过管道通信。训练代码和训练数据不在这里发布。

## English

Material for extending [Zhiyi IME](https://github.com/dd1000001000/zhiyi_ime): documentation, formats,
templates, examples and tools.

- **Model plugins** (experimental, off by default): a separate program the input method's service runs to
  suggest next words, reorder candidate words, score (or write) whole sentences, translate candidates for learning mode
  (glosses) and/or recognise speech, speaking JSON-RPC over stdin/stdout. Word choice, sentence
  composition and next words are independent: each uses either the built-in model or one plugin, and **a scenario with a plugin does not go through
  the built-in model at all** (a plugin that cannot answer leaves the default order, and no next words; English word completion is part of word choice: a `rank` plugin is asked with `scheme` `"english"`, and abstains with `None` on schemes it does not handle).
  Translation and voice each have a row with a built-in model, a plugin or "Not used" (section 7 of the protocol).
  Each function of the **advanced model** (Settings > 实验室) can use a plugin too: mixed typing, correction, automatic notes, advanced word
  choice and next words (section 8). For a chat service such as DeepSeek or Ollama start from `plugins/examples/openai-compatible`. Read
  [plugins/docs/protocol.en.md](plugins/docs/protocol.en.md), copy `plugins/template`, check it with
  `python plugins/tools/zhiyi_plugin_check.py check <folder>` (this runs the plugin), zip it (`plugin.json` at
  the top level of the zip) and import the zip under Settings > Models > Installed models > Import… (zip only), then choose it for a
  scenario under Settings > Models > Which model to use. The consent covers every file of the plugin's folder: any change asks again, so a plugin writes
  only into the `data_dir` it is given, never into its own folder. You can also hand the whole `plugins/template` folder to an AI coding agent and say "connect my
  model to Zhiyi IME": its `AGENTS.md` (Chinese) tells the agent how. `plugins/python/zhiyi_plugin.py` is a standard-library helper.
- **Versions and platforms**: the documents describe Zhiyi 1.9.4 for Windows; model plugins need 1.8.0 or newer, `convert`,
  `correct` and `remember` (the advanced model) 1.9.4 or newer: older versions refuse a plugin that lists them. The macOS version is not released. What differs by platform (folders, how commands and Python are found,
  consent and status files, permissions, the skin tool, fonts) is in [docs/windows.md](docs/windows.md#english) and
  [docs/macos.md](docs/macos.md#english).
- **Skins**: `skills/zhiyi-skin/` and `skins/`.
- **AI agents**: see `skills/`, and `plugins/template/AGENTS.md` for handing the plugin template to an agent.

A plugin receives the codes, pinyin and candidate lists typed with it, a translation plugin the candidate
words to translate, a voice plugin the microphone recording; the text before the caret is sent as each row's
Context number in Settings > Models says (0 = none; voice gets none). For the advanced model it also gets the text behind the caret, and mixed typing, correction and automatic notes get
your notes when Memory is on. It runs with the user's rights. Zhiyi does not review third-party plugins and promises nothing for them.

Apache-2.0. Third-party software and models used by the examples have their own licences and are not
included.
