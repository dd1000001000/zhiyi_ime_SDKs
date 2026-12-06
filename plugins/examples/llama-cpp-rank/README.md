# llama-cpp-rank

用 GGUF 语言模型给候选打分（ln P(候选 | 上文)），选词插件。

**需要你自己准备**（本 SDK 不下载任何东西）：

1. `pip install llama-cpp-python`（装在 `command` 用的那个 Python 里）；
2. 一个 GGUF 模型，放进本文件夹并命名为 `model.gguf`，或在 `plugin.json` 的 `env` 里把 `ZHIYI_GGUF`
   改成它的路径。续写（base）模型比对话模型合适。注意模型自己的许可证。

没有时间限制：模型慢只是候选框晚一点刷新。加载模型超过 120 秒会被判为启动失败。

这个示例按 llama-cpp-python 公开的接口编写，知意没有实测过它和具体模型的组合；装好后先运行
`zhiyi_plugin_check.py check` 和 `bench`。

Word choice with a GGUF model via llama-cpp-python. You install the package and provide the model
yourself; not tested by Zhiyi against a real model.
