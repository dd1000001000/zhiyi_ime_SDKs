# Zhiyi model plugin protocol 0

[中文](protocol.md)

This describes what the input method's background service (the "host"; `zhiyi-server.exe` on Windows)
actually does. Protocol 0 is experimental and may change incompatibly. It describes Zhiyi 1.9.4 for Windows.
`next`, `rank`, `compose`, `translate` and `voice` need 1.8.0 or newer; the advanced model's `convert`, `correct` and `remember`
(section 8), `cloud` at the top of the manifest and the fixed error codes need 1.9.4 or newer. Machine-readable formats are in
[../schema/](../schema/); the user's view is in
[docs/model-plugins.en.md](https://github.com/dd1000001000/zhiyi_ime/blob/main/docs/model-plugins.en.md).

What differs by platform (where folders and files are, how the command becomes a program, details of the process)
is in [Windows](../../docs/windows.md#english) and [macOS](../../docs/macos.md#english) (that version is not released).

## 0. A plugin replaces the built-in model (read this first)

Word choice (`rank`), sentence composition (`compose`) and next words (`next`) are three **independent** scenarios: each uses
either Zhiyi's built-in model or one plugin, chosen separately in Settings, in any combination (word choice built-in and
composition your plugin, say).

- **A scenario with a plugin is left entirely to the plugin**: it does not go through the built-in model at all, there is no
  built-in scoring, and no "built-in model as a fallback when the plugin does not help".
- **When the plugin cannot answer** (not confirmed, crashed, timed out, `null` or an error, a private box, answer still pending):
  word choice and composition keep the **default order**, the one used without a model (dictionary / frequency order, the same as
  with the recommendation model off; for English completion: word-frequency order); next words show **nothing**.
- The built-in model works only for the scenarios that still say "Zhiyi built-in": with all three on plugins it does not run
  and uses no memory.
- English word completion belongs to word choice: with a word-choice plugin, **that plugin orders the English completions** (a `rank`
  request with `scheme` `"english"`, 4.3.1). When it cannot answer they stay in word-frequency order, **never in the built-in model's
  order**. With word choice on the built-in model, the built-in model still orders English completions.
- In private / password boxes nothing is sent to a plugin, and a scenario with a plugin has no model there either: word choice and
  composition in the default order, no next words.

The candidates in a plugin's request are in the **default order** (dictionary / frequency; the composer's sentences were not scored
by a model either), not in an order the built-in model made.

## 1. Plugin folder

