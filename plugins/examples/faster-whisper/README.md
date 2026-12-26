# faster-whisper

用本机的 Whisper 模型做语音识别：说完后一次识别（`"mode": "final"`），在 CPU 上跑，录音不离开这台电脑。

**需要你自己准备**（本 SDK 不下载任何东西）：

1. 给插件用的 Python 装上 `faster-whisper`。装在虚拟环境里时，把虚拟环境放在插件文件夹外面，`command` 的第一项写它的 Python 的绝对路径。
2. 一个 CTranslate2 格式的 Whisper 模型（如 `whisper-large-v3-turbo` 的 int8 版），也放在插件文件夹外面。
3. 在 `plugin.json` 的 `env` 里把 `WHISPER_MODEL` 写成模型文件夹的绝对路径。注意模型自己的许可证。

用自己的录音测（16 kHz、单声道、16 位的 `.wav`）：

```
python ../../tools/zhiyi_plugin_check.py check . --wav 录音.wav
```

- 太短的录音 Whisper 会编出一句话，所以不到 0.4 秒的当作没说话。
- 插件 10 分钟没用就会停，下次按语音键要重新加载模型。

Speech recognition by a Whisper model on this computer: the whole recording at once, on the CPU. Install `faster-whisper` and get a
model in CTranslate2 format yourself, both outside the plugin's folder, and write the model's folder into `WHISPER_MODEL` in
`plugin.json`.
