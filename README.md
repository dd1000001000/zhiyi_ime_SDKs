# 知意输入法 SDK（皮肤和模型插件）

给[知意输入法](https://github.com/dd1000001000/zhiyi_ime)做扩展用的开发资料：文档、格式定义、模板、示例和工具。
[English](#english)

## 目录

| 路径 | 内容 |
|---|---|
| `plugins/docs/protocol.md` | 模型插件协议 0（[English](plugins/docs/protocol.en.md)） |
| `plugins/schema/` | `plugin.json` 和协议消息的 JSON Schema |
| `plugins/python/zhiyi_plugin.py` | Python 辅助模块（只用标准库，3.8 以上），复制到你的插件文件夹 |
| `plugins/template/` | 插件模板 |
| `plugins/examples/` | `my-text-bigram`（只用标准库，联想 + 选词）、`llama-cpp-rank`（需 llama-cpp-python 和 GGUF）、`ollama-next`（需 Ollama） |
| `plugins/tools/zhiyi_plugin_check.py` | 检查（`check`）和测速（`bench`）插件 |
| `skills/zhiyi-model-plugin/` | 给 AI 编程助手的说明：写模型插件 |
| `skills/zhiyi-skin/`、`skins/` | 给 AI 编程助手的皮肤说明，以及皮肤格式和模板 |

## 模型插件（实验性）

插件是知意后台服务启动的一个独立程序，做**联想**（上屏后推荐下一个词）和/或**选词**（在候选里挑第一个），
通过标准输入输出交换 JSON-RPC 消息，任何语言都能写。默认关闭，需要用户在设置里逐个确认。协议版本 0，以后可能
有不兼容的改动。

> **给用户：**插件会收到用它时输入的编码、拼音和候选词，以及光标前的文字；它是以你的账户权限运行的程序，可能
> 联网、读写文件。知意不审查第三方插件，也无法对它们作任何保证。只运行你信得过的插件。

三步做一个：

```powershell
# 1. 复制模板，文件夹名就是插件 id
New-Item -ItemType Directory -Force $env:USERPROFILE\zhiyi\plugins | Out-Null
Copy-Item -Recurse plugins\template $env:USERPROFILE\zhiyi\plugins\my-plugin
# 2. 改 main.py 和 plugin.json，然后检查（会运行插件）
python plugins\tools\zhiyi_plugin_check.py check $env:USERPROFILE\zhiyi\plugins\my-plugin
# 3. 设置 > 高级 > 实验性功能：自定义模型：打开开关，选插件，确认，应用
```

数据文件夹改过的用户，插件放在 `<数据文件夹>\zhiyi\plugins\`。改了 `plugin.json` 要重新确认；改了插件的任何
文件后在设置里点“重新加载”。日志在插件文件夹的 `plugin.log`。

最小的选词插件：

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
- 想保持内置结果就返回 `None`。只给部分候选打分时，只有打了分的候选能排到第一位。
- 没有速度限制：先显示内置结果，插件答复后刷新。只有启动超过 120 秒或 60 秒毫无答复才会被结束。
- 示例和文档里不要用 `python -I`：它会让 Python 忽略 `PYTHONUTF8` 等环境变量，也让它导入不到插件文件夹里的模块。

## 许可

本仓库以 Apache-2.0 发布（见 [LICENSE](LICENSE)）。示例用到的第三方软件和模型各有自己的许可，本仓库不包含
也不下载它们。知意输入法本体以 GPL-3.0 发布；插件是单独的程序，通过管道通信。训练代码和训练数据不在这里发布。

## English

Material for extending [Zhiyi IME](https://github.com/dd1000001000/zhiyi_ime): documentation, formats,
templates, examples and tools.

- **Model plugins** (experimental, off by default): a separate program the input method's service runs to
  suggest next words and/or choose among candidates, speaking JSON-RPC over stdin/stdout. Read
  [plugins/docs/protocol.en.md](plugins/docs/protocol.en.md), copy `plugins/template`, check it with
  `python plugins/tools/zhiyi_plugin_check.py check <folder>` (this runs the plugin), then turn it on under
  Settings > Advanced. `plugins/python/zhiyi_plugin.py` is a standard-library helper.
- **Skins**: `skills/zhiyi-skin/` and `skins/`.
- **AI agents**: see `skills/`.

A plugin receives the codes, pinyin and candidate lists typed with it and the text before the caret, and
runs with the user's rights. Zhiyi does not review third-party plugins and promises nothing for them.

Apache-2.0. Third-party software and models used by the examples have their own licences and are not
included.
