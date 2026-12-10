# llama-cpp-rank

用 GGUF 语言模型给候选打分（ln P(候选 | 上文)），选词（`rank`）和组句（`compose`）插件：两者都是给候选打分，组句时候选是整句。

**需要你自己准备**（本 SDK 不下载任何东西）：

1. `pip install llama-cpp-python`（装在 `command` 用的那个 Python 里；macOS 的做法见
   <https://github.com/dd1000001000/zhiyi_ime_SDKs/blob/main/docs/macos.md>，知意的 macOS 版尚未发布）；
2. 一个 GGUF 模型，放进本文件夹并命名为 `model.gguf`，或在 `plugin.json` 的 `env` 里把 `ZHIYI_GGUF`
   改成它的路径。续写（base）模型比对话模型合适。注意模型自己的许可证。

没有时间限制：模型慢只是候选框晚一点刷新。加载模型超过 120 秒会被判为启动失败。

上文最长可以设到 1024 字（“设置 > 模型”里选词、组句两行的“上文”）。模型窗口默认 512 个词元，放不下时只用离光标最近的一段；
上文设得长时，在 `env` 里把 `ZHIYI_CTX` 调大（如 `"2048"`，占内存更多、更慢）。

这个示例按 llama-cpp-python 公开的接口编写，知意没有实测过它和具体模型的组合；装好后先运行
`zhiyi_plugin_check.py check` 和 `bench`。

Word choice and sentence composition with a GGUF model via llama-cpp-python. You install the package and provide the model
yourself; not tested by Zhiyi against a real model. For macOS (that version of Zhiyi is not released) see
https://github.com/dd1000001000/zhiyi_ime_SDKs/blob/main/docs/macos.md. The context may be up to 1024 characters; the model's window
(`ZHIYI_CTX` in `env`, 512 tokens by default) keeps the tail nearest the caret, so raise it for long context settings.
