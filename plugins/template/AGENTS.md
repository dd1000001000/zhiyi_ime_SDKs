# 知意输入法模型插件：给 AI 助手（和人）的说明

本文件夹是知意输入法（Zhiyi IME）的一个**模型插件模板**：`plugin.json` + `main.py` + `zhiyi_plugin.py`。
用户把它交给你并说“把我的模型接进知意”时，按本文做。和用户交流时用用户的语言。
自测工具 `zhiyi_plugin_check.py` **不在本文件夹里**，在 SDK 的 `plugins/tools/`；本文件夹在 SDK 里时它是 `..\tools\`（`<SDK>` = `..\..`）。
只拿到了本文件夹、找不到 SDK 时：请用户给 SDK 路径（不要去网上下），或者用第 2 节第 5 步末尾的最小自测脚本。
协议 0 是实验性的；完整协议在 SDK 的 `plugins/docs/protocol.md`（英文 `protocol.en.md`），用户说明在
docs/model-plugins.md（<https://github.com/dd1000001000/zhiyi_ime>）。本文和它们不一致时，以协议文档为准。
本文的目录和命令是 Windows 的；平台差别见 https://github.com/dd1000001000/zhiyi_ime_SDKs 的
`docs/windows.md` 和 `docs/macos.md`（知意的 macOS 版尚未发布）。

## 1. 插件是什么

插件是知意后台服务 `zhiyi-server.exe` 启动的**一个独立程序**（任何语言，模板用 Python），用标准输入输出和它交换
JSON-RPC 2.0 消息，每条一行 UTF-8 JSON。一个插件可以做这些事（`plugin.json` 的 `capabilities`）：`next`、`rank`、`compose`、
`translate`、`voice`，以及高级模型用的 `convert`、`correct`、`remember`。前三个是打字时的场景：

| 场景 | 方法 | 什么时候被问 | 收到什么 | 必须返回 |
|---|---|---|---|---|
| 联想 | `next` | 上屏一个词之后（“常规”页的联想开关要开） | `lang`（`zh`/`en`）、`context`（光标前的文字，换行是 `\n`，可为空）、`count`（1~10） | 词列表（每项 `{"text","p"}`），最好的在前 |
| 选词 | `rank` | 拼音（全拼/首字母/双拼）或五笔第一页，覆盖整个编码的**词**至少 2 个，且第一个这样的候选是词；**还有英文单词模式下的英文单词补全**（`scheme` 为 `english`） | `scheme`（`pinyin`/`wubi`/`english`）、`input`（`english` 时是打的字母）、`pinyin`（`gong'shi`，五笔为空，`english` 没有）、`context`、`candidates`（`text` + `kind:"word"`） | 每个候选一个分数 |
| 组句 | `compose` | **只有拼音**：页面上第一个覆盖整个编码的候选是默认组句器拼出的整句（不是词库里的词），这样的整句 ≥ 2 个（`generate` 插件 ≥ 1 个） | 字段同 `rank`，`candidates` 是 1~16 个**提示**：默认组句器的整句（`kind:"sentence"`，没有模型打过分） | 每个提示一个分数，和/或你自己写的整句 `sentences` |

同一页上选词和组句至多问一个。两者之外的候选（固定位置的自定义短语、日期、emoji、英文词）不动。
翻译（`translate`，学习模式里候选旁的释义）和语音（`voice`，语音识别）见第 5 节。
混输、改错、自动记忆（`convert`、`correct`、`remember`）和高级选词、高级联想（也是 `rank`、`next`）见第 6 节。

**插件取代内置模型。** 选词、组句、联想是三个互相独立的场景，用户在设置里给每个场景分别选“知意内置”或一个插件，怎么搭配都行。
**选了你的插件的场景，完全由你的插件负责**：知意内置模型不为这个场景打分、不写句子、不出联想，你答不上来时（返回 `None`、出错、
超时、没确认、私密输入框）也**不会改用内置模型**：选词、组句保持默认顺序（词库 / 词频顺序，和关掉推荐模型时一样），联想不显示。
所以请求里的候选是默认顺序，不是内置模型排过的顺序。英文单词补全属于选词：选了选词插件，英文补全也交给你的 `rank`（`scheme` 是 `"english"`，
见下面“英文单词补全”）；你答不上来时按词频排，同样不会改用内置模型。

### 返回值

- **next**：`{"words":[{"text":"很好","p":0.31},{"text":"不错"}]}`：每项是对象，`p`（概率，0~1）可选，不知道就不写（纯字符串旧格式仍被接受，
  新写的插件只用对象；`check` 对字符串给 warning）。辅助模块里返回 `[Word("很好", 0.31), Word("不错")]`（也接受 `{"text","p"}`、`(text, p)`、纯字符串，
  但**总是输出对象**）。带 `p` 且小于 `laya.next_min_probability`（默认 0.001）的词被去掉；超过 32 个 UTF-16 单元、含控制字符
  （换行、制表符）或双向控制符、全是空白（含 U+3000、零宽字符）、重复的词也被去掉，不带首尾空格（词中间的空格可以，如 `thank you`）。
  `"p": null` 等于不带 `p`。
  **联想选了插件时，词全由插件给**：返回 `[]` 或 `None`（`result: null`）、出错、超时都是这次不出联想，**不会**改用内置模型；
  联想要等插件答复才显示，所以 `next` 要快。