Each plugin is a subfolder `<id>` of the plugins folder (where that is: [platform notes](../../docs/windows.md#english)).
`<id>` is the folder's name: `[a-z0-9][a-z0-9._-]{0,63}`.

## 2. plugin.json

A UTF-8 JSON object (a BOM is accepted), 64 KB at most, no comments, no `NaN`. Unknown keys are
ignored.

| Key | Required | Meaning (lengths in UTF-8 bytes) |
|---|---|---|
| `protocol` | yes | the integer `0` |
| `name` | yes | non-empty string, ≤ 256 |
| `version` | yes | non-empty string, ≤ 64 |
| `description` | no | ≤ 2048 |
| `command` | yes | 1 to 64 strings, each ≤ 4096; the first is the program |
| `command_macos` | no | macOS only: replaces `command` there (same limits); Windows ignores it |
| `capabilities` | yes | non-empty, from `"next"` (next words), `"rank"` (word choice), `"compose"` (sentence composition), `"translate"` (glosses), `"voice"` (speech recognition), `"convert"` (mixed typing), `"correct"` (correction) and `"remember"` (automatic notes), e.g. `["next","rank","compose"]`. `translate` and `voice`: section 7; the last three: section 8. A name the host does not know is skipped; one it knows is needed. **Zhiyi 1.9.3 and older refuse the whole manifest for a name they do not know**: with any of the last three the plugin works in 1.9.4 or newer only |
| `cloud` | no | boolean, default `false`. `true`: the plugin sends what is typed over the network, for whatever capability; the confirmation dialog says so. Only a statement, Zhiyi does not check it. Versions before 1.9.4 ignore it |
| `voice` | with `"voice"` | an object; `mode` is required: `"final"` (non-streaming) or `"stream"` (streaming), see 7.2. The other keys: 7.1 |
| `translate` | no | an object, read only with `"translate"`, see 7.1 |
| `combine` | no | retired, new plugins do not write it. `"replace"` (default) or `"add"`. **Since v2 `add` is treated as `replace`**: the built-in model does not run for a scenario a plugin serves, so there are no built-in scores to add; the field is still accepted and checked but has no effect |
| `generate` | no | boolean, default `false`. `true` means "my compose answers may carry `sentences` (whole sentences I wrote)": ask me even when the composer made only one sentence. Composition only |
| `env` | no | object of strings, ≤ 64 entries; names non-empty, without `=` |

### How command[0] becomes a program

Resolved once, when the user confirms in Settings; the absolute path found is used from then on. The search rules and
how arguments are passed differ by platform: [Windows](../../docs/windows.md#english), [macOS](../../docs/macos.md#english).

The confirmation dialog shows the command
line and `env` whole, so a manifest whose command line plus `env` (each entry as `NAME=value` with
about 6 characters of layout) is over 2000 characters is refused when it is read ("too long to show whole"),
both by Zhiyi and by `zhiyi_plugin_check.py`. The count uses the command's first part as written; the dialog
shows the program's full path, so keep a margin.

### Consent

**The consent covers the whole plugin package**: any file in the plugin's folder added, removed,
renamed or changed (scripts, programs, models, `plugin.json`) needs a new confirmation (click "Reload"
after the change). This holds alike for a plugin imported from a .zip and for a folder copied into the
plugins folder by hand and picked up with "Reload". Only folders named `__pycache__` (Python's bytecode
cache) are left out. The folder may not hold links (junctions, symbolic links): with one the plugin is
`invalid` and cannot be confirmed.

The record is `SHA-256(package digest, program path, machine identifier)` (valid on the
computer it was given on), kept on this computer in `plugin_consent.json` (where: platform notes). The
package digest is SHA-256 over every file in the folder (recursively, sorted by the UTF-8 bytes of the
relative path, `/` between the parts, case kept), each as: the relative path, a 0 byte, the size as 8
bytes little-endian, the contents. A record of the old form (the bytes of `plugin.json`, the program
path and the machine identifier) no longer matches: confirm once more. A plugin must not write this file.

The host reads the whole folder for the package digest before each start of the plugin's process (so
also at a reload and when the IME restarts), not while it runs: a folder changed while the plugin runs
keeps it running, and **the next reload or restart** asks for the confirmation again. With no record for
the plugin (or one whose program is not an absolute path that is still there, on Windows an `.exe`) the folder is not read and
the plugin is `needs_consent` at once; when the IME's service stops during the reading, the plugin's state
does not change.

**A plugin must not write anything into its own folder** (caches, logs, user data, downloaded models):
any write there means confirming it again. Write into the `data_dir` given in `initialize`
(one data folder per plugin, where: platform notes; made by the host; `self.data_dir` in the Python helper). The
host's own `plugin.log` is there too. In Settings the user can click "Open plugin data folder" to see it.
The host points `PYTHONPYCACHEPREFIX` at
`pycache` inside `data_dir`, so Python writes its `.pyc` files into the data folder (only the first start compiles),
never into the plugin's folder, and does not read the plugin's `__pycache__`; without a data folder it sets
`PYTHONDONTWRITEBYTECODE=1` instead and no bytecode is written. Note that the data folder is writable by
the user, so the `.pyc` files cached there are not covered by the consent: this moves the gap left by
`__pycache__` not being in the digest out of the package rather than closing it (the consent record does not
stop the same user from changing files anyway).

Consent withdrawn while the plugin runs (the record changed, or the confirmed program gone): the running process **keeps running until the next reload** ("Reload", a settings change that restarts it, the IME restarting). Meanwhile its status has `"consent_withdrawn": true` and Settings says the consent was withdrawn and the plugin stops at the next reload. It is not started again after that (nor after a crash or an idle stop): its state is `needs_consent` until it is confirmed again.

## 3. The process

| Item | Behaviour |
|---|---|
| Count | one process per plugin, also when chosen for next words, word choice and sentence composition at once |
| Working folder | the plugin's folder |
| Environment | the service's, plus `PYTHONUTF8=1`, `PYTHONUNBUFFERED=1`, `PYTHONPYCACHEPREFIX` (`pycache` inside `data_dir`; `PYTHONDONTWRITEBYTECODE=1` instead when there is no `data_dir`), then `env` (for no bytecode cache, set `PYTHONDONTWRITEBYTECODE=1` in `env`) |
| Child processes | ended with the plugin |
| stdin / stdout | the protocol only |
| stderr | appended to `plugin.log` in the data folder (not in the plugin's folder), about 1 MB at most (then started over) |
| Writable folder | the plugin's data folder, `data_dir` in `initialize`; the plugin's own folder must not be written (see "Consent") |
| Start | when first needed |
| Idle | stopped after 10 minutes without requests, started again when needed |
| Stop | a `shutdown` notification, then stdin is closed; ended after 2 s (about 1.5 s when the service itself exits) |
| Start timeout | `initialize` not answered within 120 s: a failure |
| Hang | a request waiting and no answer at all for 60 s: the process is ended. Next words, word choice and composition have no other time limit; translate and voice requests also have their own deadlines (7.1, 7.2, 7.4) |
| Failure | a failed start, a crash, any exit the host did not ask for (code 0 too), a hang, an over-long line. Restarted at the next need, 1 s after the first and 5 s after the second; the third within 10 minutes turns it off until "Reload". Timeout restarts (7.4) are counted apart from crashes |

`plugin.json`, the whole plugin folder (the package digest) and the consent are read again before
every start of the process. "Reload" restarts
it and forgets failures and "not offered"; any change of the plugin settings (a reload included)
voids the cached answers.

## 4. Messages

JSON-RPC 2.0, one UTF-8 JSON object per line ended by `\n` (`\r\n` accepted, empty lines ignored, a
BOM allowed on the first line).

- 1 MB per line at most (a longer one ends the process); 64 levels of nesting at most.
- A line that is not a JSON object is ignored and noted in the status. **Log to stderr.**
- An answer that is not valid UTF-8 (an invalid byte, or a lone surrogate escape in a string such as `\ud800` without its pair) fails **at once**, without the 60 s wait, and is **not a crash**: the process is not ended. The host sends the same request again, at most twice (three sends in all), then gives that request up; the status's `last_error` names the cause (not valid UTF-8). Such a line whose `id` cannot be read is a line that is not a message. The exception: an `initialize` answer that is not valid UTF-8 is not sent again; it is a **failed start** (one failure, restarted or turned off by the "Failure" row). The Python helper (`zhiyi_plugin.py`) always writes valid UTF-8; writing by hand, do not let `ensure_ascii=True` print a lone surrogate.
- Messages with a `method` member (notifications or requests from the plugin) are ignored, except
  `voice.partial` and `voice.progress` from a plugin granted `voice` (7.2); other messages without
  an integer `id` are ignored too.
- `NaN`, `Infinity`, `-Infinity` (Python prints them by default) count as `null`, and so does a number
  outside double range (`1e999`): that one score is "no opinion", the rest of the answer counts.
- Request ids are increasing integers. Stale or unknown ids are ignored.
- At most one request per capability is with the plugin at a time. With several capabilities on,
  **a `next`, a `rank`, a `compose`, a `translate` and a voice request (and `voice.audio`
  notifications) may arrive before the first is answered**.
- Answers may come in any order; the `id` says which is which. The helper handles requests one after the other: a very
  slow `compose` makes a `rank` for the same plugin wait. The 60 s hang timer starts again with every
  answer, so nothing is killed by mistake. A plugin that mostly waits for the network sets `parallel = True` in its class: then
  each capability has a thread of its own.
- Only the newest waiting request is kept: a slow plugin does not receive the ones in between.

### 4.1 initialize

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocol":0,"client":{"name":"zhiyi","version":"1.8.0"},"capabilities":["next","rank","compose"],"data_dir":"C:\\Users\\me\\AppData\\Local\\zhiyi\\plugin-data\\my-model"}}
{"jsonrpc":"2.0","id":1,"result":{"protocol":0}}
```

`capabilities` is what the user lets the plugin do this time (offered by the manifest and chosen in
Settings). `data_dir` (new; missing with older versions of Zhiyi) is a folder the plugin may write in,
already made; the plugin's own folder must not be written (see "Consent"). With `translate` or `voice`
granted, `params.features` is `["cancel","voice.progress"]` (the host sends `cancel` notifications, 7.4,
and accepts `voice.progress`, 7.2); with `voice`, `params.voice_mode` (7.2). With only `convert`, `correct` or `remember`
granted, `features` is `["cancel"]`. Older plugins never see these
members. Answer with
`result.protocol` = 0; an `error`, anything else, or an answer that is not valid UTF-8 is a failed start. Load
your model here (within 120 s). When the choice changes the set, the process is stopped and started
with the new one at the next need.

### 4.2 next

```json
{"jsonrpc":"2.0","id":2,"method":"next","params":{"lang":"en","context":"Thank you for ","count":5}}
{"jsonrpc":"2.0","id":2,"result":{"words":[{"text":"your","p":0.31},{"text":"the"}]}}
```

Sent after a word is committed (a candidate picked in Chinese mode; a word and a space in English
mode; after picking a next word), when next words are on (General page). Asked with the
recommendation model off too.

| Parameter | Meaning |
|---|---|
| `lang` | `"zh"` (Simplified and Traditional alike: write as the `context` is written) or `"en"` |
| `context` | the text before the caret, the committed word included; line breaks are `\n`, and **there may be several lines: continue only the end of the last one**. At most N code points, N being the next-words row's Context number in Settings > Models (default 256); see 4.7. A program opened before the number was raised gives at most about 170 Chinese characters until it is restarted; may be empty |
| `count` | how many words are shown at most (1 to 10: the candidates per page; 10 for advanced next words) |
| `after` | **only when asked for the advanced model** (8.5): the text behind the caret, 128 characters at most, `""` when there is none |

Answer:

- `{"words":[…]}`, best first; each an object `{"text":…,"p":…}`: `text` is the word, `p` (optional) its probability, a number from 0
  to 1, left out when unknown. (For old plugins the host still accepts a plain string, the same as an object without `p`; a new plugin
  should use objects only.)
- With a `p`: a word whose `p` is a non-number other than `null`, or is under `laya.next_min_probability`
  (default 0.001), is dropped. Without `p` nothing is filtered; `"p": null` is the same as no `p`.
- Words over 32 UTF-16 units, with control characters (C0, DEL, C1, line breaks, tabs, U+2028/2029),
  with bidirectional controls (U+061C, U+200E/F, U+202A-202E, U+2066-2069), blank (nothing but spaces
  and invisible characters such as U+00A0, U+200B, U+200D, U+FEFF) or repeated are dropped; words are
  taken until `count`.
- A word is typed as given (in English a space follows according to "auto space"): no leading or
  trailing spaces.
- **With a next-words plugin chosen there are no built-in words, and no switch to the built-in model.** Next words wait for the
  plugin's answer and none are shown meanwhile: answer quickly.
- An empty list (or nothing left after filtering), a `null`, missing or malformed `result`, an `error`, a timeout, a process that
  is not ready, a private box: no next words this time.
- A passing problem (the service cannot be reached) must be an `error`, not `null`: Settings then says what is wrong (4.6).

### 4.3 rank

Word choice only **reorders** dictionary words, it never makes new ones: `kind` in `candidates` is always `"word"`; composed
sentences belong to sentence composition (4.4). (A plugin should still tolerate `"sentence"`, for compatibility.)

```json
{"jsonrpc":"2.0","id":3,"method":"rank","params":{"scheme":"pinyin","input":"gongshi","pinyin":"gong'shi","context":"这道题要用","candidates":[{"text":"公司","kind":"word"},{"text":"公式","kind":"word"},{"text":"攻势","kind":"word"}]}}
{"jsonrpc":"2.0","id":3,"result":{"scores":[-3.1,-0.2,-5.0]}}
```

Sent for the **first page** of pinyin (full, initials, shuangpin) and Wubi input with at least two
words covering the whole code, when the first candidate covering the whole code is a word (not a
composed sentence), once the keys pause for `laya.continuation_delay_ms` (default 100 ms). Not for
symbol input, U / V mode or the English candidates mixed into Chinese typing; the word completions of English typing use the same method with
`scheme` `"english"` (4.3.1). Sent with the recommendation model off too.

| Parameter | Meaning |
|---|---|
| `scheme` | `"pinyin"` (shuangpin included), `"wubi"` or `"english"` (English word completion, 4.3.1) |
| `input` | the typed code (the shuangpin keys for shuangpin; the typed letters for `english`) |
| `pinyin` | the full pinyin of the first candidate covering the whole code, syllables separated by `'`; empty for Wubi, and may be empty otherwise; **absent** for `english` |
| `context` | the text before the caret (with what is already selected in this composition): at most N code points, N being the word-choice row's Context number in Settings > Models (default 128); see 4.7. **Line breaks may be `\r\n` or `\r`** (unlike `next`; the Python helper turns them into `\n`) |
| `candidates` | the words covering the whole code and not pinned by the user, up to two pages by default, in the **default order** (dictionary / frequency), not an order made by the built-in model. `kind` is always `"word"` |

Answer: `{"scores":[…]}`, one per candidate, higher is better.

- Read as logits or natural-log probabilities.
- A `null` entry is "no opinion" on that one. **Only a candidate with a score can go first**: scoring
  a subset means choosing within it. To keep the default order, answer `result: null`, not a list
  of nulls or zeros.
- `result: null`, a wrong length, or an entry that is neither number nor `null` (booleans are not):
  no opinion.
- The highest score goes first.
- Only the winner moves, the others keep their order; ties keep the order they had. With "Only lift
  exact pinyin matches to the top" on (General page, off by default) and candidates spelling every syllable of
  the input in full (fuzzy readings count when fuzzy pinyin is on), only those can win. Candidates at
  fixed places (custom phrases, date, English word, emoji) are placed afterwards.
- Word choice **never makes new words**: a `sentences` member in the answer (it is for composition) and the manifest's `combine`
  are ignored.

Timing: the default order is shown first and refreshed when the plugin answers. If the user typed
on, paged or moved the highlight, the answer is not applied to what is on screen; Space always
commits the first candidate shown. Answers ("no opinion" too) are cached in memory by (settings,
scheme, input, pinyin, context, candidates); errors and timeouts are not. So **give the same answer
to the same request**. After a refresh one composition is asked again at most 4 times (word choice and composition together). The user's
pick is not reported as such, but committed text (picked words and phrases too) is part of the
`context` of later requests.

Without an answer (not confirmed, crashed, timed out, `result: null`, an error) the candidates stay in the default order; the
built-in model's order is never put in its place.

**Two more things that matter:**

- A `null` result is kept for this input and not asked again. A passing problem (the service cannot be reached) must be an `error`.
- For the advanced model, your scores and those of the word-choice row's model on the Models page count half each, **averaged only
  over the words both scored**. So score at least two words. To pick just one, answer `[-5, 0, -5]`, not `[null, 0, null]`.

For the advanced model the request also has `after`: the text behind the caret, 128 characters at most, `""` when there is none (8.5).

#### 4.3.1 English word completion (`scheme` `"english"`)

English word completion is part of word choice: with a word-choice plugin chosen, the completions of the letters typed in English
word mode are **ordered by that plugin**. Zhiyi asks with the same `rank` method, `scheme` being `"english"`:

```json
{"jsonrpc":"2.0","id":5,"method":"rank","params":{"scheme":"english","input":"th","context":"Thank you for ","candidates":[{"text":"the","kind":"word"},{"text":"this","kind":"word"},{"text":"that","kind":"word"}]}}
{"jsonrpc":"2.0","id":5,"result":{"scores":[-0.4,-2.9,null]}}
```

Request (the format is fixed):

| Member | Meaning |
|---|---|
| `scheme` | `"english"` |
| `input` | the letters typed so far, in the case the user typed them |
| `context` | the text before the caret, as for pinyin word choice (the built-in English model's 1.5 times does not apply to plugins); may be empty |
| `candidates` | the words Zhiyi lists for those letters (completions, and the best spelling correction), at least 2, up to about two pages; in the **default order** (word frequency), not an order made by the built-in model; `kind` is always `"word"`. In the list that is shown, the letters exactly as typed always stay first whatever their score; when they are themselves a dictionary word (for example `the`) they are also among `candidates` and may be scored, but that does not move them. Further spelling corrections are not sent: they follow the best correction, and a correction the user keeps picking may take the first place |

**There is no `pinyin` member.** The answer is `{"scores":[…]}`, one per candidate, on the same scale as for word choice (logits or ln p,
higher is better, `null` = no opinion). **The ordering differs from pinyin word choice:**

- every candidate with a score is put in front, **stably sorted by score, best first** (ties keep their order), and the best is marked as
  recommended;
- candidates without a score (`null`) keep their relative order and go after the scored ones;
- `result: null`, a wrong length, or no candidate with a score: no opinion, the words stay in word-frequency order.

When it is sent: a word-choice plugin is chosen, the input mode is English word mode (not "letters only"), whenever the list of
candidate words is built, with at least 2 candidates. The list is first shown in frequency order and refreshed when the plugin answers;
typing on drops that answer (as for pinyin). The same (settings, `input`, `context`, candidates) is answered from the cache, so **give the
same answer to the same request**. Nothing is sent from a private or password box.

**A word-choice plugin must answer every scheme, abstaining on those it does not handle.** The manifest needs nothing for English (no
extra capability). If your model does not handle a scheme (it only knows Chinese, say), answer such a request with `result: null` (or
`null` for every entry): no opinion, and that scenario stays in the default order. Do not answer with an `error` (the request failed),
and above all never with `-32601` (method not found): that turns off all of word choice until a reload.

**v3 rule:** with a word-choice plugin chosen, English completion **never falls back to the built-in model**. When the plugin cannot
answer (not confirmed, crashed, timed out, abstained, a private box, answer still pending) the words stay in word-frequency order.

### 4.4 compose

Sentence composition is for **pinyin** input only: when a long pinyin string is typed and the first candidate covering the whole code is a
sentence built by the default composer (not a dictionary word), the pinyin has to become whole sentences. With a compose plugin chosen, **the plugin does that**;
the built-in model does not take part. A plugin can do it in two ways, and may use both:

1. **Choose**: Zhiyi's default composer (no model, frequency based) builds a few whole sentences and sends them as **hints**
   (`candidates`); the plugin scores them.
2. **Write**: the plugin writes sentences of its own in the `sentences` member of its answer. Zhiyi checks that each one reads as the
   typed pinyin and shows it only if it does (4.4.3).

An old plugin that only scores (answers `{"scores":[…]}`) keeps working unchanged.

#### 4.4.1 Request

```json
{"jsonrpc":"2.0","id":4,"method":"compose","params":{"scheme":"pinyin","input":"jintiantianqihenhao","pinyin":"jin'tian'tian'qi'hen'hao","context":"周末出门前看了看窗外，","candidates":[{"text":"今天天气很好","kind":"sentence"},{"text":"今天天气很号","kind":"sentence"},{"text":"金天天气很好","kind":"sentence"}]}}
```

Sent for the **first page** of pinyin (full, initials, shuangpin) input when the first candidate
covering the whole code is a composed sentence (not a word), once the keys pause for
`laya.continuation_delay_ms` (default 100 ms); with at least two such sentences. A plugin whose manifest says `"generate": true`
(one that writes sentences) is asked **with just one** too. Not when the composer made no sentence at all. Not for Wubi, English,
symbol input or U / V mode, and not when the first candidate covering the whole code is a word (that is word choice's business). So on
one page either word choice or composition is asked, never both, also when one plugin is chosen for both.

| Parameter | Meaning |
|---|---|
| `scheme` | always `"pinyin"` (shuangpin included) |
| `input` | the typed code (the shuangpin keys for shuangpin), 128 bytes at most; longer is not sent |
| `pinyin` | the full pinyin of the first candidate covering the whole code, syllables separated by `'`. Only an approximation for mixed initials and full pinyin |
| `context` | as in `rank` (same line-break rule), but N is the composition row's Context number (default 128) |
| `candidates` | the **hints**: the default composer's whole sentences (no model scored them), each covering the whole code and not pinned by the user, each at most 256 UTF-16 units (a longer one is left out and stays where it is). 1 to 16 (2 to 16 for a plugin that does not generate). `kind` is always `"sentence"` |

There is no new request field: a plugin that writes sentences knows that it does.

#### 4.4.2 Answer

```json
{"jsonrpc":"2.0","id":4,"result":{"scores":[-12.4,-31.0,null],"sentences":[{"text":"今天天气很好啊","score":-9.8},{"text":"今天天气真好","score":-10.2}]}}
```

- `scores` (optional, as before): one number or `null` per entry of `candidates`. A wrong length or a bad element makes Zhiyi **ignore
  this member** (not an error); `sentences` still counts.
- `sentences` (optional, new): an array of `{"text": string, "score": number}`; **at most 16 are read** (the rest is ignored: list the
  best first). An item with a missing or non-string `text`, a non-number or non-finite `score`, a `text` outside 1 to 64 characters, with
  control characters (U+0000-001F, U+007F-009F, U+2028, U+2029), bidirectional controls, nothing visible (as for words), or repeating an earlier item is dropped; the others stay. `text` is a
  WHOLE sentence for the whole typed input.
- `scores` and `sentences` share **one scale**: the sum of the log-probabilities (ln p) of the characters, higher is better. Do not
  normalise by length.
- A model that gives no probabilities (a chat service) may give just the order: `-1`, `-2`, `-3`, ... from the best down.
- No member says Simplified or Traditional: write as the `candidates` are written.
- No usable `scores` entry and no usable sentence is "no opinion" (the same as `result: null`).
- Only composition reads `sentences`; a word-choice answer's is ignored. `combine` is ignored.
- A hint equal to one of your sentences is merged into one (it counts as the hint): the hint takes the score of your `sentences` item
  only when its own score is `null`. A sentence equal to any other candidate of the page (word, pinned candidate, English, emoji) is dropped.

Order: the hints and your sentences are put in the order of their scores, best first, and the first is marked as recommended; hints
without a score go after the scored ones; ties keep their order (hints first, then your sentences in the order you gave them). With
"Only lift exact pinyin matches to the top" on and some sentences spelling the input in full, those come first. Words and the candidates at fixed places (custom
phrases, date, English word, emoji) do not move. Space always commits the first candidate shown. **If you answer with `sentences` only and
do not score the hints, your sentences go in front of every hint** (hints without a score come after all scored ones); to keep the
default composer's sentences in front, score the hints too and keep both on the same scale. After the ordering only the first 5
sentences stay in front (see the limits).

Limits:

| Item | Value |
|---|---|
| `sentences` read | 16 at most |
| your sentences added to the page | `16 - number of hints` at most (5 to 8 hints in practice), in the order you gave |
| whole sentences kept in front | once hints and your sentences are ordered by score, **only the first 5** stay in front; the other sentences move to the end of the list (behind the words covering part of the input). Give the best sentence the highest score and list it first |
| length of a sentence | 1 to 64 characters (and not more than the letters typed) |
| input | 128 bytes at most |
| hints | 1 to 16 (2 to 16 without `generate`), each at most 256 UTF-16 units |
| timeout | nothing new, the hang timer stays 60 s; answer within about 1 s |

Timing, caching and asking again are as for `rank`: the default order is shown first and refreshed when the plugin answers; typing on,
paging or moving the highlight drops the answer; answers are cached by (settings, scheme, input, pinyin, context, candidates), so **give
the same answer to the same request**. Without an answer (not confirmed, crashed, timed out, no opinion, every sentence of yours
refused and no usable `scores`) the sentences stay in the default composer's order; the built-in model's composition is never put in
its place.

#### 4.4.3 How Zhiyi checks the sentences you write

Every sentence has to **read as the pinyin the user typed**, otherwise it is not shown (and it is not an error):

1. The typed code with `'` removed is used (shuangpin keys are read as shuangpin). The sentence must have 1 to 64 characters and not
   more than the code has letters.
2. Every character must be one of the readings of its part of the input. A character's readings are the single-character readings in
   Zhiyi's dictionary (any of the readings it lists for a polyphonic character; the user's and the extension dictionaries count). A
   character the dictionary does not list under that reading does not match.
3. The input is cut into syllables as full pinyin; with fuzzy pinyin on, fuzzy matches count. In **initials** input (`jttq`) one letter
   stands for one character (`zh`/`ch`/`sh` count as one), mixed with full pinyin. The **last unfinished syllable** may be completed,
   but only for the sentence's last character.
4. Erhua: when the input ends in `r`, the sentence may end in 儿 (`huar` can be 花儿).
5. When there are several readings, the most regular one is taken (full pinyin over fuzzy, fuzzy over initials, initials over a
   completion); with no reading at all the sentence is dropped.

So: no punctuation or digits; no more (or fewer) characters than the pinyin has; whether the sentence makes sense is the plugin's
business, Zhiyi only guarantees that it reads as the typed pinyin.

### 4.5 shutdown

```json
{"jsonrpc":"2.0","method":"shutdown"}
```

A notification (no `id`, no answer). Exit soon, as also when stdin ends.

### 4.6 Errors

```json
{"jsonrpc":"2.0","id":3,"error":{"code":-32000,"message":"…"}}
```

- `-32601` (method not found): the capability counts as not offered and is not asked again until a
  reload.
- Any other error: this request failed, the process keeps running; only the code is noted in the
  status, never the message.
- **The user sees errors** (from 1.9.4): typing goes on, the candidate window shows a line "⚠ plugin name: reason", and Settings says it too.
  It goes with the next proper answer. A cancelled request (`-32800`), `null` and an answer that came too late are not errors. Next
  words tell once for each outage; automatic notes tell in Settings only.
- A plugin behind a remote service should use these codes, so that the user knows what to do; any other code only says that something went wrong:

| Code | Meaning | Name in the SDK |
|---|---|---|
| `-32020` | the key is missing or wrong | `BAD_KEY` |
| `-32021` | the service cannot be reached | `UNREACHABLE` |
| `-32022` | the service has no such model | `NO_MODEL` |
| `-32023` | out of credit, or too many requests | `LIMIT` |

**A passing problem must be an error, never `null`.** For word choice and composition `null` means "no opinion": it is
kept, and the same question is not asked again. An error is not kept.

### 4.7 How the context is cut, and in which order to write a prompt

`context` is cut the same way for every capability (from 1.9.4, for the built-in models too):

- N, picked by the user, is 0 (an empty string), 32, 64, 128, 256, 512 or 1024. `context` has at most N code points.
- **It is dropped in blocks**: when it is full, the first quarter goes at once, and then the start stays until it is full again. So it is
  often somewhat shorter than N. Below 64 there are no blocks: the last N.
- In another input box, or after a change further up, it is taken anew.

So requests in a row begin alike, and a service or a local model can go on from what it has read (prefix caching). For that, write the
prompt in this order:

1. the fixed instructions. **Put nothing that changes in them**: a count, the time or candidates go to the end;
2. `context`;
3. the rest: `after`, the pinyin, the candidates, the count.

With DeepSeek hits grow in steps of 128 tokens, and a prompt under about 256 tokens has none (measured 2026-12-26). What is hit costs much
less, but the answer does not come noticeably sooner.

## 5. When nothing at all is sent

- boxes a program marks as password or private;
- clients that have not reported their input box yet, or still run a component from before an update
  (no candidate refresh);
- Wubi, English and symbol input (no composition); a page whose first candidate covering the whole
  code is a word (no composition) or a composed sentence (no word choice); English word completion goes only to a word-choice plugin
  (`rank`, `scheme` `"english"`), and the English candidates mixed into Chinese typing are not sent;
- while plugins are off, not confirmed, the manifest is invalid or the plugin is turned off.

In those cases a scenario with a plugin **does not switch to the built-in model**: word choice (English completion too) and composition stay in the default order,
and no next words are shown; there are no machine glosses from a translate plugin (language-pack glosses still show),
and a voice plugin is refused (7.2).

Never sent: program names and window titles. Which candidate the user picked is not sent either as
such (committed text shows up in later `context`).

## 6. Status

The host writes `plugin_status.json` (where: platform notes):
`{id: {state, last_error, calls, p50_ms, p95_ms, time}}` (`last_error` is empty again once it works), with `state` one of `idle`, `starting`,
`running`, `stopping`, `restarting`, `disabled`, `needs_consent`, `invalid`. A running plugin whose consent was withdrawn also has `"consent_withdrawn": true` (it stops at the next reload). Optional
members too: `trouble` (which capability has a problem now, e.g. `{"rank":"key"}`; the reasons are `key`, `connect`, `model`, `quota`,
`timeout`, `stopped`, `other`: 4.6), `timeout_restarts` (a count of recent timeout restarts, 7.4), `needs_voice_ack: true` (chosen for voice,
the voice confirmation is missing), `dropped_notifications` (a count, 7.2) and `unused` (how many answers for the advanced model were
not used, and why: 8.6). It holds nothing that
was typed. "Settings > Models" shows it.

## 7. Translation and speech

A plugin may declare `"translate"` (the glosses next to candidates in learning mode) and `"voice"`
(speech recognition). The user chooses plugins in the Translation and Voice rows of Settings > Models (the
rows also list "Not used" and the built-in models Zhiyi recommends; "Not used" turns translation / voice
input off). **This Zhiyi runs `translate` and `voice` of both modes (`"final"`, `"stream"`)**; in earlier
versions a `"stream"` plugin was listed as "needs a newer Zhiyi" and could not be chosen. A voice plugin is confirmed twice:
the confirmation every capability has, then "Confirm voice" (the recording goes to the plugin; the dialog
names the mode and `cloud`). Older versions do not know the two names and find the manifest invalid.

### 7.1 The two objects in plugin.json

```json
"capabilities": ["voice", "translate"],
"voice": {"mode": "final", "languages": ["zh", "en", "yue"], "itn": false, "punctuated": true,
          "max_seconds": 120, "timeout_ms": 15000, "rtf": 1.0, "load_timeout_ms": 30000, "cloud": false},
"translate": {"sources": ["zh", "en"], "targets": ["en", "ja"], "pos": false, "alternatives": true,
              "timeout_ms": 10000, "cloud": false}
```

| Key | Default | Meaning (a wrong type or a value out of range makes the manifest invalid) |
|---|---|---|
| `voice.mode` | **required** | `"final"` or `"stream"` (7.2). Zhiyi follows it strictly and never guesses. The early drafts' `streaming` is not read |
| `voice.languages` | `["auto","zh","en","yue"]` | 1-32 codes (letters, digits, `-`, `_`; at most 16 bytes) |
| `voice.itn` | `false` | the plugin understands the `itn` parameter (numbers as digits); sent only when `true` |
| `voice.hotwords` | `false` | reserved: Zhiyi sends no hot words |
| `voice.punctuated` | `true` | the text has punctuation (a hint in Settings; Zhiyi adds none) |
| `voice.max_seconds` | 300 | whole number 5-300: the longest recording the plugin takes; Zhiyi uses the smaller of this and the user's limit |
| `voice.timeout_ms` | final 15000 / stream 10000 | whole number 2000-60000 |
| `voice.rtf` | final 1.0 / stream 0.5 | 0-3. The final answer is due `min(180 s, timeout_ms + rtf x seconds of audio)` after the recording ended (or after the plugin finished loading, if it was still loading) |
| `voice.load_timeout_ms` | 30000 | whole number 5000-120000: from the voice key to the plugin being ready (initialize answered: load models in `setup()`). For `final` the host waits until max(key + load_timeout_ms, end of recording + 3 s), then drops the recording with a "plugin still loading" message; for `stream` see `voice.begin` in 7.2 |
| `voice.cloud` | `false` | the plugin sends the recording over the network; the consent dialog says so prominently. A statement only: Zhiyi does not check it |
| `translate.sources` | `["zh","en"]` | a subset of `zh`, `en` |
| `translate.targets` | all eight | a subset of `en ja ko fr de es ru zh` |
| `translate.pos` / `alternatives` | `false` | answers carry `pos` / `alternatives` |
| `translate.timeout_ms` | 10000 | whole number 1000-30000 |
| `translate.cloud` | `false` | as `voice.cloud` |

**The text of one recording is at most 2047 bytes, about 682 Chinese characters**; the rest is dropped, and the voice bar says so. Mind it
with a large `max_seconds`: fast speech fills it in about three minutes.

Settings offers the translation targets you list, plus any whose language pack is installed. The host does
not filter requests by `sources` / `targets`, so answer `null` for a source or target you do not handle
(never an error).

The `voice` and `translate` objects are read only when `capabilities` lists the capability; otherwise
they are ignored (the check tool warns). The consent covers the whole plugin folder, these declarations
included: a change needs a new consent.

### 7.2 The two voice modes

Like HTTP's two ways of sending a body; on the wire still one JSON object per line. Audio is always 16 kHz
mono s16le (signed 16-bit little-endian), base64.

| | non-streaming `"final"` | streaming `"stream"` |
|---|---|---|
| while recording | Zhiyi sends nothing | `voice.begin` (a request; answer `{}` when ready), then about every 100 ms a `voice.audio` notification (`session`, `seq`, `offset`, `speaking`, `pcm`; packets vary in size) |
| when it ends | **one** request `voice.recognize`: `language`, `itn` (only with `voice.itn: true`), `sample_rate` 16000, `channels` 1, `format` `"s16le"`, `samples`, `reason` (`user`/`pause`/`max`), `pcm` = the **whole** recording | `voice.end` (a request: `session`, `total_samples`, `reason`; sent only after `voice.begin` was answered) |
| final text | the answer to `voice.recognize`, `{"text": "..."}`; `null` and `""` both mean nothing heard | the answer to `voice.end`, `{"text": "..."}`; `null` takes the last `voice.partial`, `""` means nothing heard. With an error nothing is typed, and the partial text on the bar is dropped |
| partial results | none | the notification `voice.partial {"session", "text"}` at any time: the **whole** hypothesis so far (a snapshot), drawn on the voice bar only |
| cancel | notification `cancel {"id"}` | notification `voice.cancel {"session"}` |
| in the SDK | override `recognize(self, audio)` | override `feed(self, session, pcm, offset, speaking)` and call `session.partial(text)` in it; `begin`, `end`, `cancel_session` are optional |
| Esc / nothing said | not a byte was sent | audio written since the key press cannot be taken back |

- The voice plugin is decided at the voice key: if the focused box is a password / private box, or Zhiyi
  does not know the box yet, the plugin is not used. Nothing is recorded, nothing is sent, and the voice bar
  says voice plugins are not used here. The built-in voice model is never used in its place.
- `initialize` carries `params.voice_mode` (the manifest's `mode`) when `voice` is granted. A plugin written
  for the other mode answers error `-32012` (the SDK does it; overriding both `recognize` and `feed` is a
  mismatch too). Without `voice` nothing is checked.
- `session` is an opaque string: compare for equality only (`"s10"` may follow `"s9"`). Drop `voice.audio`
  of any session but the current one.
- Lines from the host can be long: 300 s of non-streaming audio is about 12.2 MiB (12,800,300 bytes) in one
  line. Do not read with a line limit (Python asyncio's `StreamReader` defaults to 64 KiB: pass
  `limit=16*2**20`; Go's `bufio.Scanner` defaults to 64 KiB), and raise a JSON library's string limit to
  16 M characters or more. The SDK reads without a limit. Lines from the plugin stay at 1 MB at most.
- `language` is the recognition language the user set, sent only when `voice.languages` lists it:
  otherwise `"auto"` (when listed); with `"auto"` unlisted too, Zhiyi does not record and the voice bar
  says "The plugin does not support this language". A plugin only ever gets codes it listed.
- Error codes: `-32010` no speech (`raise zhiyi_plugin.PluginError(zhiyi_plugin.NO_SPEECH)`), `-32011`
  language not supported, `-32601` not offered, `-32000` anything else, `-32800` cancelled.
- A cancelled request is still answered **exactly once** (`-32800` at once is fine); a cancel for an
  unknown id or session is ignored.
- `voice.progress {"id"}` (final) / `{"session"}` (stream): an optional notification from the plugin,
  display only.
- Notifications from the plugin (`voice.partial`, `voice.progress`): at most 16 KiB a line and 64 KiB/s
  (a 2 s burst); more is dropped (counted as `dropped_notifications` in the status); flooding for 10 s
  restarts the plugin (a timeout restart, 7.4).
- Zhiyi turns line breaks, tabs, the other C0 control characters and U+2028/2029 of the answer's text into
  spaces (a run of spaces becomes one, none at the ends), removes DEL, the C1 controls and the bidirectional controls, cuts it to 2047 bytes (about 682 Chinese characters, never inside one; 7.1), and commits it by the built-in models'
  rules (at once after an auto-stop in tap mode, as an underlined composition when a key ended the
  recording). So the text can never press Enter.
- Streaming in detail:
  - The session opens at the voice key: `voice.begin` goes out as soon as the plugin is ready (`session`,
    `language`, `itn` (as above), `sample_rate` 16000, `channels` 1, `format` `"s16le"`, `max_seconds`). If it
    cannot go out within `load_timeout_ms` of the key (the plugin is still loading) it is not sent: the recording
    stops and the bar says the plugin is not ready. `voice.begin` is due by `max(key + load_timeout_ms,
    initialize answered + 2 s)`; an error answer stops the recording at once (`-32601`: not offered).
  - `voice.audio` packets are about 96 ms (3 x 512 samples; the last may be shorter); `seq` counts from 0,
    `offset` is the index of the packet's first sample, `speaking` is Zhiyi's voice detector. At most 4 packets
    wait unwritten in the pipe; the rest queue on Zhiyi's side and are never dropped.
  - When recording ends, the remaining audio is written, then `voice.end` (`session`, `total_samples`,
    `reason`: `user`/`pause`/`max`). It is due `min(180 s, timeout_ms + rtf x seconds of audio)` after the
    recording ended (or after `voice.begin` was answered, if later).
  - Only the current session's `voice.partial` counts; Zhiyi draws the newest one at most every 100 ms. When
    recording ends it stays on the bar (greyed) until the final text, which goes in by the built-in model's
    rules as with `final`.
  - Esc, no speech, switching programs, a timeout or changed settings send `voice.cancel {"session"}`;
    nothing is sent if `voice.begin` was not written yet. A written `voice.begin` / `voice.end` request is still
    answered exactly once (`-32800` is fine).
  - Push-to-talk (hold the key) only ends the recording at the release, `reason` `user`; nothing differs for
    the plugin.
- A very short recording may hold no speech, and some models (Whisper) make up a sentence for it: answer `-32010` when it is too
  short or has no voice in it.
- A plugin stops after 10 minutes without a request, and the next voice key loads the model again: make loading fast. Keep a big
  model outside the plugin's folder and give its absolute path in `env`.
- Load models in `setup()` (initialize) in both modes; keep `voice.begin` light. Write `"cloud": true` if
  the plugin goes online. Do not log audio or recognised text.

### 7.3 Translation

```json
{"jsonrpc":"2.0","id":7,"method":"translate","params":{"context":"今天天气","items":[
  {"text":"很好","source":"zh","target":"en"},{"text":"iPhone","source":"en","target":"zh"}]}}
{"jsonrpc":"2.0","id":7,"result":{"translations":[
  {"text":"very good","pos":[{"tag":"ADV","p":0.62}],"alternatives":[{"text":"fine"}]},"苹果手机"]}}
```

- `context`: the text before the caret, at most N code points, N being the Translation row's
  Context number in Settings > Models (default 32); see 4.7. Line breaks may be `\r\n` / `\r` (the helper gives `\n`).
- When it is sent: only while learning mode shows translations, never from a password / private box or a
  box not reported yet (language-pack glosses still show there). A page is sent once it has stayed the
  same for 150 ms (not at every key); a `null` entry is believed for 10 minutes.
- `source` is `"zh"` for Simplified and Traditional words alike.
- `items`: 1-100 (the candidates of a page that have no gloss); answer in order with **the same length**
  (another length fails the whole page; it is not "no translation").
- Each entry is a string, an object `{text, pos?, alternatives?}` (at most 2 alternatives) or `null`.
  `null` means "this word surely has no such translation"; a passing failure (a rate limit, a network
  error) **must** be an `error`.
- `pos`: at most 8 `{tag, p}` are read (UD tags; `p` clamped to 0-1, a non-number counts 0). Each text is
  folded like voice text and cut to 96 bytes; a text that folds to nothing, or that is the candidate itself
  (outer quotes removed, ASCII case ignored), is no translation; repeats are
  dropped; at most 3 senses are shown (the text and 2 alternatives).
- SDK: override `translate(self, request)` and return a list of `str`,
  `zhiyi_plugin.Translation(text, pos, alternatives)` or `None`.

### 7.4 Deadlines and cancel

- A `translate` request is due `translate.timeout_ms` after it is written to the plugin (never under 1 s);
  the voice requests are due as 7.1 and 7.2 say.
- Past the deadline, or when a newer page replaces a written `translate`, the host sends
  `{"jsonrpc":"2.0","method":"cancel","params":{"id":N}}` (a stream session: `voice.cancel {"session"}`).
  A request not written yet is simply taken back.
- A cancelled request must still be answered once (`-32800` is fine) within 10 s (of the cancel, or of its
  deadline when that is later), else the process is
  restarted (a "timeout restart"). The 5th timeout restart within 10 minutes turns the plugin off until
  "Reload"; timeout restarts are counted apart from crashes.
- 3 timeouts in a row of one capability also restart the process (a worker that hangs).
- 3 failed translate pages in a row (an error or a timeout) pause translate for 60 s.

## 8. The advanced model (needs Zhiyi 1.9.4)

Each of the five functions under Settings > Playground (实验室) > Advanced model (高级模型) can use your plugin instead, chosen one by one:

| Function | Capability | What the plugin does |
|---|---|---|
| Mixed typing (混输) | `convert` | writes a whole line of pinyin and English as text |
| Correct text (改错) | `correct` | sets a piece of text right |
| Automatic notes (自动记忆) | `remember` | finds what is worth noting in what was typed |
| Advanced word choice (高级选词) | `rank` (4.3) | scores the candidates |
| Advanced next words (高级联想) | `next` (4.2) | writes the words that follow |

- A function with a plugin does not ask the built-in advanced model, and does not fall back on it either.
- The length of `context` is picked on this page, apart from the Models page: by default 512 for mixed typing and advanced next words, 256 for
  advanced word choice. Correction always has 128, automatic notes none. How it is cut: 4.7.
- Nothing is sent in password and private boxes.
- Answers may be cached for the same request.

### 8.1 Deadlines and cancel

`convert`, `correct` and `remember` time out 30 s after they are written to the plugin (`playground.uni.own_model.timeout_ms` in the
configuration file). Then, or when the user typed on and the question is of no use any more, the host sends `cancel {"id"}`. A cancelled
request must still be answered once within 10 s (`-32800` is fine); the rules are those of 7.4. The SDK answers a `cancel` for you at
once and sets `request.cancelled`: a model that writes long texts looks at it now and then and stops early.

Each function has one request with the plugin at a time; of those waiting only the newest is kept.

### 8.2 convert (mixed typing)

```json
{"jsonrpc":"2.0","id":5,"method":"convert","params":{"scheme":"pinyin","script":"hans",
  "input":"wo jin tian  yao qu  Starbucks  kai hui","context":"下午好，","after":""}}
{"jsonrpc":"2.0","id":5,"result":{"text":"我今天要去 Starbucks 开会"}}
```

| Parameter | Meaning |
|---|---|
| `scheme` | `"pinyin"`, `"jyutping"` (write Cantonese), or `"english"`: nothing Chinese in the line. Copy it as a line of English or code; do not add, drop or change words, and write no Chinese characters: only capitals and spaces have an effect |
| `script` | what to write in: `"hans"` Simplified, `"hant"` Traditional |
| `input` | the line as typed, 1 to 1024 characters; see below |
| `context` / `after` | the text before the caret (by default at most 512 characters) and at most 128 characters behind it. For reference only: do not write them again |
| `words` | may be missing. Words of the user's own whose reading fits, at most 10 |
| `notes` | may be missing. With "Memory" (记忆) on, the notes that may matter, at most 10 |

How `input` is written:

- One space between two syllables; **two spaces are a space the user typed**.
- Shuangpin and Zhuyin are turned into pinyin already. `v` is `ü`, as in `lv xing`.
- A tone that was typed is a digit, 1 to 5, behind its syllable: `ni3 hao3`. Without one there is no digit.
- An initial alone (`w m`) is a syllable not finished.
- English, numbers, symbols, addresses and code stand as typed: `ba  sum  ( x+y )  gai yi xia`.
- A single space beside a symbol only separates as well: leave it out. Two are a space the user typed: `if  ( a = = b )` is written `if (a==b)`.

The answer:

- `{"text":"..."}`, one line of 1 to 1024 characters, no line breaks or control characters. No quotes around it, no explanation.
- Zhiyi compares it with the keys to cut it into words the user can change. **With characters too many or too few, or a number lost, the
  answer is not used** and the sentence Zhiyi composed itself stays.
- With `null`, an error or a timeout Zhiyi's own sentence stays as well.

### 8.3 correct

```json
{"jsonrpc":"2.0","id":6,"method":"correct","params":{"script":"hans","text":"我门明天在开会讨论一下。",
  "context":"大家好。","after":"谢谢。"}}
{"jsonrpc":"2.0","id":6,"result":{"text":"我们明天再开会讨论一下。"}}
```

| Parameter | Meaning |
|---|---|
| `script` | as in `convert` |
| `text` | the piece to set right, 1 to 1024 characters, line breaks possible |
| `context` / `after` | at most 128 characters before it and 64 behind it. For reference only: do not write them again |
| `words` / `notes` | as in `convert`; at most 5 `words` |

The answer `{"text":"..."}` is the **whole piece** set right: at most 2048 characters, line breaks allowed, not empty, no other control
characters. When nothing needs changing, answer `null` or the piece as it was.

**How much to change is up to your model**: polishing, rewriting or translating are fine. The user sees the changes in a small window
first, and the text is replaced only after they press a key.

### 8.4 remember (automatic notes)

```json
{"jsonrpc":"2.0","id":8,"method":"remember","params":{"text":"我下个月搬到杭州，以后不打羽毛球了，改打网球",
  "notes":[{"id":1,"text":"住在北京"},{"id":2,"text":"喜欢打羽毛球"},{"id":3,"text":"我叫小明","locked":true}]}}
{"jsonrpc":"2.0","id":8,"result":{"edits":[
  {"op":"change","id":2,"text":"喜欢打网球"},{"op":"add","text":"下个月搬到杭州"}]}}
```

When: with "Automatic notes" on, in the background, some time after the user stops typing. The plugin is started for it if it is not
running.

| Parameter | Meaning |
|---|---|
| `text` | what the user typed lately, 1 to 1024 characters, perhaps from several programs, with line breaks between |
| `notes` | notes that may matter, at most 8, possibly none. An `id` counts in this request only. `"locked": true`: may not be changed or deleted |

The answer is `{"edits":[...]}`, 16 at most are read; `null` or an empty list when nothing is worth noting:

- `{"op":"add","text":"..."}` a new note;
- `{"op":"change","id":2,"text":"..."}` a whole new text for a note;
- `{"op":"delete","id":2}` deletes a note.

A note has 4 to 256 characters and no line breaks. Zhiyi checks each edit and drops a bad one alone: something the user did not type,
passwords, health, passing matters, changes the user did not allow, and so on. So keep to the words that were typed, one fact to a note.

- **Copy what was typed: no other wording, no other word forms.** For `I work as a nurse`, `Works as a nurse` is dropped.
- **Use `change` only when what was typed mentions the old note**: at least three tenths of its words (without those every sentence has, such as
  "I", "my", 我, 喜欢) stand in it, else the change is dropped. When it is not mentioned, use `add`: with the note 住在北京 and a text that only
  says 搬到杭州, that is an `add`.
- **Write a name as 我叫某某**: 叫阿宝 has fewer than 4 characters and is dropped.

### 8.5 rank and next for the advanced model

Methods and answers are those of 4.3 and 4.2, with three differences:

- The request also has `after`: the text behind the caret, by default at most 16 characters (up to 128 in the configuration), `""` when there is none. On the Models page there is
  no such member, nor while the user's confirmation of the plugin is of a version that did not mention it.
- The scores count half, those of the model on the Models page the other half (4.3). The same holds for next words: give a `p` with
  every word; if one is missing, all of them count by their place only.
- Next words wait 200 ms before they are shown first. A later answer is filled in while that page is still there and the user did
  nothing: a slower model is of use, too.

Advanced next words are asked for Chinese only; advanced word choice not for Jyutping and imported tables. One plugin chosen for word
choice (or next words) both on the Models page and for the advanced model is asked once, as for the Models page, without `after`.

### 8.6 Answers that were not used

The plugin's entry in `plugin_status.json` has `unused`: which function, how many times, and the last reason, never the text, e.g.
`"unused":{"convert":{"count":2,"reason":"did not match the keys"}}`.
