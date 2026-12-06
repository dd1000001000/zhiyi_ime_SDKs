# my-text-bigram

只用 Python 标准库的示例：从 `texts\` 里的 `.txt`（你自己写的、有权使用的文字）统计“前面这几个字后面常接什么”，
做联想和选词。完全离线。它是计数模型，不是神经网络，目的是演示协议。

- 联想：上文以汉字结尾、末尾 2~3 个字在文章里出现过时给出常接的字词；英文模式给出常接的单词；没见过就“没有意见”（用内置模型）。
- 选词：`"combine": "add"`，在内置模型的分数上加分；文章里分不出高下时返回 `None`，内置顺序不变。
- 换成自己的文章：删掉 `texts\sample.txt`，放进你的 `.txt`（UTF-8 或 GB18030，最多读 2 MB），
  在设置里点“重新加载”。`plugin.json` 的 `env` 里可以用 `MY_TEXT_DIR` 指定别的文件夹。

安装：把本文件夹复制到 `%USERPROFILE%\zhiyi\plugins\my-text-bigram\`。需要 `PATH` 里有 Python 3.8 以上。

A standard-library example: it counts what follows what in your own `.txt` files under `texts\` and uses
that for next words and word choice (`"combine": "add"`). Offline; a counting model meant to show the
protocol.