- **rank**：`{"scores":[…]}`，和 `candidates` 一一对应，**越大越好**（logit 或 ln p）；某项 `None`
  = 对这个候选没有意见；整体返回 `None` = 保持默认顺序（想弃权就这样做，不要全给 0）。
  整体 `None` 会按这次输入缓存，不再问，所以**出错时要抛异常，不要返回 `None`**。
  **只有给了分数的候选能排到第一位**。至少给两个词打分（用在高级选词时，只有一个分数等于没有意见）。长度不对、有布尔值，整体当没有意见。
  `rank` 只**重排**词典里的词，不能加词；只移动胜出的一个到第一位，其余顺序不变。用户开了“常规”页的“只把拼音完全对上的候选提到首位”（默认关）
  且有候选把每个音节完整拼出（开着模糊音时模糊读法也算）时，只有这些候选能被你的分数排到第一位。
  - **英文单词补全**（`scheme` 为 `"english"`）：请求是 `{"scheme":"english","input":"th","context":"Thank you for ","candidates":[{"text":"the","kind":"word"},…]}`，
    **没有 `pinyin` 字段**；`input` 是打的字母，`candidates` 是知意为这些字母列出的单词（至少 2 个，词频顺序）。答复还是 `{"scores":[…]}`，但排序规则不同：
    所有有分数的候选稳定地按分数从高到低排到前面，没分数（`None`）的保持原顺序排在后面；整体 `None` = 保持词频顺序。辅助模块里 `request.is_english`
    为真，`request.pinyin` 为空。**选词插件要对所有 scheme 作答，不会处理的就弃权**（返回 `None`）：不需要在清单里为英文声明什么，
    不要对不认识的 scheme 报错，更不要回“方法不存在”（会停用整个选词）。选了选词插件时英文补全不会改用内置模型；你答不上来就是词频顺序。
- **compose**：有两种做法，可以一起用。所有句子读音相同，分数给**每个字的对数概率之和**，不要按长度归一化；`scores` 和 `sentences`
  用同一个刻度。
  - **挑**：`{"scores":[…]}` 给 `candidates`（默认组句器的句子，只是提示）打分，一一对应，规则同 `rank`。
  - **写**（`generate`）：`{"sentences":[{"text":"今天天气很好啊","score":-9.8}, …]}`，辅助模块里 `compose` 返回
    `{"scores": [...], "sentences": [("今天天气很好啊", -9.8), …]}`（两个成员都可以不写；`Sentence`、`{"text","score"}` 也行）。
    给不出概率的模型（如聊天接口）只排先后也行，从好到差给 `-1`、`-2`、`-3`……。用简体还是繁体，照 `candidates` 用的字。
    `plugin.json` 里写 `"generate": true`，组句器只拼出 1 个整句时也会来问你。最多读 16 句，好的写前面；每句 1~64 个字。
    **知意会检查每一句读起来是不是用户敲的拼音**（每个字必须是词库里这个字对应音节的读音之一；首字母输入里一个字母对应一个字；
    最后一个没打完的音节可以补全；模糊音开着时按模糊音算；`huar` 可以写“花儿”），对不上的丢掉，不报错。与已有候选重复的合并
    或丢掉。提示和你写的句子放在一起按分数从高到低排，第一个标为推荐；加进页面的你的句子最多 `16 − 提示个数` 个，
    排好后**只有分数最高的 5 个整句留在前面**，其余的移到候选列表最后，所以要把最好的句子放最前、给最高分。没有分数的提示排在有分数的后面：
    只返回 `sentences`、不给提示打分时，你的句子会排在所有提示前面；想让默认组句器的句子仍在前，就给提示也打分，并用同一个刻度。
    只会打分的老插件照常工作，不用改。
  - 写出来的句子只在“组句”页出现；`rank` 的答复里写 `sentences` 会被忽略。
- **combine**（`plugin.json`，已退役，新插件不要写）：**自 v2 起 `"add"` 当作 `"replace"`**，因为选了插件的场景内置模型不运行，没有内置分数可加。
  字段仍然接受，没有作用；新插件不要写它（`check` 对 `"add"` 会给 warning）。弱模型做选词时，想保守就多返回 `None`。

### 限制（以代码为准）

