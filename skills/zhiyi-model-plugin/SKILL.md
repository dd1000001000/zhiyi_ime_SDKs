---
name: zhiyi-model-plugin
description: Write, check and debug a model plugin for the Zhiyi IME (知意输入法) - a program that suggests next words (联想), reorders pinyin/Wubi candidate words and English word completions (选词), scores and writes whole sentences (组句), translates candidates for learning mode (翻译, glosses) or recognises speech (语音). Use when the user wants to plug their own model, data or API into Zhiyi, or when a Zhiyi plugin does not work.
---

# Zhiyi IME model plugins

Reply in the user's language. Protocol 0 is experimental. Authoritative text:
`plugins/docs/protocol.en.md` (zh: `protocol.md`) in this SDK; read it before writing a plugin.

The step-by-step guide for an agent that was handed the plugin template folder ("connect my model to
Zhiyi IME") is `plugins/template/AGENTS.md` (Chinese; the same steps, limits, rules and a
troubleshooting table, with ready zip snippets). Read it and follow it; this file is the short
version of the same thing. If they disagree, the protocol document wins.

**Import is zip only.** Settings > Models (模型) > Installed models (已安装的模型) > Import… (导入…) takes a `.zip` whose
top level holds `plugin.json` (not a folder holding it); the zip's file name, lower-cased, is the
plugin id (`my-plugin.zip`; importing the same name again updates it). There is no folder import in
the window; a user who wants one can put the folder into `%USERPROFILE%\zhiyi\plugins\<id>\`
themselves and click "Reload".

## How a plugin relates to the built-in model

Word choice (选词, `rank`), sentence composition (组句, `compose`) and next words (联想, `next`) are three
independent scenarios; in Settings each uses either "Zhiyi built-in" or one plugin, in any combination.
**A scenario with a plugin is served by the plugin alone**: the built-in model does not score, compose or
predict for it, and it is not a fallback. A plugin that cannot answer (returns `None`, fails, times out, is
not confirmed, private box) leaves the default order (dictionary / frequency) for rank and compose, and shows
no next words. So the candidates in a request are in the default order. English word completion belongs to word
choice: with a rank plugin chosen, it is asked with `scheme: "english"` (below) and, when it cannot answer, the
words stay in frequency order (never the built-in model's). `combine` is retired (accepted, no effect): do not write it.

Two more capabilities: `translate` (the glosses next to candidates in learning mode) and `voice` (speech
recognition, `"mode": "final"` or `"stream"`). The user picks a plugin for them in the Translation (翻译) and
Voice (语音) rows of Settings > Models > Which model to use (使用哪个模型), next to the built-in models and
"Not used"; a voice plugin needs a second confirmation ("Confirm voice"). Protocol: `protocol.en.md`, section 7.

## Safety rules (always)

- A plugin receives what it is chosen for: codes, pinyin and candidates (word choice / composition),
  candidate words to translate (translation), the microphone recording (voice, which gets no text before
  the caret), and up to the number of characters before the caret the user set for that row (0-1024,
  0 = none). Tell the user plainly if any of it, the recording included, would leave the computer
  (`cloud: true`) or be written to disk, and do that only when they asked for it. Do not log request
  contents or audio by default.
- Do not write `%LOCALAPPDATA%\zhiyi\plugin_consent.json`, edit Zhiyi's settings files or otherwise
  turn a plugin on for the user. The user confirms the command in Settings themselves.
- Do not download models or install packages without asking. Check model licences.
- `zhiyi_plugin_check.py` runs the plugin's program: read code you did not write before running it.

## Steps

On macOS type `python3` where the commands below say `python`. The folders below are the Windows
ones; platform differences: `docs/windows.md` and `docs/macos.md` at
https://github.com/dd1000001000/zhiyi_ime_SDKs (the Mac version of Zhiyi is not released).

1. Ask what the model is (local library, local server, remote API, rules), which job (`next`,
   `rank` for words, `compose` for whole sentences, `translate` for learning-mode glosses, `voice` for
   speech recognition, any mix), and which Python (or other .exe) has the packages.
2. Copy `plugins/template/` to a new working folder named after the plugin id (`a-z 0-9 . _ -`; the
   check tool needs a valid id as the folder name), in your own work area; do not write into the
   user's `%USERPROFILE%\zhiyi`. `AGENTS.md` and `README.md` in the copy are for you; the plugin does
   not need them.
3. Edit `plugin.json` and `main.py`. Keep `zhiyi_plugin.py` as it is. Starting points in
   `plugins/examples/`: `my-text-bigram` (standard library), `llama-cpp-rank`, `ollama-next`.
4. `python <SDK>/plugins/tools/zhiyi_plugin_check.py check <folder>` until 0 errors; read the warnings.
   The tool is not inside the template folder: if you were handed only that folder, `<SDK>` is its
   `..\..` when it sits in the SDK, else ask the user for the SDK path (do not download it); the
   fallback smoke script is in `AGENTS.md`, step 5.
5. `python <SDK>/plugins/tools/zhiyi_plugin_check.py bench <folder> --verbose` for speed and a rough
   top-1. The cases are few and hand-written: not an accuracy claim. `--cases my.jsonl` takes the
   user's own (format: the lines of `plugins/tools/bench_cases.jsonl`).
6. Zip it with `plugin.json` at the zip's top level, named `<id>.zip` (Python and PowerShell snippets:
   `plugins/template/AGENTS.md`, step 6; leave out `plugin.log`, `__pycache__`, `.venv`; at most 5000
   files, 2 GB, 16 levels, 240-character paths, no links). Write it to your own output folder, under a new
   name, never into the plugin folder.
7. Tell the user, who must do these themselves: Settings > Models (模型) > Installed models (已安装的模型)
   > Import… (导入…) > pick the zip; choose the plugin in Settings > Models > Which model to use (使用哪个模型),
   in the 选词 / 组句 / 联想 / 翻译 / 语音 drop-down of the scenario; read and confirm the consent dialog
   (voice: also "Confirm voice"); Apply. After later edits: re-import the zip (replace) or "Reload"; any
   file added, removed or changed in the plugin's folder needs the consent again. Log:
   `%LOCALAPPDATA%\zhiyi\plugin-data\<id>\plugin.log`; state: the status line there, or
   `%LOCALAPPDATA%\zhiyi\plugin_status.json`.

(If Chinese output of the tools is garbled when captured, set `PYTHONIOENCODING=utf-8`.)

The plugin runs with its install folder as the working directory (relative paths in `env` and code
resolve there), inherits the environment of the Zhiyi service (started at Windows sign-in: a variable
set later, such as an API key, is only seen after the user signs in again), and a zip is at most 2 GB
(a bigger model: an absolute path in `env`). The plugin must not write into its own folder (the
consent covers every file there; any write means confirming again): write into `self.data_dir`
(`data_dir` of `initialize`, `%LOCALAPPDATA%\zhiyi\plugin-data\<id>`). Python's bytecode cache goes
there too (`PYTHONPYCACHEPREFIX`). Links (junctions, symbolic links) in the folder make it unusable.

## plugin.json

```json
{"protocol": 0, "name": "My model", "version": "0.1.0", "command": ["python", "main.py"],
 "capabilities": ["rank", "compose"], "generate": true, "env": {"MY_MODEL": "model.gguf"}}
