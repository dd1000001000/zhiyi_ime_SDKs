# Windows

[macOS](macos.md) · [English](#english)

本仓库其余文档里随平台不同的部分，Windows 版知意（1.8.0 或更新版本）是下面这样。

## 文件夹和文件

| 内容 | 位置 | 选了数据位置时 |
|---|---|---|
| 插件文件夹 | `%USERPROFILE%\zhiyi\plugins\<id>\` | `<数据位置>\zhiyi\plugins\<id>\` |
| 插件数据文件夹（`data_dir`） | `%LOCALAPPDATA%\zhiyi\plugin-data\<id>\` | `<数据位置>\zhiyi\local\plugin-data\<id>\` |
| 插件日志 | 数据文件夹里的 `plugin.log` | 同左 |
| 确认记录 | `%LOCALAPPDATA%\zhiyi\plugin_consent.json` | `<数据位置>\zhiyi\local\plugin_consent.json` |
| 插件状态 | `%LOCALAPPDATA%\zhiyi\plugin_status.json` | `<数据位置>\zhiyi\local\plugin_status.json` |
| 皮肤读取结果 | `%LOCALAPPDATA%\zhiyi\skin_status.json` | `<数据位置>\zhiyi\local\skin_status.json` |

删除插件时，数据文件夹也一起移到回收站。

## 检查和打包插件

```powershell
# 1. 复制模板到你自己的工作文件夹，文件夹名就是插件 id
Copy-Item -Recurse plugins\template D:\work\my-plugin
# 2. 改 main.py 和 plugin.json，然后检查（会运行插件）
python plugins\tools\zhiyi_plugin_check.py check D:\work\my-plugin
# 3. 打成 zip（plugin.json 在最上层，文件名 = 插件 id；现成的 Python / PowerShell 代码见 plugins/template/AGENTS.md），
#    设置 > 模型 > 已安装的模型 > 导入… 选这个 zip；在“使用哪个模型”里为某个场景选中插件，确认，应用
```

## command[0] 如何变成程序

用户在设置里确认时解析一次：

- 绝对路径：直接用；
- 含 `\` 或 `/` 的相对路径：从插件文件夹算起；
- 只写 `xxx.exe`：先找插件文件夹，再找 `PATH`；
- 只写名字（`python`）：补上 `.exe`，在 `PATH` 的绝对目录里找；不找当前目录和知意的安装目录。
  注意用的是用户确认时设置程序看到的 `PATH`，`env` 里的 `PATH` 不参与；
- `.bat`、`.cmd`、`.ps1` 被拒绝；最终必须是存在的 `.exe`。

参数按 `CommandLineToArgvW` 的规则加引号，含空格、引号的参数原样到达。`command_macos` 在 Windows 上被忽略。

## 进程和确认

- 插件进程没有窗口；优先级低于正常（BELOW_NORMAL），语音会话等它时（按下语音键到识别结束）为正常优先级。
- 子进程和插件在同一个作业对象里，插件被结束时一起结束。
- 插件只继承标准输入、输出、错误这三个句柄；它以你的账户权限运行。
- 确认记录里的本机标识是 Windows 本机标识。

## 密钥和环境变量

- 密钥放在插件数据文件夹里的一个文件，如 `api_key.txt`。在“设置 > 模型”里选中插件，点“打开插件数据文件夹”就能找到。
- 知意的后台服务在登录 Windows 时启动。之后新设的环境变量它看不到，要重新登录。

## 皮肤工具和字体

皮肤需要知意 1.8.0 或更新版本。`zhiyi-skin.exe` 和 `zhiyi-server.exe` 装在一起，文件夹随版本变化：

```powershell
$zhiyi = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ZhiyiIME').InstallLocation
$skin = Join-Path $zhiyi 'zhiyi-skin.exe'
& $skin help
```

常用命令：`new` 从模板新建，`validate` 检查，`preview` 画预览图，`apply` 复制到皮肤文件夹并启用（会改用户设置），
`reset` 回到内置外观。完整列表和步骤见 [skills/zhiyi-skin/SKILL.md](../skills/zhiyi-skin/SKILL.md)。

字体写 Windows 的字体名（如 `Microsoft YaHei`、`KaiTi`、`Consolas`），名字要短于 32 个字符（GDI 的限制）。格式见
[skin-format.md](../skills/zhiyi-skin/references/skin-format.md)。

## English

What the rest of this repository leaves to the platform, as it is for Zhiyi for Windows (1.8.0 or newer).

### Folders and files

| What | Where | With a chosen data location |
|---|---|---|
| Plugin folder | `%USERPROFILE%\zhiyi\plugins\<id>\` | `<data location>\zhiyi\plugins\<id>\` |
| Plugin data folder (`data_dir`) | `%LOCALAPPDATA%\zhiyi\plugin-data\<id>\` | `<data location>\zhiyi\local\plugin-data\<id>\` |
| Plugin log | `plugin.log` in the data folder | the same |
| Consent record | `%LOCALAPPDATA%\zhiyi\plugin_consent.json` | `<data location>\zhiyi\local\plugin_consent.json` |
| Plugin status | `%LOCALAPPDATA%\zhiyi\plugin_status.json` | `<data location>\zhiyi\local\plugin_status.json` |
| Skin load result | `%LOCALAPPDATA%\zhiyi\skin_status.json` | `<data location>\zhiyi\local\skin_status.json` |

Deleting a plugin sends its data folder to the Recycle Bin too.

### Checking and packing a plugin

```powershell
# 1. Copy the template into a working folder of your own; the folder's name is the plugin id
Copy-Item -Recurse plugins\template D:\work\my-plugin
# 2. Edit main.py and plugin.json, then check (this runs the plugin)
python plugins\tools\zhiyi_plugin_check.py check D:\work\my-plugin
# 3. Zip it (plugin.json at the top level, file name = plugin id; ready code in plugins/template/AGENTS.md), then
#    Settings > Models > Installed models > Import…; choose it under Which model to use, confirm, Apply
```

### How command[0] becomes a program

Resolved once, when the user confirms in Settings:

- an absolute path is used as it is;
- a relative path with `\` or `/` starts at the plugin's folder;
- a bare `xxx.exe` is looked for in the plugin's folder, then in `PATH`;
- a bare name (`python`) gets `.exe` and is looked for in the absolute folders of `PATH`; never the
  current folder or Zhiyi's install folder. It is the `PATH` Settings sees; a `PATH` in `env` plays
  no part;
- `.bat`, `.cmd`, `.ps1` are refused; the result must be an existing `.exe`.

Arguments are quoted by the `CommandLineToArgvW` rules. `command_macos` is ignored on Windows.

### Process and consent

- The plugin's process has no window; it runs below normal priority (normal while a voice session waits for it: from
  the voice key until recognition ends).
- Child processes are in the same job object and end with the plugin.
- Only the three standard handles are inherited; the plugin runs with your account's rights.
- The machine identifier in the consent record is the Windows machine identifier.

### Keys and environment variables

- Put a key into a file in the plugin's data folder, e.g. `api_key.txt`. Select the plugin in Settings > Models and click "Open plugin
  data folder" to get there.
- Zhiyi's background service starts when you sign in to Windows. It does not see an environment variable set later: sign in again.

### Skin tool and fonts

Skins need Zhiyi 1.8.0 or newer. `zhiyi-skin.exe` is installed next to `zhiyi-server.exe`, in a folder that changes
with each version:

```powershell
$zhiyi = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ZhiyiIME').InstallLocation
$skin = Join-Path $zhiyi 'zhiyi-skin.exe'
& $skin help
```

Main commands: `new` (from a template), `validate`, `preview`, `apply` (copies into the skins folder and switches to it;
changes the user's settings), `reset` (back to a built-in look). The full list and the steps:
[skills/zhiyi-skin/SKILL.md](../skills/zhiyi-skin/SKILL.md).

Use Windows font names (`Microsoft YaHei`, `KaiTi`, `Consolas`), shorter than 32 characters (a GDI limit). The format:
[skin-format.md](../skills/zhiyi-skin/references/skin-format.md).