| 项目 | 值 |
|---|---|
| `context` 长度 | “设置 > 模型”里每一行各有一个“上文”字数 N（0、32、64、128、256、512、1024，0 = 空字符串；默认 选词 128、组句 128、联想 256、翻译 32），高级模型的在它自己的页面。插件最多拿到 N 个码点，满了一次去掉前四分之一，所以常常短一点（协议 4.7）。调大 N 之前已打开的程序重启前最多读到约 170 个汉字 |
| 选词候选个数 | 覆盖整个编码、没被用户固定位置的词，至多 `laya.max_candidates`（默认两页的量，至少 2）；英文补全：至少 2 个，约两页的量 |
| 组句 | 提示 1~16 个整句（没有 `generate` 时 2~16），每句 ≤ 256 个 UTF-16 单元，`input` ≤ 128 字节，超过的不发；你写的句子最多读 16 个、每个 1~64 个字，加进页面的最多 `16 − 提示个数` 个；排好后只有分数最高的 5 个整句留在前面，其余的移到列表最后 |
| 联想词 | ≤ 10 个，每个 ≤ 32 个 UTF-16 单元。`context` 可能有好几行，只接着最后一行的末尾写 |
| 语音文字 | 一次录音 ≤ 2047 字节，约 682 个汉字，超过的丢掉 |
| 消息 | 一行 ≤ 1 MB（超过会被结束），嵌套 ≤ 64 层；`NaN`/`Infinity` 按 `null` 处理 |
| 启动 | 120 秒内答复 `initialize`（在 `setup()` 里加载模型） |
| 请求 | 联想、选词、组句没有单次时限；混输、改错、自动记忆 30 秒；有请求在等而 **60 秒**没有任何答复，按卡死结束进程。翻译和语音有自己的期限，过期或被新一页取代时宿主发 `cancel`，插件仍要在 10 秒内答复一次（协议第 7.4 节） |
| 空闲 / 停止 | 10 分钟没请求就停；收到 `shutdown` 通知后约 2 秒内退出 |
| 崩溃 | 退出、卡死、超长行：隔 1 秒、5 秒重启；10 分钟内第 3 次就停用，直到用户点“重新加载” |
| 排队 | 每种能力同时只有一个请求在插件那里，排队的只留最新的；辅助模块默认一个一个处理；主要在等网络的插件写 `parallel = True`，每种能力各用一个线程 |
| 缓存 | 相同的（设置、编码、拼音、上文、候选）直接用缓存的答复，所以**同样的请求要给同样的答复** |

选词和组句先显示默认顺序，插件答复后再刷新；这期间用户继续输入、翻页或移动高亮，答复就作废，空格上屏的永远是当时
显示的第一个。所以慢只是“重排来得晚”，但不要让它慢到用不上。

### 隐私门

下列情况**一个字都不发给插件**：程序标为密码或私密的输入框；更新知意之前已经打开、还在用旧组件的程序；
五笔/英文/符号/U/V 模式下的组句，符号输入和中文模式里夹的英文候选的选词（英文单词补全只发给选词插件，私密输入框里同样不发）；插件没确认、清单无效或已停用。
翻译插件只在报告了上文、且不是密码 / 私密的输入框里被问（只在学习模式显示释义时）；语音插件在按下语音键时按当时的输入框判断：
密码 / 私密框、或还不知道是什么框时一律不用（不录音、不发给插件，也不改用内置语音模型）。
这些时候选了插件的场景不会改用内置模型：选词、组句保持默认顺序，联想不显示。
不发程序名、窗口标题，也不单独发用户选了哪个词（但上屏的文字会出现在之后的 `context` 里）。

## 2. 工作流程

1. **问用户**（一次问清）：模型是什么——本机 llama.cpp / llama-cpp-python（GGUF）、Ollama、ONNX、HTTP API（自己的服务或
   云端）、还是只有一批自己的文本（做词频/n-gram）？哪个 Python 或 .exe 装了依赖？要做哪几件事（联想 / 选词 / 组句 / 翻译 / 语音 / 高级模型的几项）？
   模型的许可和体积？不要自己下载模型或装包，要装先问。
2. **复制模板**到一个新文件夹，名字用插件 id（`a-z 0-9 . _ -`，字母或数字开头，≤ 64 个字符；`check` 也要求文件夹名是合法的 id）；
   不要直接改 SDK 里的模板，也不要放进用户的 `%USERPROFILE%\zhiyi`。例如 `Copy-Item -Recurse <SDK>\plugins\template D:\work\my-plugin`。
   模板里的 `AGENTS.md`、`README.md` 是给你看的，插件不需要它们（留在 zip 里也无妨）。
   参考 `plugins/examples/`：`my-text-bigram`（只用标准库，三个场景）、`llama-cpp-rank`（选词 + 组句）、`ollama-next`（联想）、
   `openai-compatible`（DeepSeek 等聊天接口，高级模型的五项）、`faster-whisper`（语音）。