```

`generate: true` (optional, compose only): the plugin may write sentences, so it is asked even when the default composer made
only one.

`command[0]`: a `.exe` or an interpreter name found on `PATH` when the user confirms; never `.bat`,
`.cmd`, `.ps1`. For a virtual environment give its `python.exe`, e.g. `".venv\\Scripts\\python.exe"`.
`command_macos` (optional; the Mac version of Zhiyi is not released) replaces `command` on macOS, Windows ignores
it: e.g. `["python3", "main.py"]`. There, keep a virtual environment outside the plugin folder (symbolic links are
refused) and give the absolute path of its `bin/python`.
Changing any file of the plugin's folder (`plugin.json`, scripts, models; not `__pycache__`) needs a
new confirmation.

## Helper API (`zhiyi_plugin.py`)

- `class P(zhiyi_plugin.Plugin)`; `zhiyi_plugin.run(P())`.
- `setup(self, capabilities)`: import heavy libraries and load the model here (120 s at most).
- `next(self, request)` -> a list of `zhiyi_plugin.Word(text, p)` (or `{"text": ..., "p": ...}`; `p`, a probability
  0..1, may be left out); the wire form is always `{"words": [{"text": ..., "p": ...}]}`, objects only (the helper
  also accepts plain `str` and `(text, p)` and converts them). `[]` or `None` show no next words (no built-in words
  take over). `request.lang`, `.context`, `.count`.
- `rank(self, request)` -> one score per candidate WORD (logits or ln p), or `None` (default order). It only
  reorders words, never adds one. `request.scheme`, `.input`, `.pinyin`, `.syllables`, `.context`,
  `.candidates` (`.text`, `.kind`), `.texts`. Words only: sentences go to `compose`.
  **English word completion** is asked through `rank` too: `request.scheme == "english"` (`request.is_english`),
  `.input` = the typed letters, `.pinyin` empty, `.candidates` = the words listed for them (at least 2, word-frequency
  order). Same answer shape, but every scored word is put in front in score order (stable) and the unscored ones
  follow in their order. A plugin must answer every scheme and abstain (`None`) on one it does not handle; never
  raise or return an error for an unknown scheme. With a rank plugin chosen there is no built-in fallback for
  English either (frequency order when you abstain).
- `compose(self, request)` -> `None`, a list with one score per HINT (the default composer's whole sentences:
  1..16, pinyin only, same pinyin for all, each at most 256 UTF-16 units; not scored by any model), or a dict
  `{"scores": [...], "sentences": [("text", score), Sentence(...), {"text":..., "score":...}]}` where the
  `sentences` are whole sentences YOU wrote (at most 16, 1..64 characters each; list the best first). Zhiyi
  shows one only when every character reads as the typed pinyin (dictionary readings, initials, fuzzy pinyin,
  a completed last syllable, erhua), ordered together with the hints by score. Scores and sentences share one
  scale: give the SUM of token log-probabilities, not a per-token mean. It acts when the first entry covering
  the whole input is a sentence composed by the default composer (a `generate` plugin: also with a single hint). Write
  `"generate": true` in `plugin.json` for a plugin that returns `sentences`. Of your own sentences up to 16 minus
  the number of hints are kept, but only the 5 best sentences by score are shown in front (the rest go to the end of the list): put the best first and give it the
  highest score. Hints without a score go after the scored ones, so `sentences` alone puts yours before every hint:
  score the hints too if the default composer's sentences should stay in front.
- `translate(self, request)` -> a list exactly as long as `request.items` (each `.text`, `.source` `zh`/`en`,
  `.target`), in order: a `str`, `zhiyi_plugin.Translation(text, pos, alternatives)` or `None` ("surely no
  translation"; also for a source/target you do not handle). A passing failure (network, rate limit) must
  `raise`. At most 100 items a page; `translate.timeout_ms` defaults to 10000. `request.context` is the text
  before the caret (the Translation row's number of characters, default 32).
- `recognize(self, audio)` (`"voice": {"mode": "final"}`): the whole recording after the user stopped
  (`audio.pcm` 16 kHz mono s16le, `.samples()`, `.language`, `.wav_path()`); return the text, or
  `raise zhiyi_plugin.PluginError(zhiyi_plugin.NO_SPEECH)`.
- `feed(self, session, pcm, offset, speaking)` (`"voice": {"mode": "stream"}`): about 100 ms of audio at a
  time; call `session.partial(text)` with the whole hypothesis so far; `begin`, `end`, `cancel_session` are
  optional. `plugin.json` must say `"voice": {"mode": ...}`; overriding both `recognize` and `feed`, or the
  one that does not match the mode, fails `initialize` (-32012). Load models in `setup()`.
- Define only the methods listed in `capabilities`. `zhiyi_plugin.log(...)` writes to `plugin.log`.

## Common mistakes

- Printing to stdout before `run()` (an import that prints): it breaks the protocol.
- With "Only lift exact pinyin matches to the top" on (General page, off by default) and some candidates
  spelling every syllable in full (fuzzy readings count when fuzzy pinyin is on), only those can be put first.
- Returning scores for some candidates only: only those can go first (for `compose` the unscored
  sentences go after the scored ones). Return `None` to abstain: the default order stays; there is no
  built-in model to fall back on, so a weak plugin makes typing worse than the built-in model. Abstain when unsure.
- Sentences for `compose` that do not read as the typed pinyin (a wrong character, more or fewer characters
  than syllables, punctuation) are dropped silently.
- Next words that are blank, contain control characters (line breaks, tabs) or bidirectional controls,
  are repeated, or exceed 32 UTF-16 units are dropped (a space inside, as in `thank you`, is fine); give no
  leading or trailing spaces. `p` under 0.001 (`laya.next_min_probability`): dropped (a word without `p`, or
  with `"p": null`, is not filtered).
- Never `python -I` in `command`.
- Different answers to the same request: answers are cached, so be deterministic where you can.
- Packages installed for another Python than the one `command[0]` finds.
- A Microsoft Store `python` alias without Python installed: name the real `python.exe`.

## Debugging

"needs your confirmation": a file in the plugin's folder changed (perhaps written by the plugin itself:
the check tool reports that), click Reload and confirm again. "restarting"/"turned off": read
`plugin.log`; run the check tool. Nothing happens: the program being typed into may predate a Zhiyi
update (reopen it); the box may be a password box; next words may be off on the General page.
