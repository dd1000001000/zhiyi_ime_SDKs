# my-text-bigram

只用 Python 标准库的示例：从 `.txt`（你自己写的、有权使用的文字）统计“前面这几个字后面常接什么”，
做联想、选词和组句。完全离线。它是计数模型，不是神经网络，目的是演示协议。

- 联想：上文以汉字结尾、末尾 2~3 个字在文章里出现过时给出常接的字词；英文模式给出常接的单词；没见过就“没有意见”（这次不出联想：选了插件的联想没有内置模型顶替）。
- 选词：按字词在你的文章里出现的多少给词打分；文章里分不出高下时返回 `None`，词保持词库的默认顺序（选了插件的场景由插件负责，没有内置模型的分数可加）。
  同一个 `rank` 也管英文单词补全（`request.scheme == "english"`）：文章里常跟在上文最后一个单词后面的候选排前面，其他的留在后面。
- 组句：给默认组句器的整句打分，相邻两字在你的文章里一起出现得越多越靠前；分不出高下时返回 `None`（保持默认顺序）。
- 换成自己的文章：在插件的数据文件夹里建 `texts\`，即 `%LOCALAPPDATA%\zhiyi\plugin-data\my-text-bigram\texts\`
  （“设置 > 模型 > 已安装的模型”里选中这个插件点“打开插件数据文件夹”），放进你的 `.txt`（UTF-8 或 GB18030，最多读 2 MB），
  在设置里点“重新加载”。数据文件夹不属于插件，里面的文章随便改都**不用重新确认**；这个文件夹不存在时读插件自带的
  `texts\sample.txt`。改插件文件夹里的任何文件（包括那里的 `texts\`）就是改了插件，点“重新加载”时要重新确认。
  `plugin.json` 的 `env` 里可以用 `MY_TEXT_DIR` 指定别的文件夹。

安装：把本文件夹复制到 `%USERPROFILE%\zhiyi\plugins\my-text-bigram\`。需要 `PATH` 里有 Python 3.8 以上。
本文的路径是 Windows 的；平台说明见 https://github.com/dd1000001000/zhiyi_ime_SDKs
（`docs/windows.md`、`docs/macos.md`，知意的 macOS 版尚未发布）。

A standard-library example: it counts what follows what in your own `.txt` files and uses
that for next words, word choice and sentence composition. A scenario with a plugin is served by the plugin alone (no built-in model scores or falls back), so when the texts say
nothing it answers `None`: default order, no next words. Offline; a counting model meant to show the
protocol.

Your own texts: make `texts\` in the plugin's data folder, `%LOCALAPPDATA%\zhiyi\plugin-data\my-text-bigram\texts\`
(Settings > Models > Installed models: select the plugin and click "Open plugin data folder"), put your `.txt` files there
(UTF-8 or GB18030, 2 MB read at most) and click "Reload". The data folder is not part of the plugin, so
changing the texts there **needs no new confirmation**; while that folder is missing, the packaged
`texts\sample.txt` is read. Changing any file in the plugin's own folder (its `texts\` included) changes the
plugin, and "Reload" asks for the confirmation again. `MY_TEXT_DIR` in the `env` of `plugin.json` names
another folder. The paths here are the Windows ones; platform notes (`docs/windows.md`, `docs/macos.md`; the Mac
version of Zhiyi is not released): https://github.com/dd1000001000/zhiyi_ime_SDKs