3. **改 `plugin.json`**：
   ```json
   {"protocol": 0, "name": "我的模型", "version": "0.1.0", "description": "一句话说明",
    "command": ["python", "main.py"], "capabilities": ["rank", "compose"],
    "generate": false, "env": {"MY_MODEL": "model.gguf"}}
   ```
   - `capabilities` 只写用户要的，而且 `main.py` 里只定义这些方法（没定义的方法辅助模块回“方法不存在”）。
   - `generate`：只有 `compose` 会**写句子**（答复里带 `sentences`）时才写 `true`；只打分就不写或写 `false`。
   - `command[0]` 是 `.exe` 或解释器的名字（用户确认时在 `PATH` 里解析）；不能是 `.bat/.cmd/.ps1`；不要写 `python -I`。
     虚拟环境放在插件文件夹外面，写它的 `python.exe` 的绝对路径，如 `"D:\\venvs\\my-plugin\\Scripts\\python.exe"`
     （放在里面的话打包时不会带上，装好后就找不到）。Microsoft Store 的 `python` 别名没装 Python 时无效，
     写真正的 `python.exe`。命令和 `env` 合计超过 2000 个字符，`plugin.json` 会被拒绝（用户无法确认），留出余量。
   - `command_macos`：只用于 macOS（知意的 macOS 版尚未发布），在那里代替 `command`，Windows 忽略；改 `command` 时一起改。
     macOS 上虚拟环境要放在插件文件夹外面（文件夹里不能有符号链接），写它的 `bin/python` 的绝对路径。
   - 插件的**工作目录是它的安装文件夹**（zip 解开的地方），所以 `env` 和代码里的相对路径（如 `model.gguf`）相对于它；
     更稳的是 `os.path.join(os.path.dirname(os.path.abspath(__file__)), ...)`。插件进程继承知意后台服务的环境变量，再加上
     `env`（还有 `PYTHONUTF8=1`、`PYTHONUNBUFFERED=1`，以及把 Python 字节码缓存放进数据文件夹的 `PYTHONPYCACHEPREFIX`）。服务在 Windows 登录时启动，之后新设的系统环境变量它看不到：
     让用户重新登录 Windows（或重启知意）再试。zip ≤ 2 GB，更大的模型放在别处，`env` 里写绝对路径。
   - 字段限制（UTF-8 字节）：`name` ≤ 256、`version` ≤ 64、`description` ≤ 2048、`command` ≤ 64 项、`env` ≤ 64 项，文件 ≤ 64 KB。
4. **改 `main.py`**（`zhiyi_plugin.py` 不要动）：
   - `setup(self, capabilities)` 里 import 大库、加载模型（≤ 120 秒）；不要在文件顶部 import 会 `print` 的库。
   - `next(request)`：`request.lang/.context/.count`；`rank(request)` / `compose(request)`：
     `request.scheme/.input/.pinyin/.context/.candidates`（每项 `.text/.kind`）、`.texts`、`.syllables`（`pinyin` 按 `'` 切开）、
     `.is_english`（英文单词补全：`scheme == "english"`，`pinyin` 为空）。返回值见上。`rank` 里先看 `request.scheme`，不会处理的 scheme 返回 `None`。
   - 真的没有意见才返回 `None`。出错（连不上、超时、限流）就让异常出来：辅助模块会回 error，进程继续跑，下次还会问。
     用远程服务时抛 `zhiyi_plugin.PluginError(代码)`，设置里会写出原因：`BAD_KEY` 密钥不对或没填、`UNREACHABLE` 连不上、
     `NO_MODEL` 没有这个模型、`LIMIT` 额度用完或请求太多。
   - `zhiyi_plugin.log(...)` 写 `plugin.log`；默认不要记录用户输入的内容。
   - **不要往插件自己的文件夹里写任何东西**（缓存、日志、下载的模型、用户数据）：用户的确认覆盖这个文件夹里的每个文件，
     一写就要用户重新确认。要写就写到 `self.data_dir`（`initialize` 给的 `data_dir`，即
     `%LOCALAPPDATA%\zhiyi\plugin-data\<id>`，已经建好；旧版本的知意给空字符串，这时就不要写）。
