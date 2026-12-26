# openai-compatible

用 DeepSeek、Ollama 或别的“OpenAI 兼容”聊天接口做混输、改错、自动记忆、选词和联想。只用 Python 标准库，
电脑上要先装好 Python 3.8 或更新版本，命令行里能运行 `python`。
**需要知意 1.9.4 或更新版本**，更旧的版本会拒绝整个插件。

**打的字会发到 `CHAT_URL`**（默认是 DeepSeek，在网上）。各项发什么见[协议](../../docs/protocol.md)。云端接口按量收费，
选词每次停键、联想每次上屏都要问一次。

提示词的开头是固定的，“上文”的开头也会保持一段时间，所以上文选得长时，服务的前缀缓存能省不少钱，但不会快多少。
DeepSeek 按 128 个 token 一级一级命中，短于约 256 个 token 的提示词用不上。

## 用 DeepSeek

1. 到 DeepSeek 的网站建一个 API 密钥。
2. 把本文件夹打成 zip（见 [../../template/AGENTS.md](../../template/AGENTS.md) 第 2 节第 6 步），在“设置 > 模型”里导入。
3. 选中这个插件，点“打开插件数据文件夹”，在里面新建 `api_key.txt`，只写密钥。
   也可以设环境变量 `CHAT_API_KEY`，设好后要重新登录系统，知意才看得到。
4. 在“设置 > 实验室 > 高级模型”里，给要用的功能选这个插件，看清确认框，点“应用”。

**不要把密钥写进 `plugin.json` 或放进 zip。** 它会显示在确认框里，也会跟着 zip 传出去。换密钥只改 `api_key.txt`，马上生效。

## 换成别的服务

改 `plugin.json` 里的 `env`，改完要重新确认：

| 变量 | DeepSeek | 本机 Ollama 的例子 |
|---|---|---|
| `CHAT_URL` | `https://api.deepseek.com` | `http://127.0.0.1:11434/v1` |
| `CHAT_MODEL` | `deepseek-flash` | `ollama list` 里的名字 |
| `CHAT_OPTIONS` | `{"thinking": {"type": "disabled"}}` | `{}` |

- 知意请求的是 `CHAT_URL` 加上 `/chat/completions`。
- 服务有哪些模型，用 `GET <CHAT_URL>/models` 查。
- `CHAT_OPTIONS` 是加进每次请求的 JSON。**要关掉思考**，不然选词和联想来不及；各家的写法不同，看它的文档。
- 只连本机的服务时，把 `"cloud": true` 改成 `false`。网上的服务用 `https`，密钥才不会明文传出去。
- 不走系统代理。

## 自己测

`check` 会真的请求 `CHAT_URL`，发的是工具里写好的句子。把 `api_key.txt` 放在一个临时文件夹里，用 `--data-dir` 指给它：

```
python ../../tools/zhiyi_plugin_check.py check . --data-dir <临时文件夹>
```

提示词在 `main.py` 开头。想让改错顺便润色，就改 `CORRECT`。

## English

Mixed typing, correction, automatic notes, word choice and next words by DeepSeek, Ollama or another service with OpenAI's chat
interface. Standard library only; Python 3.8 or newer must be installed and on `PATH`. **Needs Zhiyi 1.9.4 or newer.** What you type
is sent to `CHAT_URL`. The address, the model and extra request members (`CHAT_OPTIONS`; turn "thinking" off there) are in `env` in
`plugin.json`. The key goes into `api_key.txt` in the plugin's data folder or the environment variable `CHAT_API_KEY`, never into the
package. For a service on this computer, set `"cloud"` to `false`.
