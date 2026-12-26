# 插件模板

**用 AI 编程助手：**把本文件夹整个交给它，说“把我的模型接进知意输入法”。它会读 [AGENTS.md](AGENTS.md)：问你用什么模型、
要做联想/选词/组句哪几个，改 `plugin.json` 和 `main.py`，自测，打成 zip。你只需要在“设置 > 模型 > 已安装的模型 > 导入…”里选这个
zip，在“设置 > 模型 > 使用哪个模型”里场景的下拉框里选它，并自己确认对话框。

**自己做：**

1. 把本文件夹复制一份，改成插件 id 的名字（小写字母、数字、`.`、`_`、`-`）。
2. 改 `plugin.json`（名字、说明、要做的事：联想 `next`、选词 `rank`、组句 `compose`，用到哪个写哪个）和 `main.py`。选词 `rank` 也负责英文单词补全（`request.scheme == "english"`，不会处理就返回 `None`）；联想返回 `{"text": 词, "p": 概率}` 的列表（`p` 可选）。`zhiyi_plugin.py` 不用改。
   选了插件的场景完全由插件负责，不会再用知意内置模型（插件答不上来时：选词、组句按词库顺序，联想不显示）。组句可以只打分，也可以自己写整句（`plugin.json` 里 `"generate": true`，`main.py` 的 `compose` 返回 `{"sentences": [("文字", 分数)]}`；知意会检查读音，对不上拼音的句子会丢掉）。
3. 先检查：`python <SDK>\plugins\tools\zhiyi_plugin_check.py check <插件文件夹>`（`<SDK>` 是本文件夹所在 SDK 的根目录，即 `..\..`；检查会运行插件。macOS 上写 `python3`，路径用 `/`）
4. 打成 zip，`plugin.json` 直接放在 zip 的最上层，文件名用插件 id（如 `my-plugin.zip`；打包的现成代码见 AGENTS.md 第 2 节第 6 步）。
5. “设置 > 模型 > 已安装的模型”里点“导入…”选这个 zip（设置里只能导入 zip，不能导入文件夹），在“使用哪个模型”里某个场景的下拉框里选中它并确认。

翻译（`translate`）和语音（`voice`）插件也用这个模板写：见 AGENTS.md 第 5 节和协议第 7 节。
高级模型的混输、改错、自动记忆（`convert`、`correct`、`remember`，需要知意 1.9.4）见 AGENTS.md 第 6 节和协议第 8 节；
接聊天接口从 `examples/openai-compatible` 改起更快。

平台差别（目录、命令查找、权限等）/ platform differences: https://github.com/dd1000001000/zhiyi_ime_SDKs
（`docs/windows.md`、`docs/macos.md`）。

Hand this whole folder to an AI coding agent and say "connect my model to Zhiyi IME": it reads
[AGENTS.md](AGENTS.md) (Chinese), asks what model you have and which scenarios you want, edits
`plugin.json` and `main.py`, checks the plugin and builds the zip. By hand: copy the folder under the plugin id,
edit `plugin.json` and `main.py`, check it with `zhiyi_plugin_check.py check <folder>` (run it with `python3` on macOS), zip it with `plugin.json` at the top
level of the zip (Settings imports a .zip only), then Settings > Models > Installed models > Import…, choose it for a scenario
under Settings > Models > Which model to use and confirm. Capabilities: convert, correct and remember (the advanced model, Zhiyi 1.9.4 or newer; protocol section 8), next, rank (words; English word completion too, `request.scheme == "english"`, answer `None` for schemes you do not handle), compose (whole sentences), translate (learning-mode glosses) and voice (speech recognition; protocol section 7). Next words are `{"text": ..., "p": ...}` objects (`p` optional). A scenario with a plugin is served by the plugin alone: the built-in model
does not run for it and is no fallback (a plugin that cannot answer leaves the default order, and no next words). A compose plugin may also write
sentences (`"generate": true`, return `{"sentences": [("text", score)]}`); Zhiyi drops any that do not read as the typed pinyin.