5. **自测**（会运行插件的程序，只运行你写的或读过的代码；工具输出乱码时设 `PYTHONIOENCODING=utf-8`）。
   在 macOS 上运行本文的 Python 命令时写 `python3`（那里通常没有 `python`），路径用 `/`：
   ```powershell
   python <SDK>\plugins\tools\zhiyi_plugin_check.py check <插件文件夹>            # 要 0 个 error，读完 warning
   python <SDK>\plugins\tools\zhiyi_plugin_check.py check <插件文件夹> --manifest-only   # 只查 plugin.json，不运行
   python <SDK>\plugins\tools\zhiyi_plugin_check.py check <插件文件夹> --data-dir <临时文件夹>   # 要读数据文件夹里的密钥时
   python <SDK>\plugins\tools\zhiyi_plugin_check.py check <插件文件夹> --wav 录音.wav   # 语音：16 kHz、单声道、16 位
   python <SDK>\plugins\tools\zhiyi_plugin_check.py bench <插件文件夹> --verbose  # 速度和粗略 top-1，只测 next、rank、compose
   python <SDK>\plugins\tools\zhiyi_plugin_check.py bench <插件文件夹> --context-rank 256 --cases my.jsonl
   ```
   `check` 按宿主的方式启动插件，发各能力的测试请求（含几种能力同时到达；翻译和语音也测，包括 `cancel`），再发 `shutdown`。
   上文长度用 `--context-rank`、`--context-compose`、`--context-next`、`--context-translate`（0~1024，默认 128 / 128 / 256 / 32），
   和用户在“设置 > 模型”里每一行设的“上文”一致；另外每个场景都有一个 1024 字上文的用例。`bench` 的用例是少量手写的，**不是准确率结论**，不要对用户说“准确率 X%”；用户自己的用例用
   `--cases`（格式见 `plugins/tools/bench_cases.jsonl`；`compose` 的用例可以用 `"expect_sentence"` 写期望排第一的整句，可以是提示里没有的，只对 `generate` 插件运行；工具查不了读音，那一项由知意检查）。`<SDK>` 是本 SDK 的根目录；找不到时请用户给路径，不要去网上下。
   **没有 `zhiyi_plugin_check.py` 时**的最小自测（存成你自己工作区里的脚本，不要放进插件文件夹；
   `python smoke.py <插件文件夹>`；只证明三个方法能答复，不替代 `check`）：
   ```python
   import json, os, subprocess, sys
   sys.stdout.reconfigure(encoding="utf-8")
   p = subprocess.Popen([sys.executable, "main.py"], cwd=sys.argv[1], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, env={**os.environ, "PYTHONUTF8": "1"})
   def ask(i, method, params):
       msg = {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
       p.stdin.write((json.dumps(msg) + "\n").encode()); p.stdin.flush()
       print(method, p.stdout.readline().decode("utf-8").strip())
   words = lambda *t: [{"text": x, "kind": "word"} for x in t]
   sentences = lambda *t: [{"text": x, "kind": "sentence"} for x in t]
   ask(1, "initialize", {"protocol": 0, "client": {"name": "smoke"}, "capabilities": ["next", "rank", "compose"]})
   ask(2, "next", {"lang": "zh", "context": "今天天气", "count": 5})
   ask(3, "rank", {"scheme": "pinyin", "input": "gongshi", "pinyin": "gong'shi", "context": "", "candidates": words("公司", "公式")})
   ask(4, "compose", {"scheme": "pinyin", "input": "jintian", "pinyin": "jin'tian", "context": "", "candidates": sentences("今天", "金天")})
   ask(5, "rank", {"scheme": "english", "input": "th", "context": "Thank you for ", "candidates": words("the", "this", "that")})
   p.stdin.write(b'{"jsonrpc":"2.0","method":"shutdown"}\n'); p.stdin.close(); print("exit", p.wait(5))
   ```
   把 `capabilities` 和 `ask` 改成插件实际有的能力；没有的能力不要问（英文那一行属于 `rank`）。
   性能预算（建议值）：`rank`/`compose` 每次最好在 100~200 毫秒内；`next` 更快越好；`bench` 看 p95，不是平均。
   更慢就换更小的模型、缓存、或只对前几个候选打分（没打分的给 `None`）。
6. **打包成 zip**：设置里的“导入…”**只收 zip**，且 `plugin.json` 要**直接在 zip 的最上层**（不要多包一层文件夹）。
   zip 的文件名（去掉 `.zip`，转成小写，其他字符变 `-`）就是插件 id，所以把它命名成插件 id，如 `my-plugin.zip`；
   再次导入同名 zip = 更新。输出放在你自己的输出文件夹（不要放进插件文件夹里，也不要写到用户的 `%USERPROFILE%\zhiyi`），
   用一个新文件名，不要覆盖已有文件。不要带 `plugin.log`、`__pycache__`、`.venv`、`.git`；限制：≤ 5000 个文件、≤ 2 GB、
   目录 ≤ 16 层、路径 ≤ 240 个字符、不能有快捷方式或链接。导入还会拒绝：加密或 deflate/存储以外的压缩、文件名里有 `: < > " | ? *`
   或控制字符、某一级以点或空格结尾、Windows 设备名（`con`、`aux`、`nul`、`com1`…）、只差大小写的重名文件、
   ≥ 1 MB 且压缩比超过 200:1 的文件（如全是零的占位文件）。
   用 `python pack.py <插件文件夹> <输出 zip>` 运行下面的 Python 代码（存成你自己工作区里的 `pack.py`；输出文件夹要先存在，代码会创建）：

   Python（只用标准库）：
   ```python
   import pathlib, sys, zipfile
   src = pathlib.Path(sys.argv[1]).resolve()   # 插件文件夹
   out = pathlib.Path(sys.argv[2]).resolve()   # <id>.zip，在你自己的输出文件夹里
   skip = {"__pycache__", ".git", ".venv", ".preview"}
   if not (src / "plugin.json").is_file(): sys.exit("no plugin.json in " + str(src))
   if out.exists(): sys.exit(str(out) + " exists: pick a new name")
   out.parent.mkdir(parents=True, exist_ok=True)
   with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
       for p in sorted(src.rglob("*")):
           rel = p.relative_to(src)
           if p.is_dir() or skip & set(rel.parts) or p.name == "plugin.log" or p.suffix == ".pyc": continue
           if p.name == ".DS_Store" or p.name.startswith("._"): continue   # macOS 访达的文件
           z.write(p, rel.as_posix())
   print("wrote", out, len(zipfile.ZipFile(out).namelist()), "files")
   ```
   PowerShell（直接粘贴执行；存成 `.ps1` 时要带 UTF-8 BOM，因为有中文注释；Windows PowerShell 5.1 和 7 都行；Compress-Archive 在 5.1 里写反斜杠路径，所以用 .NET；输出文件夹要先存在）：
   ```powershell
   $src = 'D:\work\my-plugin'; $zip = 'D:\out\my-plugin.zip'   # 换成你自己的路径，$zip 不能已存在
   Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
   $src = (Resolve-Path -LiteralPath $src).Path.TrimEnd('\')
   if (-not (Test-Path -LiteralPath (Join-Path $src 'plugin.json'))) { throw 'no plugin.json' }
   $archive = [IO.Compression.ZipFile]::Open($zip, 'Create')
   try {
     Get-ChildItem -LiteralPath $src -Recurse -File |
       Where-Object { $_.FullName -notmatch '\\(__pycache__|\.git|\.venv|\.preview)\\' -and $_.Name -ne 'plugin.log' -and $_.Extension -ne '.pyc' } |
       ForEach-Object {
         $rel = $_.FullName.Substring($src.Length + 1).Replace('\', '/')
         [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $_.FullName, $rel, 'Optimal')
       }
   } finally { $archive.Dispose() }
   [IO.Compression.ZipFile]::OpenRead($zip).Entries | ForEach-Object FullName   # 按字母排序；plugin.json 必须在里面，名字前没有文件夹前缀
   ```
   打完包列出 zip 里的文件检查一遍：`plugin.json` 在最上层，没有密钥、没有不该带的大文件。
   （设置里的导入其实也接受“zip 里只有一个文件夹且它里面有 `plugin.json`”，id 取文件夹名；不要依赖这一点，按上面做。）
