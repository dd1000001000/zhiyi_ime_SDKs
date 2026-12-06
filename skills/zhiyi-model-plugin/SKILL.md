---
name: zhiyi-model-plugin
description: Write, check and debug a model plugin for the Zhiyi IME (知意输入法) - a program that suggests next words (联想) or chooses among pinyin/Wubi candidates (选词). Use when the user wants to plug their own model, data or API into Zhiyi, or when a Zhiyi plugin does not work.
---

# Zhiyi IME model plugins

Reply in the user's language. Protocol 0 is experimental. Authoritative text:
`plugins/docs/protocol.en.md` (zh: `protocol.md`) in this SDK; read it before writing a plugin.

## Safety rules (always)

- A plugin receives what the user types (codes, pinyin, candidates, text before the caret). Tell the
  user plainly if the plugin would send any of it off the computer or write it to disk, and do that
  only when they asked for it. Do not log request contents by default.
- Do not write `%LOCALAPPDATA%\zhiyi\plugin_consent.json`, edit Zhiyi's settings files or otherwise
  turn a plugin on for the user. The user confirms the command in Settings themselves.
- Do not download models or install packages without asking. Check model licences.
- `zhiyi_plugin_check.py` runs the plugin's program: read code you did not write before running it.

## Steps

1. Ask what the model is (local library, local server, remote API, rules), which job (`next`,
   `rank`, both), and which Python (or other .exe) has the packages.
2. Copy `plugins/template/` to a new folder named after the plugin id (`a-z 0-9 . _ -`). For a plugin
   to be used: `%USERPROFILE%\zhiyi\plugins\<id>\` (or `<data folder>\zhiyi\plugins\<id>\`).
3. Edit `plugin.json` and `main.py`. Keep `zhiyi_plugin.py` as it is. Starting points in
   `plugins/examples/`: `my-text-bigram` (standard library), `llama-cpp-rank`, `ollama-next`.
4. `python <SDK>/plugins/tools/zhiyi_plugin_check.py check <folder>` until 0 errors; read the warnings.
5. `python <SDK>/plugins/tools/zhiyi_plugin_check.py bench <folder> --verbose` for speed and a rough
   top-1. The cases are few and hand-written: not an accuracy claim. `--cases my.jsonl` takes the
   user's own (format: the lines of `plugins/tools/bench_cases.jsonl`).
6. Tell the user: Settings > Advanced > "Experimental: your own models", turn on, choose, confirm the
   command, Apply. After later edits: "Reload". Log: `<folder>\plugin.log`; state: the status line there.

(If Chinese output of the tools is garbled when captured, set `PYTHONIOENCODING=utf-8`.)

## plugin.json

```json
{"protocol": 0, "name": "My model", "version": "0.1.0", "command": ["python", "main.py"],
 "capabilities": ["rank"], "combine": "replace", "env": {"MY_MODEL": "model.gguf"}}
```

`command[0]`: a `.exe` or an interpreter name found on `PATH` when the user confirms; never `.bat`,
`.cmd`, `.ps1`. For a virtual environment give its `python.exe`, e.g. `".venv\\Scripts\\python.exe"`.
Changing any byte of `plugin.json` needs a new confirmation.

## Helper API (`zhiyi_plugin.py`)

- `class P(zhiyi_plugin.Plugin)`; `zhiyi_plugin.run(P())`.
- `setup(self, capabilities)`: import heavy libraries and load the model here (120 s at most).
- `next(self, request)` -> list of `str` or `(str, probability)`, `[]` (show none) or `None` (built-in
  words). `request.lang`, `.context`, `.count`.
- `rank(self, request)` -> one score per candidate (logits or ln p), or `None` (built-in order).
  `request.scheme`, `.input`, `.pinyin`, `.context`, `.candidates` (`.text`, `.kind`), `.texts`.
- Define only the methods listed in `capabilities`. `zhiyi_plugin.log(...)` writes to `plugin.log`.

## Common mistakes

- Printing to stdout before `run()` (an import that prints): it breaks the protocol.
- Returning scores for some candidates only: only those can go first. Return `None` to abstain.
- `"replace"` with a weak model makes typing worse than the built-in model: prefer `"add"`, or abstain
  when unsure. In `"add"` the scale of the scores matters (they go through a softmax).
- Next words with spaces, newlines or over 32 characters: dropped. `p` under 0.01: dropped.
- Never `python -I` in `command`.
- Different answers to the same request: answers are cached, so be deterministic where you can.
- Packages installed for another Python than the one `command[0]` finds.
- A Microsoft Store `python` alias without Python installed: name the real `python.exe`.

## Debugging

"needs your confirmation": `plugin.json` changed, click Reload. "restarting"/"turned off": read
`plugin.log`; run the check tool. Nothing happens: the program being typed into may predate a Zhiyi
update (reopen it); the box may be a password box; next words may be off on the General page.
