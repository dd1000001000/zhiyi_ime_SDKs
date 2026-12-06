# Zhiyi model plugin protocol 0

[中文](protocol.md)

This describes what the input method's background service `zhiyi-server.exe` (the "host") actually
does. Protocol 0 is experimental and may change incompatibly. Machine-readable formats are in
[../schema/](../schema/); the user's view is in
[docs/model-plugins.en.md](https://github.com/dd1000001000/zhiyi_ime/blob/main/docs/model-plugins.en.md).

## 1. Plugin folder

`%USERPROFILE%\zhiyi\plugins\<id>\` (with a chosen data folder, `<data folder>\zhiyi\plugins\<id>\`).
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
| `capabilities` | yes | `["next"]`, `["rank"]` or both |
| `combine` | no | word choice only: `"replace"` (default) or `"add"` |
| `env` | no | object of strings, ≤ 64 entries; names non-empty, without `=` |

### How command[0] becomes a program

Resolved once, when the user confirms in Settings; the absolute path found is used from then on:

- an absolute path is used as it is;
- a relative path with `\` or `/` starts at the plugin's folder;
- a bare `xxx.exe` is looked for in the plugin's folder, then in `PATH`;
- a bare name (`python`) gets `.exe` and is looked for in the absolute folders of `PATH`; never the
  current folder or Zhiyi's install folder. It is the `PATH` Settings sees; a `PATH` in `env` plays
  no part;
- `.bat`, `.cmd`, `.ps1` are refused; the result must be an existing `.exe`.

Arguments are quoted by the `CommandLineToArgvW` rules. The confirmation dialog shows the command
line and `env` whole; a plugin with more than about 2000 characters of them cannot be confirmed.

### Consent

The record is `SHA-256(all bytes of plugin.json, program path, Windows machine identifier)` (valid on the computer
it was given on), kept on this computer in
`%LOCALAPPDATA%\zhiyi\plugin_consent.json`. Any byte of `plugin.json` or another program path needs a
new confirmation (click "Reload" after the change). **Scripts, models and other files are not part
of the hash**: changing them does not ask again. A plugin must not write this file.

## 3. The process

| Item | Behaviour |
|---|---|
| Count | one process per plugin, also when chosen for both next words and word choice |
| Working folder | the plugin's folder |
| Environment | the service's, plus `PYTHONUTF8=1`, `PYTHONUNBUFFERED=1`, then `env` |
| Window, priority | none; below normal |
| Child processes | in the same job object: ended with the plugin |
| stdin / stdout | the protocol only; just the three standard handles are inherited |
| stderr | appended to `plugin.log` in the plugin's folder, about 1 MB at most (then started over) |
| Start | when first needed |
| Idle | stopped after 10 minutes without requests, started again when needed |
| Stop | a `shutdown` notification, then stdin is closed; ended after 2 s (about 1.5 s when the service itself exits) |
| Start timeout | `initialize` not answered within 120 s: a failure |
| Hang | a request waiting and no answer at all for 60 s: the process is ended. No other time limit |
| Failure | a failed start, a crash, any exit the host did not ask for (code 0 too), a hang, an over-long line. Restarted at the next need, 1 s after the first and 5 s after the second; the third within 10 minutes turns it off until "Reload" |

`plugin.json` and the consent are read again before every start of the process. "Reload" restarts
it and forgets failures and "not offered"; any change of the plugin settings (a reload included)
voids the cached answers.

## 4. Messages

JSON-RPC 2.0, one UTF-8 JSON object per line ended by `\n` (`\r\n` accepted, empty lines ignored, a
BOM allowed on the first line).

- 1 MB per line at most (a longer one ends the process); 64 levels of nesting at most.
- A line that is not a JSON object is ignored and noted in the status. **Log to stderr.**
- Messages with a `method` member (notifications or requests from the plugin) and messages without
  an integer `id` are ignored.
- `NaN`, `Infinity`, `-Infinity` (Python prints them by default) count as `null`. A number outside
  double range makes the line invalid.
- Request ids are increasing integers. Stale or unknown ids are ignored.
- At most one request per capability is with the plugin at a time. With both capabilities on, **a
  `next` and a `rank` may arrive before the first is answered**: handle them in order.
- Only the newest waiting request is kept: a slow plugin does not receive the ones in between.

### 4.1 initialize

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocol":0,"client":{"name":"zhiyi","version":"1.8.0"},"capabilities":["next","rank"]}}
{"jsonrpc":"2.0","id":1,"result":{"protocol":0}}
```

`capabilities` is what the user lets the plugin do this time (offered by the manifest and chosen in
Settings). Answer with `result.protocol` = 0; an `error` or anything else is a failed start. Load
your model here (within 120 s). When the choice changes the set, the process is stopped and started
with the new one at the next need.

### 4.2 next

```json
{"jsonrpc":"2.0","id":2,"method":"next","params":{"lang":"en","context":"Thank you for ","count":5}}
{"jsonrpc":"2.0","id":2,"result":{"words":["your",{"text":"the","p":0.12}]}}
```

Sent after a word is committed (a candidate picked in Chinese mode; a word and a space in English
mode; after picking a next word), when next words are on (General page). Asked even when the
recommendation model is off or has no next-word part. While the process is not ready, the built-in
model answers this time and the plugin is started.

| Parameter | Meaning |
|---|---|
| `lang` | `"zh"` or `"en"` |
| `context` | the text before the caret, the committed word included; line breaks are `\n`. At most the number of code points chosen in Settings (0/32/64/128/256); one reading of the box carries about 510 bytes (some 170 Chinese characters), so 256 is a cap, not a promise; may be empty |
| `count` | how many words are shown at most (1 to 10: the candidates per page) |

Answer:

- `{"words":[…]}`, best first; each a string or `{"text":…,"p":…}`.
- `p` is a probability: a word whose `p` is not a number or is under `laya.next_min_probability`
  (default 0.01) is dropped. Without `p` nothing is filtered.
- Words over 32 UTF-16 units, with control characters (line breaks, tabs, U+2028/2029), blank or
  repeated are dropped; words are taken until `count`.
- A word is typed as given (in English a space follows according to "auto space"): no leading or
  trailing spaces.
- **The plugin's words replace the built-in model's.** Once the process is ready, next words wait
  for its answer and none are shown meanwhile: answer quickly.
- An empty list (or nothing left after filtering): no next words this time.
- A `null`, missing or malformed `result`, or an `error`: the built-in words are shown (none when
  the recommendation model is off).

### 4.3 rank

```json
{"jsonrpc":"2.0","id":3,"method":"rank","params":{"scheme":"pinyin","input":"gongshi","pinyin":"gong'shi","context":"这道题要用","candidates":[{"text":"公司","kind":"word"},{"text":"公式","kind":"word"},{"text":"攻势","kind":"word"}]}}
{"jsonrpc":"2.0","id":3,"result":{"scores":[-3.1,-0.2,-5.0]}}
```

Sent for the **first page** of pinyin (full, initials, shuangpin) and Wubi input with at least two
candidates to compare, once the keys pause for `laya.continuation_delay_ms` (default 100 ms). Not
for English candidates, symbol input or U / V mode. Sent with the recommendation model off too.

| Parameter | Meaning |
|---|---|
| `scheme` | `"pinyin"` (shuangpin included) or `"wubi"` |
| `input` | the typed code (the shuangpin keys for shuangpin) |
| `pinyin` | the full pinyin of the first candidate covering the whole code, syllables separated by `'`; empty for Wubi, and may be empty otherwise |
| `context` | the text before the caret (with what is already selected in this composition). At most the smaller of the Settings value and `laya.context_chars` (default 128) code points. **Line breaks may be `\r\n` or `\r`** (unlike `next`; the Python helper turns them into `\n`) |
| `candidates` | those covering the whole code and not pinned by the user, up to two pages by default, in the built-in order. `kind`: `"word"` (a dictionary word) or `"sentence"` (a composed one) |

Answer: `{"scores":[…]}`, one per candidate, higher is better.

- Read as logits or natural-log probabilities.
- A `null` entry is "no opinion" on that one. **Only a candidate with a score can go first**: scoring
  a subset means choosing within it. To keep the built-in result, answer `result: null`, not a list
  of nulls or zeros.
- `result: null`, a wrong length, or an entry that is neither number nor `null` (booleans are not):
  no opinion.
- `"combine":"replace"` (default): the highest score goes first.
- `"combine":"add"`: value = the built-in model's log score + the log-softmax of the plugin's scores
  over the scored candidates; when not every candidate has a built-in score (no model, say),
  `-ln(position)` (first position = 1) stands in. The highest value goes first. So the scale of
  your scores matters. The same score for every candidate is no opinion (the built-in page stays).
- Only the winner moves, the others keep their order; ties keep the order they had. With "full
  pinyin first" on and candidates spelling the input in full, only those can win. Candidates at
  fixed places (custom phrases, date, English word, emoji) are placed afterwards.

Timing: the built-in result is shown first and refreshed when the plugin answers. If the user typed
on, paged or moved the highlight, the answer is not applied to what is on screen; Space always
commits the first candidate shown. Answers ("no opinion" too) are cached in memory by (settings,
scheme, input, pinyin, context, candidates); errors and timeouts are not. So **give the same answer
to the same request**. After a refresh one composition is asked again at most 3 times. The user's
pick is not reported as such, but committed text (picked words and phrases too) is part of the
`context` of later requests.

### 4.4 shutdown

```json
{"jsonrpc":"2.0","method":"shutdown"}
```

A notification (no `id`, no answer). Exit soon, as also when stdin ends.

### 4.5 Errors

```json
{"jsonrpc":"2.0","id":3,"error":{"code":-32000,"message":"…"}}
```

- `-32601` (method not found): the capability counts as not offered and is not asked again until a
  reload.
- Any other error: this request failed, the process keeps running; only the code is noted in the
  status, never the message.

## 5. When nothing at all is sent

- boxes a program marks as password or private;
- clients that have not reported their input box yet, or still run a component from before an update
  (no candidate refresh);
- while plugins are off, not confirmed, the manifest is invalid or the plugin is turned off.

Never sent: program names and window titles. Which candidate the user picked is not sent either as
such (committed text shows up in later `context`).

## 6. Status

The host writes `%LOCALAPPDATA%\zhiyi\plugin_status.json`:
`{id: {state, last_error, calls, p50_ms, p95_ms, time}}` with `state` one of `idle`, `starting`,
`running`, `stopping`, `restarting`, `disabled`, `needs_consent`, `invalid`. It holds nothing that
was typed. "Settings > Advanced" shows it.
