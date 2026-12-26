# macOS

[Windows](windows.md) · [English](#english)

**知意的 macOS 版尚未发布**，它的插件宿主和皮肤绘制还没有写。本页分开写今天就成立的事和已经定下、但仍可能改变的计划。
仓库里其余没有注明 macOS 的行为说的是 Windows。

## 现在

- 还没有任何已发布的知意读 `command_macos`。本仓库的检查工具在 macOS 上读它（代替 `command`），Windows 忽略。
- 检查工具能在 macOS 上运行（Python 3.8 以上）：命令里的 `python` 写成 `python3`（那里通常没有 `python`），路径用 `/`：

  ```sh
  python3 plugins/tools/zhiyi_plugin_check.py check <插件文件夹>
  ```

- 检查工具不经过 shell 运行插件：`command` 第一项是绝对路径、插件文件夹里的相对路径，或终端 `PATH` 里的名字；不能直接
  运行以 `#!` 开头的脚本，要写解释器。访达的 `.DS_Store`、`._*` 不算改动。
- `llama-cpp-rank`、`faster-whisper` 示例：在插件文件夹外面建虚拟环境，在里面装 `llama-cpp-python` 或 `faster-whisper`（Homebrew 的 Python 不让直接
  `pip install`），`command_macos` 写它的 `bin/python` 的绝对路径。
- 皮肤：没有 macOS 的 `zhiyi-skin`。可以复制模板改 `skin.json` 和图片；JSON Schema 检查不读图片，也查不全各项限制；
  `validate`、`preview`、`apply` 需要 Windows。
- 字体：Windows 的字体名不是 macOS 的字体。想让皮肤将来在 Mac 上也合适，在 `font.fallback` 里 Windows 名字后面加
  `PingFang SC`、`Songti SC`、`Kaiti SC`、`Menlo`。
- 图片：按 sRGB 导出（Display P3 导出和 macOS 截图在 Windows 上颜色会不一样）；144 dpi 标记没有作用，写 `scale` 2；
  `src` 的大小写要和文件名一致，`skin.json` 用小写。

## 计划（已定，尚未实现，可能改变）

- 插件不经过 shell 启动，也不靠 `#!` 行直接运行脚本。
- 插件包里不接受符号链接，所以虚拟环境要放在插件文件夹外面。
- 包摘要不算 `.DS_Store` 和 `._*`。
- 插件不获得输入法的隐私权限。
- 终端里不用插件。

## English

**The macOS version of Zhiyi is not released**; its plugin host and skin drawing are not written. This page keeps apart
what is true today and what is decided but may still change. Elsewhere in this repository, behaviour not marked as macOS
is that of Windows.

### Today

- No released Zhiyi reads `command_macos`. The check tool of this repository reads it on macOS (in place of `command`);
  Windows ignores it.
- The check tool runs on macOS (Python 3.8 or newer): type `python3` for `python` (there is usually no `python`) and `/`
  in paths:

  ```sh
  python3 plugins/tools/zhiyi_plugin_check.py check <plugin folder>
  ```

- The check tool runs the plugin without a shell: the first part of `command` is an absolute path, a path inside the
  plugin's folder or a name on the terminal's `PATH`; a script starting with `#!` is not run directly, so name the
  interpreter. Finder's `.DS_Store` and `._*` do not count as changes.
- The `llama-cpp-rank` and `faster-whisper` examples: make a virtual environment outside the plugin folder, install
  `llama-cpp-python` or `faster-whisper` into it
  (Homebrew's Python refuses a direct `pip install`) and give the absolute path of its `bin/python` in `command_macos`.
- Skins: there is no macOS `zhiyi-skin`. You can copy a template and edit `skin.json` and the pictures; a JSON Schema
  check does not read the pictures or check every limit; `validate`, `preview` and `apply` need Windows.
- Fonts: Windows font names are not macOS fonts. For a skin that should also suit the Mac later, add `PingFang SC`,
  `Songti SC`, `Kaiti SC`, `Menlo` to `font.fallback` after the Windows names.
- Pictures: export in sRGB (Display P3 exports and macOS screenshots look different on Windows); a 144 dpi tag does
  nothing, write `scale` 2; match the file name's letter case in `src` and name `skin.json` in lower case.

### Planned (decided, not built, may change)

- Plugins are started without a shell, and a script is not launched through its `#!` line.
- Symbolic links are refused in a plugin package, so a virtual environment goes outside the plugin folder.
- `.DS_Store` and `._*` are left out of the package digest.
- Plugins do not get the input method's privacy permissions.
- No plugins in terminals.