7. **告诉用户怎么用**（这些必须由用户自己做，你不要代劳，也不要写 `%LOCALAPPDATA%\zhiyi\plugin_consent.json` 或改知意的设置）：
   1. 打开 设置 > 模型 > 已安装的模型 > “导入…”，选这个 zip（同名插件已存在时会问“替换（更新）/ 另存为新名称 / 取消”）。
      导入只检查并复制文件，不运行任何东西，装到 `%USERPROFILE%\zhiyi\plugins\<id>\`（选了数据文件夹时是
      `<数据文件夹>\zhiyi\plugins\<id>\`）。
   2. 在 设置 > 模型 > 使用哪个模型 里“选词”“组句”“联想”“翻译”“语音”的下拉框里选这个插件（只列出清单里有该能力的）。
      **第一次选它**会弹出确认对话框，显示要运行的命令、工作目录和环境变量，用户自己看清后点“是”；选为“语音”还要再“确认语音”一次。
   3. 点“应用”。之后改了插件的任何文件，点“重新加载”：**插件文件夹里任何文件增加、删除或改变（脚本、模型、
      `plugin.json` 都算）都要重新确认**，只有 `__pycache__` 不算。
   （高级用法，由用户自己做：把文件夹直接放进 `%USERPROFILE%\zhiyi\plugins\<id>\` 再点“重新加载”；界面不提供文件夹导入。）

## 3. 你必须遵守的规则

- **密钥**：用户没明确要求时，不要把 API key、token、密码写进 zip（`plugin.json` 的 `env`、`main.py`、配置文件都算；
  `env` 还会原样显示在确认对话框里）。需要密钥时，让用户放进**插件数据文件夹里的一个文件**（如 `api_key.txt`；设置里点“打开插件数据文件夹”），
  插件从 `self.data_dir` 读它，换密钥不用重新确认。也可以用系统环境变量，设好后要重新登录 Windows 才会被知意后台服务看到。
  密钥不写进日志。自测时用 `check --data-dir <临时文件夹>`。
- **隐私**：插件收到它被选用的那一项要用的内容：编码、拼音和候选（选词、组句），要翻译的候选词（翻译），麦克风录音
  （语音，不收上文），以及光标前的文字（含已上屏的内容，最多是用户给这一项选的“上文”字数，0 = 不发）。**不得**在用户不知情时把这些（包括录音）发到任何
  地方，也不要写进磁盘。用远程 API / 云端模型时，开工前明确告诉用户“你打的字会发到 <地址>”，得到同意再写；能用本机
  模型就先说出这个选项。联网的插件在 `plugin.json` 最上层写 `"cloud": true`，确认框会写明。联网只在用户的模型本来就是远程的、且用户知道时才做；不要加遥测、更新检查、下载。
  默认不记录请求内容；调试日志要记录时先问，并告诉用户 `plugin.log` 在哪里、约 1 MB 封顶。
- **标准输出只能写协议消息**：任何 `print`、第三方库或子进程的输出会破坏协议。用 `zhiyi_plugin.run()`（它把 stdout 转到
  stderr 并保留一份给协议）；日志写 stderr。不用 `zhiyi_plugin.py` 的话，自己保证这一点。
- **UTF-8**：消息、文件都是 UTF-8；环境已设 `PYTHONUTF8=1`、`PYTHONUNBUFFERED=1`。`initialize` 的答复不是有效
  UTF-8 时算启动失败（辅助模块总是输出有效的 UTF-8）。
- **插件文件夹只读**：运行时不写插件文件夹（见第 2 节第 4 步）；`check` 发现插件改了自己的文件夹会报 error。
  文件夹里不能有链接（junction、符号链接），有的话插件无法使用。
- **超时和失败**：用远程服务时给每个请求设自己的超时（远小于 60 秒），超时或出错就抛异常，**不要返回 `None`**（选词、组句保持默认顺序，联想不显示），
  不要让进程卡住或崩溃；别无限重试；不要让一个慢请求拖住别的场景（在类里写 `parallel = True`，每种能力各用一个线程）。一个能崩溃的插件会在 10 分钟内 3 次后被停用。
- **聊天模型**：关掉思考（DeepSeek 在请求里加 `"thinking": {"type": "disabled"}`），不然选词、联想来不及。模型名用服务的 `GET /models` 查，不要猜。
- **提示词的顺序**：固定的说明 → `context` → 拼音、候选、个数等。会变的东西不要写进系统提示词。`context` 的开头会保持不变一段时间，
  这样写，服务的前缀缓存才能命中，费用低很多（速度差不多）。DeepSeek 按 128 个 token 一级一级命中，短于约 256 个 token 的提示词没有命中。
- **错误码**：密钥不对 `BAD_KEY`、连不上 `UNREACHABLE`、没有这个模型 `NO_MODEL`、额度用完 `LIMIT`。用户会在候选窗里看到“⚠ 插件名：原因”。
- **确定性**：同样的请求给同样的答复（答复会被缓存；不要用随机采样）。
- **性能**：模型在 `setup()` 加载一次；不要每次请求重新加载；CPU 优先（插件以低于正常的优先级运行，没有窗口）。
- **别的**：不要碰用户的 `%USERPROFILE%\zhiyi`、知意的设置文件、`plugin_consent.json`、`plugin_status.json`；不要启动/停止
  `zhiyi-server`；不要下载模型或装包而不问；用别人的模型前确认许可；zip 里不要放用户没同意分发的数据或模型。

## 4. 排错

| 现象 | 原因和做法 |
|---|---|
| 选用插件时弹出“运行插件？”对话框 | 正常：每个插件第一次选用、插件文件夹里有文件变了或程序路径变了，用户要自己确认。你不能替他点 |
| 状态“需要确认（点‘重新加载’）” | 插件文件夹里有文件变了（也可能是插件运行时自己写进去的），或确认记录失效。用户点“重新加载”，再选用一次并确认；插件自己写文件夹的话先改掉 |
| 状态“尚未运行” / “空闲” | 正常：第一次需要时才启动，10 分钟没请求就停。打几个拼音（选词/组句要长一点的整句）再看 |
| 状态“稍后重启” | 刚崩溃或卡死，1 秒或 5 秒后重试。看 `plugin.log` |
| 状态“多次崩溃，已停用” | 10 分钟内出错 3 次。改好后点“重新加载” |
| 状态“无法使用” | `plugin.json` 无效、找不到程序或没有该能力。设置里显示原因；先跑 `check <文件夹>`；常见：`command[0]` 在 `PATH` 里找不到、`.bat/.cmd/.ps1`、依赖装在别的 Python 里、`capabilities` 里没写那个能力 |
| 启动失败 / 120 秒没答复 `initialize` | 模型加载太慢或导入时出错：把加载放在 `setup()`，看 `plugin.log` |
| 状态里写 “stdout had a line that is not a message” | 有东西打印到了标准输出。改成写 stderr |
| 联想没有 | “常规”页的联想开关关了；设置里联想没选这个插件；输入框是密码框；程序是更新前打开的（重开）；插件的 `next` 返回了 `[]` 或 `None`、出错、超时（选了插件就没有内置联想可以顶上） |
| 选词/组句没变化 | 条件见第 1 节（第一页至少 2 个词；组句要整句且第一个是整句；英文补全要至少 2 个候选单词）；返回的是 `None`；`compose` 写的句子读音和拼音对不上被丢掉了（看 `check` 的提示）；答复没赶上用户的下一步按键；选了插件的场景答不上来时只是默认顺序，不会有内置模型的排序 |
| `plugin.log` 在哪 | 插件的数据文件夹里：`%LOCALAPPDATA%\zhiyi\plugin-data\<id>\plugin.log`（不在插件文件夹里），约 1 MB 封顶 |
| 状态文件 | `%LOCALAPPDATA%\zhiyi\plugin_status.json`：`{id: {state, last_error, calls, p50_ms, p95_ms, time}}`，只含状态、错误、次数和耗时，不含输入内容；`state` 是 `idle/starting/running/stopping/restarting/disabled/needs_consent/invalid`。设置页显示的就是它 |
| 导入 zip 失败 | “没有找到 plugin.json”：`plugin.json` 要直接在 zip 最上层；`plugin.json` 有问题：先 `check --manifest-only`；文件太多/太大/太深/含链接：见第 2 节第 6 步的限制 |
| 导入后下拉框里没有它 | 它的 `capabilities` 里没有那个场景；或 `plugin.json` 无效 |

请求内容不会写进状态文件；排错需要请求内容时，让用户知情后临时在 `main.py` 里写 `zhiyi_plugin.log`，查完删掉。

## 5. 翻译和语音插件

知意运行 `"translate"` 和两种模式（`"final"`、`"stream"`）的 `"voice"`（用户在“设置 > 模型 > 使用哪个模型”的“翻译”“语音”两行里选，
语音还要单独“确认语音”一次）。
约定见 `plugins/docs/protocol.md` 第 7 节；`zhiyi_plugin.py` 已经实现，可以先写、先用单元测试验证。

**写语音插件：先选模式，写进 `plugin.json` 的 `"voice": {"mode": ...}`（必填，知意不猜）。**

- 引擎是“给一段音频、返回文字”（whisper、SenseVoice、云端整段识别）→ `"mode": "final"`，在 `Plugin` 子类里只
  覆盖 `recognize(self, audio)`：录音期间收不到任何东西，说完后一次拿到整段（`audio.pcm`、`audio.samples()`、
  `audio.language`、`audio.wav_path()`）。返回文字；没听到话就 `raise zhiyi_plugin.PluginError(zhiyi_plugin.NO_SPEECH)`。
- 引擎能边收边出字（sherpa-onnx online、云端流式），或者想边听边重解码给用户看 → `"mode": "stream"`，覆盖
  `feed(self, session, pcm, offset, speaking)`，在里面调 `session.partial(整句快照)`；`begin`（要轻）、`end`
  （默认返回最后一次 partial）、`cancel_session` 可选。
- 拿不准就选 `final`：更简单，用户取消时录音不会离开知意。
- 两个都覆盖、或写法和清单的 `mode` 不符：`initialize` 失败（`-32012`），插件不会运行。
- 模型在 `setup()` 里加载；总是 16 kHz 单声道 s16le；`wav_path()` 写在数据文件夹里，**不要写插件文件夹**（整包确认会失效）；
  不要把音频和识别出的文字写进日志；联网要写 `"cloud": true`；接受不了长录音就写 `"max_seconds"`。
- 很短的录音 Whisper 类模型会编出一句话：太短或没有人声就答 `NO_SPEECH`。
- 要很久的话可以调 `audio.progress()`（流式是 `session.progress()`），只用于显示。长录音逐段识别时看一下 `audio.cancelled`。

**写翻译插件**：`capabilities` 加 `"translate"`，覆盖 `translate(self, request)`，返回和 `request.items` 等长、同序的
列表：`str`、`zhiyi_plugin.Translation(text, pos=None, alternatives=None)` 或 `None`。`None` 只表示“确定没有这种翻译”，
临时故障（限流、网络）要 `raise`。一页最多 100 项，默认 10 秒超时。
用聊天模型时，让它一行答一项、行首写编号最稳：100 项的 JSON 常会少几项。简体和繁体的词，`source` 都是 `"zh"`。
`bench` 不测翻译和语音，看 `check` 写的时间。

## 6. 高级模型的插件（需要知意 1.9.4）

用户在“设置 > 实验室 > 高级模型”里给每项功能选插件。约定见 `plugins/docs/protocol.md` 第 8 节，现成的例子是
`plugins/examples/openai-compatible`，**接聊天接口（DeepSeek、Ollama 等）时从它改起**。

| 功能 | 覆盖 | 返回 |
|---|---|---|
| 混输 | `convert(self, request)`：`request.input`（拼音夹英文）、`.scheme`、`.script`、`.context`、`.after`、`.words`、`.notes` | 一行文字（`str`）。多字、漏字、丢了数字就不会被采用 |
| 改错 | `correct(self, request)`：`request.text`，其余同上（没有 `scheme`） | 改好的整段（`str`），或 `None`（不用改）。改多少由你的模型定 |
| 自动记忆 | `remember(self, request)`：`request.text`、`request.notes`（每条 `.id`、`.text`、`.locked`） | `zhiyi_plugin.Edit("add", 文字)`、`Edit("change", 文字, 编号)`、`Edit("delete", id=编号)` 的列表 |
| 高级选词 | `rank`，同第 1 节 | 至少给两个词打分 |
| 高级联想 | `next`，同第 1 节 | 每个词都给 `p`，或都不给 |

- `script` 是 `"hans"`（写简体）或 `"hant"`（写繁体）。`request.after` 是光标后的文字；`rank`、`next` 只有用在高级模型时才有，否则是 `""`。
- `context`、`after`、`words`、`notes` 只供参考，不要写进答复。
- 混输的 `scheme` 是 `"english"` 时照原样写成一行英文或代码，不加词、不减词、不换词。
- 自动记忆照抄打的字，英文不改词形。`change` 只用在打的字提到了那一条的时候，没提到就用 `add`。
- `convert`、`correct`、`remember` 30 秒到期。写长文字时隔一会儿看 `request.cancelled`，设置了就停。
- 清单里写了这三个名字，1.9.3 和更旧的知意会拒绝整个插件。要兼顾旧版本，就做成两个插件。
