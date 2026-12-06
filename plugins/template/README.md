# 插件模板

1. 把本文件夹整个复制到 `%USERPROFILE%\zhiyi\plugins\<id>\`，文件夹名就是插件 id
   （小写字母、数字、`.`、`_`、`-`）。
2. 改 `plugin.json`（名字、说明、要做的事）和 `main.py`。`zhiyi_plugin.py` 不用改。
3. 先检查：`python <SDK>\plugins\tools\zhiyi_plugin_check.py check <插件文件夹>`
4. 在“设置 > 高级 > 实验性功能：自定义模型”里打开并确认。

Copy this folder to `%USERPROFILE%\zhiyi\plugins\<id>\`, edit `plugin.json` and `main.py`, check it
with `zhiyi_plugin_check.py check <folder>`, then turn it on under Settings > Advanced.
