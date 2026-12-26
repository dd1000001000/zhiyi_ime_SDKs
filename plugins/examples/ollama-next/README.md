# ollama-next

用本机 Ollama 里的模型做联想：续写上文几次，取每次开头的词。

**需要你自己准备**（本 SDK 不下载任何东西）：安装并运行 [Ollama](https://ollama.com)，拉取一个模型，
在 `plugin.json` 的 `env` 里把 `OLLAMA_MODEL` 改成它的名字。续写（base）模型比对话模型合适。
不需要任何 Python 包。注意模型自己的许可证。

上文发给 `OLLAMA_URL`（默认 `http://127.0.0.1:11434`，即本机）。改成别的地址就是把你输入的内容发到那里。

Ollama 没开或没有这个模型时插件回答错误，联想不显示（选了插件的联想没有内置模型顶替），“设置 > 模型”里写着原因。

Next words from a model served by a local Ollama (which you install, with a model you pull). No Python
packages. The text before the caret is sent to `OLLAMA_URL`, this computer by default.
