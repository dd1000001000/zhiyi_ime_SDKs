#!/usr/bin/env python3
# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Checks a Zhiyi IME model plugin the way the input method's service runs it.

    python zhiyi_plugin_check.py check <plugin folder>   manifest, start, requests, shutdown
    python zhiyi_plugin_check.py bench <plugin folder>   speed and top-1 on bench_cases.jsonl

Both RUN the plugin's program, with your account's rights: only check code you trust. Nothing in
Zhiyi's settings or folders is read or changed. Standard library only, Python 3.8 or newer.

Exit status: 0 fine (warnings allowed), 1 warnings with --strict, 2 errors.
"""
import argparse
import json
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time

PROTOCOL = 0
MAX_MANIFEST = 64 * 1024
MAX_LINE = 1024 * 1024
MAX_NESTING = 64
MAX_WORD_UNITS = 32          # UTF-16
MIN_PROBABILITY = 0.01       # laya.next_min_probability's default
START_TIMEOUT = 120.0
CALL_TIMEOUT = 60.0
STOP_GRACE = 2.0
MOST_SHOWN_COMMAND = 2000    # command and environment the consent dialog can show whole
METHOD_NOT_FOUND = -32601


class Report:
    def __init__(self):
        self.errors = 0
        self.warnings = 0

    def ok(self, text):
        print("  ok     " + text)

    def note(self, text):
        print("  note   " + text)

    def warn(self, text):
        self.warnings += 1
        print("  warn   " + text)

    def error(self, text):
        self.errors += 1
        print("  ERROR  " + text)

    def status(self, strict):
        print("%d error(s), %d warning(s)" % (self.errors, self.warnings))
        if self.errors:
            return 2
        return 1 if strict and self.warnings else 0


# --- plugin.json, as server/src/plugin_manifest.cc reads it ----------------------------------

class ManifestError(Exception):
    pass


def _no_constant(name):
    raise ValueError(name + " is not JSON")


def _finite(text):
    value = float(text)
    if math.isinf(value):
        raise ValueError("number out of range")
    return value


def _utf8_length(text):
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise ManifestError("plugin.json is not a JSON object (a lone surrogate)")


def _text_member(data, name, limit, required, default=""):
    if name not in data:
        if required:
            raise ManifestError('"%s" is missing' % name)
        return default
    value = data[name]
    if not isinstance(value, str):
        raise ManifestError('"%s" must be a string' % name)
    if (required and not value) or _utf8_length(value) > limit or "\0" in value:
        raise ManifestError('"%s" is empty or too long' % name)
    return value


def load_manifest(folder):
    """The manifest of the plugin in `folder` (its name is the id); ManifestError if invalid."""
    folder = os.path.abspath(folder)
    plugin_id = os.path.basename(folder)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", plugin_id):
        raise ManifestError("the folder's name %r is not a plugin id (a-z 0-9 . _ -, starting with "
                            "a letter or digit, 64 at most)" % plugin_id)
    try:
        with open(os.path.join(folder, "plugin.json"), "rb") as file:
            raw = file.read(MAX_MANIFEST + 1)
    except OSError:
        raw = None
    if raw is None or len(raw) > MAX_MANIFEST:
        raise ManifestError("plugin.json is missing, unreadable or over 64 KB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), parse_constant=_no_constant, parse_float=_finite)
    except (ValueError, RecursionError) as error:
        raise ManifestError("plugin.json is not a JSON object (%s)" % error)
    if not isinstance(data, dict):
        raise ManifestError("plugin.json is not a JSON object")

    protocol = data.get("protocol")
    if type(protocol) is not int or protocol != PROTOCOL:
        raise ManifestError('"protocol" must be 0')
    manifest = {"id": plugin_id, "folder": folder, "data": data}
    manifest["name"] = _text_member(data, "name", 256, True)
    manifest["version"] = _text_member(data, "version", 64, True)
    _text_member(data, "description", 2048, False)

    command = data.get("command")
    if not isinstance(command, list) or not command or len(command) > 64:
        raise ManifestError('"command" must be a list of strings')
    for part in command:
        if not isinstance(part, str):
            raise ManifestError('"command" must be a list of strings')
        if _utf8_length(part) > 4096 or "\0" in part:
            raise ManifestError('a part of "command" is too long')
    if not command[0]:
        raise ManifestError('"command" names no program')
    manifest["command"] = command

    capabilities = data.get("capabilities")
    if (not isinstance(capabilities, list) or not capabilities
            or any(item not in ("next", "rank") for item in capabilities)):
        raise ManifestError('"capabilities" must list "next" and/or "rank"')
    manifest["capabilities"] = [name for name in ("next", "rank") if name in capabilities]

    combine = _text_member(data, "combine", 16, False, "replace")
    if combine not in ("replace", "add"):
        raise ManifestError('"combine" must be "replace" or "add"')
    manifest["combine"] = combine

    env = data.get("env", {})
    if not isinstance(env, dict) or len(env) > 64:
        raise ManifestError('"env" must be an object of strings')
    for name, value in env.items():
        if not isinstance(value, str) or not name or "=" in name or "\0" in name:
            raise ManifestError('"env" must be an object of strings')
        _utf8_length(name)
        if _utf8_length(value) > 4096 or "\0" in value:
            raise ManifestError('a value in "env" is too long')
    manifest["env"] = env
    return manifest


def _is_absolute(path):
    return (len(path) >= 3 and path[1] == ":" and path[2] in "\\/") or path.startswith("\\\\")


def _is_file(path):
    # lexists: a Microsoft Store "python" is an alias that os.stat cannot follow.
    return os.path.lexists(path) and not os.path.isdir(path)


def resolve_command(manifest):
    """The program command[0] names, found as Settings finds it when the user confirms."""
    first = manifest["command"][0]
    extension = os.path.splitext(first)[1].lower()
    if extension in (".bat", ".cmd", ".ps1"):
        raise ManifestError("scripts cannot be started directly: name the interpreter's .exe")
    if any(c in first for c in '*?<>|"') or (not _is_absolute(first) and ":" in first):
        raise ManifestError('"command" is not a program name or path')
    has_folder = "\\" in first or "/" in first
    named_exe = extension == ".exe"
    name = first if named_exe else first + ".exe"
    folder = manifest["folder"]
    found = None
    if _is_absolute(name):
        found = os.path.abspath(name)
    elif has_folder:
        found = os.path.abspath(os.path.join(folder, name))
    elif named_exe and _is_file(os.path.join(folder, name)):
        found = os.path.join(folder, name)
    else:
        # PATH's absolute folders only; never the current folder.
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            entry = entry.replace('"', "")
            if _is_absolute(entry) and _is_file(os.path.join(entry, name)):
                found = os.path.abspath(os.path.join(entry, name))
                break
    if not found or not _is_file(found) or os.path.splitext(found)[1].lower() != ".exe":
        raise ManifestError("program not found: " + first)
    return found


def _quoted(argument):
    if argument and not any(c in argument for c in ' \t\n\v"'):
        return argument
    out, backslashes = '"', 0
    for c in argument:
        if c == "\\":
            backslashes += 1
            continue
        out += "\\" * (backslashes * 2 + 1 if c == '"' else backslashes) + c
        backslashes = 0
    return out + "\\" * (backslashes * 2) + '"'


def command_line(program, command):
    return " ".join(['"%s"' % program] + [_quoted(part) for part in command[1:]])


def _utf16_units(text):
    return len(text.encode("utf-16-le", "replace")) // 2


def check_manifest(folder, program_override, report):
    """Loads and reports; returns (manifest, program) or (None, None)."""
    try:
        manifest = load_manifest(folder)
    except ManifestError as error:
        report.error("plugin.json: %s" % error)
        return None, None
    report.ok("plugin.json: %s %s, %s%s" % (
        manifest["name"], manifest["version"], " + ".join(manifest["capabilities"]),
        ", combine " + manifest["combine"] if "rank" in manifest["capabilities"] else ""))
    known = {"protocol", "name", "version", "description", "command", "capabilities", "combine",
             "env", "$schema"}
    for key in manifest["data"]:
        if key not in known:
            report.warn('plugin.json: "%s" is not a key the host knows (ignored)' % key)
    if program_override:
        program = os.path.abspath(program_override)
        report.note("program given with --program: " + program)
    else:
        try:
            program = resolve_command(manifest)
        except ManifestError as error:
            report.error(str(error))
            return None, None
        report.ok("program: " + program)
        if "\\windowsapps\\" in program.lower():
            report.warn("this is a Microsoft Store alias: if the plugin does not start, name a "
                        "python.exe by its full path")
    shown = _utf16_units(command_line(program, manifest["command"])) + sum(
        6 + _utf16_units(name) + _utf16_units(value) for name, value in manifest["env"].items())
    if shown > MOST_SHOWN_COMMAND:
        report.error("the command and environment are too long to be shown whole (%d characters, "
                     "%d at most): Settings will not let the user confirm it"
                     % (shown, MOST_SHOWN_COMMAND))
    return manifest, program


# --- the process, as server/src/plugin_process.cc runs it ------------------------------------

def _kill_on_close_job(process):
    """A job that ends the plugin and what it started when closed (Windows)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                               wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not job
            or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits),
                                                  ctypes.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job, int(process._handle))):
        return None
    return lambda: kernel.CloseHandle(job)


def parse_line(line):
    """A line of the plugin's output as the host reads it: (message or None, had NaN)."""
    depth, in_string, escaped = 0, False, False
    for c in line:
        if in_string:
            if escaped:
                escaped = False
            elif c == 0x5C:
                escaped = True
            elif c == 0x22:
                in_string = False
        elif c in b"{[":
            depth += 1
            if depth > MAX_NESTING:
                return None, False
        elif c in b"}]":
            depth -= 1
        elif c == 0x22:
            in_string = True
    constants = []
    try:
        message = json.loads(line.decode("utf-8"), parse_float=_finite,
                             parse_constant=lambda name: constants.append(name))
    except (ValueError, RecursionError):
        return None, False
    return (message if isinstance(message, dict) else None), bool(constants)


class PluginProcess:
    def __init__(self, manifest, program):
        env = {name.upper(): value for name, value in os.environ.items()}
        env.update({"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})
        for name, value in manifest["env"].items():
            env[name.upper()] = value
        flags = 0
        if os.name == "nt":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        self.process = subprocess.Popen(
            command_line(program, manifest["command"]), executable=program, cwd=manifest["folder"],
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0, creationflags=flags)
        self.close_job = _kill_on_close_job(self.process)
        self.replies = queue.Queue()
        self.junk = []         # output lines that are not messages
        self.ignored = 0       # notifications and the like
        self.had_nan = False
        self.fault = None      # an over-long line: the host ends the process
        self.errors = bytearray()
        self.next_id = 0
        self.threads = [threading.Thread(target=self._read, daemon=True),
                        threading.Thread(target=self._read_errors, daemon=True)]
        for thread in self.threads:
            thread.start()

    def _read(self):
        pending, first = bytearray(), True
        while True:
            chunk = self.process.stdout.read(16 * 1024)
            if not chunk:
                break
            pending += chunk
            while True:
                end = pending.find(b"\n")
                if end < 0:
                    break
                line = bytes(pending[:end])
                del pending[:end + 1]
                if line.endswith(b"\r"):
                    line = line[:-1]
                if len(line) > MAX_LINE:
                    self.fault = "an output line over 1 MB"
                    return
                if first and line.startswith(b"\xef\xbb\xbf"):
                    line = line[3:]
                first = False
                if line:
                    self._message(line)
            if len(pending) > MAX_LINE + 1:
                self.fault = "an output line over 1 MB"
                return
        self.replies.put(None)

    def _message(self, line):
        message, had_nan = parse_line(line)
        self.had_nan = self.had_nan or had_nan
        if message is None:
            self.junk.append(line[:120])
        elif "method" in message or type(message.get("id")) is not int:
            self.ignored += 1
        else:
            self.replies.put(message)

    def _read_errors(self):
        while True:
            chunk = self.process.stderr.read(4096)
            if not chunk:
                return
            self.errors += chunk
            del self.errors[:-65536]

    def send(self, method, params=None, notify=False):
        message = {"jsonrpc": "2.0", "method": method}
        if not notify:
            self.next_id += 1
            message["id"] = self.next_id
        if params is not None:
            message["params"] = params
        data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            self.process.stdin.write(data + b"\n")
        except OSError:
            pass  # it has exited: seen while waiting for the answer
        return message.get("id")

    def wait(self, ids, timeout):
        """The replies to `ids` as {id: message}; RuntimeError when they do not all come."""
        wanted, out = set(ids), {}
        deadline = time.monotonic() + timeout
        while wanted:
            if self.fault:
                raise RuntimeError(self.fault)
            if time.monotonic() > deadline:
                raise RuntimeError("no answer within %g s (the host would end it)" % timeout)
            try:
                message = self.replies.get(timeout=0.05)
            except queue.Empty:
                if self.process.poll() is None or not self.replies.empty():
                    continue
                message = None
            if message is None:
                try:
                    code = self.process.wait(2)
                except subprocess.TimeoutExpired:
                    raise RuntimeError("the program closed its output")
                raise RuntimeError("the program exited (code %d)" % code)
            if message["id"] in wanted:  # a stale or unknown id is ignored
                wanted.remove(message["id"])
                out[message["id"]] = message
                deadline = time.monotonic() + timeout
        return out

    def call(self, method, params, timeout):
        started = time.perf_counter()
        request = self.send(method, params)
        reply = self.wait([request], timeout)[request]
        return reply, (time.perf_counter() - started) * 1000.0

    def initialize(self, capabilities, timeout):
        reply, ms = self.call("initialize", {
            "protocol": PROTOCOL, "client": {"name": "zhiyi", "version": "check"},
            "capabilities": capabilities}, timeout)
        result = reply.get("result")
        if not isinstance(result, dict) or result.get("protocol") != PROTOCOL:
            raise RuntimeError('"initialize" was not answered with {"protocol": 0}: %s'
                               % json.dumps(reply, ensure_ascii=False)[:200])
        return ms

    def stop(self):
        """shutdown, end of input, then ended after 2 s. Returns what was wrong, if anything."""
        if self.process.poll() is None:
            self.send("shutdown", notify=True)
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            code = self.process.wait(STOP_GRACE)
            left = "exit code %d" % code if code else None
        except subprocess.TimeoutExpired:
            left = "still running %g s after \"shutdown\": the host ends it" % STOP_GRACE
        if self.close_job:
            self.close_job()
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        for thread in self.threads:
            thread.join(1.0)
        return left

    def log_tail(self, lines=15):
        text = self.errors.decode("utf-8", "replace").rstrip()
        return text.splitlines()[-lines:]


# --- answers, as server/src/plugin_host.cc and engine/src/plugin_rank.cc use them -------------

def last_chars(text, count):
    return text[-count:] if count > 0 else ""


def word_problem(word):
    if not isinstance(word, str):
        return "not a string"
    if not word or all(c in " 　" for c in word):
        return "blank"
    if _utf16_units(word) > MAX_WORD_UNITS:
        return "over 32 UTF-16 units"
    if any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or c in "  " for c in word):
        return "has a control character"
    return None


def read_words(result, count):
    """(words the host shows, or None if the answer is unusable; [(dropped item, why)])."""
    if not isinstance(result, dict) or not isinstance(result.get("words"), list):
        return None, []
    words, dropped = [], []
    for item in result["words"]:
        if len(words) >= count:
            break
        text = item
        if isinstance(item, dict):
            if "text" not in item:
                dropped.append((item, 'no "text"'))
                continue
            text = item["text"]
            if "p" in item:
                p = item["p"]
                if type(p) not in (int, float) or not p >= MIN_PROBABILITY:
                    dropped.append((text, "p is not a number of at least %g" % MIN_PROBABILITY))
                    continue
        problem = word_problem(text)
        if problem is None and text in words:
            problem = "repeated"
        if problem:
            dropped.append((text, problem))
        else:
            words.append(text)
    return words, dropped


def read_scores(result, size):
    """(scores or None, why the answer is unusable). A null result is a plain "no opinion"."""
    if result is None:
        return None, None
    scores = result.get("scores") if isinstance(result, dict) else None
    if not isinstance(scores, list):
        return None, 'no "scores" list'
    if len(scores) != size:
        return None, "%d scores for %d candidates" % (len(scores), size)
    if any(score is not None and type(score) not in (int, float) for score in scores):
        return None, "a score is neither a number nor null"
    return scores, None


def pick(scores, combine):
    """The candidate that goes first, as the engine picks it without built-in scores."""
    values = {i: float(score) for i, score in enumerate(scores) if score is not None}
    if not values:
        return None
    if combine == "add":
        highest = max(values.values())
        total = math.log(sum(math.exp(v - highest) for v in values.values()))
        values = {i: -math.log(i + 1) + (v - highest) - total for i, v in values.items()}
    best = None
    for i in sorted(values):
        if best is None or values[i] > values[best]:
            best = i
    return best


def rank_params(case, context_chars):
    candidates = [item if isinstance(item, dict) else {"text": item, "kind": "word"}
                  for item in case["candidates"]]
    return {"scheme": case.get("scheme", "pinyin"), "input": case.get("input", ""),
            "pinyin": case.get("pinyin", ""), "candidates": candidates,
            "context": last_chars(case.get("context", ""), context_chars)}


# --- check ---------------------------------------------------------------------------------

def next_cases():
    return [
        ("Chinese", {"lang": "zh", "count": 5, "context": "今天天气"}),
        ("English", {"lang": "en", "count": 5, "context": "Thank you for "}),
        ("no context", {"lang": "zh", "count": 5, "context": ""}),
        ("line breaks, quotes, emoji", {"lang": "zh", "count": 5,
                                        "context": "第一行\n“引号” \\ {\"a\"} \U0001F600\U00020000\n"}),
        ("one word wanted", {"lang": "zh", "count": 1, "context": "我们一起去"}),
        ("256 characters", {"lang": "zh", "count": 10, "context": "好的，" * 85 + "好"}),
    ]


def rank_cases():
    ten = ["你好", "拟好", "你还", "年后", "男孩", "那好", "能耗", "内涵", "南海", "农户"]
    return [
        ("homophones", {"input": "gongshi", "pinyin": "gong'shi", "context": "这道题要用",
                        "candidates": ["公司", "公式", "攻势"]}),
        ("no context", {"input": "shiyan", "pinyin": "shi'yan", "context": "",
                        "candidates": ["实验", "誓言"]}),
        ("a composed sentence", {"input": "womenzoulema", "pinyin": "wo'men'zou'le'ma",
                                 "context": "", "candidates": [
                                     {"text": "我们走了吗", "kind": "sentence"},
                                     {"text": "我们", "kind": "word"}]}),
        ("initials, ten candidates", {"input": "nh", "pinyin": "ni'hao", "context": "他说：",
                                      "candidates": ten}),
        ("Wubi (no pinyin)", {"scheme": "wubi", "input": "wqvb", "pinyin": "", "context": "",
                              "candidates": ["你好", "你妇"]}),
        ("line breaks and emoji", {"input": "haode", "pinyin": "hao'de",
                                   "context": "行一\r\n行二 \U0001F600\r\n",
                                   "candidates": ["好的", "好得"]}),
    ]


def show_error(report, name, error):
    code = error.get("code") if isinstance(error, dict) else None
    if code == METHOD_NOT_FOUND:
        report.error('%s: "method not found": the host stops asking until "Reload"' % name)
    else:
        report.error("%s: the plugin answered with error %s (see its log below)" % (name, code))


def show_next(report, name, params, reply, ms):
    if reply.get("error") is not None:
        return show_error(report, "next, " + name, reply["error"])
    result = reply.get("result")
    if result is None:
        return report.ok("next, %s: no opinion (built-in words)  %.0f ms" % (name, ms))
    words, dropped = read_words(result, params["count"])
    if words is None:
        return report.error('next, %s: the result is not {"words": [...]}: treated as no opinion'
                            % name)
    report.ok("next, %s: %s  %.0f ms" % (name, " | ".join(words) or "(no words shown)", ms))
    for item, why in dropped:
        report.warn("next, %s: %r is dropped: %s" % (name, item, why))
    if len(result["words"]) > params["count"]:
        report.note("next, %s: only the first %d usable words are shown" % (name, params["count"]))


def show_rank(report, name, params, reply, ms, combine):
    if reply.get("error") is not None:
        return show_error(report, "rank, " + name, reply["error"])
    size = len(params["candidates"])
    scores, problem = read_scores(reply.get("result"), size)
    if problem:
        return report.error("rank, %s: %s: treated as no opinion" % (name, problem))
    best = None if scores is None else pick(scores, combine)
    if best is None:
        return report.ok("rank, %s: no opinion (built-in order)  %.0f ms" % (name, ms))
    report.ok("rank, %s: first place: %s  %.0f ms" % (name, params["candidates"][best]["text"], ms))
    missing = sum(score is None for score in scores)
    if missing:
        report.note("rank, %s: %d of %d candidates have no score and cannot go first"
                    % (name, missing, size))


def show_log(plugin, wanted):
    tail = plugin.log_tail()
    if wanted and tail:
        print("--- standard error (the host writes it to plugin.log) ---")
        for line in tail:
            print("  " + line)


def check(args):
    report = Report()
    print("checking " + os.path.abspath(args.plugin))
    manifest, program = check_manifest(args.plugin, args.program, report)
    if manifest is None or args.manifest_only:
        return report.status(args.strict)
    capabilities = manifest["capabilities"]
    try:
        plugin = PluginProcess(manifest, program)
    except OSError as error:
        report.error("cannot start the program: %s" % error)
        return report.status(args.strict)
    failed = False  # it crashed or hung: how it leaves says nothing more
    try:
        ms = plugin.initialize(capabilities, args.start_timeout)
        report.ok("initialize  %.0f ms" % ms)
        if "next" in capabilities:
            for name, params in next_cases():
                reply, ms = plugin.call("next", params, args.timeout)
                show_next(report, name, params, reply, ms)
        if "rank" in capabilities:
            for name, case in rank_cases():
                params = rank_params(case, args.context_chars)
                reply, ms = plugin.call("rank", params, args.timeout)
                show_rank(report, name, params, reply, ms, manifest["combine"])
        if len(capabilities) == 2:
            # The host may send one of each before either is answered.
            ids = [plugin.send("next", next_cases()[0][1]),
                   plugin.send("rank", rank_params(rank_cases()[0][1], args.context_chars))]
            plugin.wait(ids, args.timeout)
            report.ok("next and rank sent together: both answered")
    except RuntimeError as error:
        report.error(str(error))
        failed = True
    left = plugin.stop()
    if not failed:
        if left:
            report.warn("after \"shutdown\": " + left)
        else:
            report.ok("shutdown: left on its own")
    if plugin.junk:
        report.error("%d line(s) on standard output are not messages (log to standard error), "
                     "e.g. %r" % (len(plugin.junk), plugin.junk[0]))
    if plugin.had_nan:
        report.warn("NaN or Infinity in an answer: the host reads it as null")
    if plugin.ignored:
        report.note("%d message(s) the host ignores (notifications, ids that are not integers)"
                    % plugin.ignored)
    show_log(plugin, report.errors or args.verbose)
    return report.status(args.strict)


# --- bench ---------------------------------------------------------------------------------

def percentile(values, share):
    ordered = sorted(values)
    return ordered[max(math.ceil(share * len(ordered)), 1) - 1] if ordered else 0.0


def load_cases(path):
    cases = []
    with open(path, encoding="utf-8-sig") as file:
        for number, line in enumerate(file, 1):
            if not line.strip():
                continue
            case = json.loads(line)
            if case.get("method") == "rank":
                ok = bool(case.get("candidates")) and isinstance(case.get("answer"), str)
            else:
                ok = case.get("method") == "next" and bool(case.get("answers"))
            if not ok:
                raise ValueError("%s, line %d: not a rank or next case" % (path, number))
            cases.append(case)
    return cases


def bench(args):
    report = Report()
    manifest, program = check_manifest(args.plugin, args.program, report)
    if manifest is None:
        return report.status(False)
    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError) as error:
        report.error(str(error))
        return report.status(False)
    cases = [case for case in cases if case["method"] in manifest["capabilities"]]
    try:
        plugin = PluginProcess(manifest, program)
    except OSError as error:
        report.error("cannot start the program: %s" % error)
        return report.status(False)
    times = {"next": [], "rank": []}
    silent = {"next": 0, "rank": 0}
    first_hits = {"next": 0, "rank": 0}
    page_hits, listed_hits = 0, 0
    started = None
    try:
        started = plugin.initialize(manifest["capabilities"], args.start_timeout)
        for case in cases:
            method = case["method"]
            if method == "rank":
                params = rank_params(case, args.context_chars)
            else:
                params = {"lang": case.get("lang", "zh"), "count": 5,
                          "context": last_chars(case.get("context", ""), args.context_chars)}
            reply, ms = plugin.call(method, params, args.timeout)
            times[method].append(ms)
            if reply.get("error") is not None:
                report.warn("%s: error %s" % (method, reply["error"]))
            result = None if reply.get("error") is not None else reply.get("result")
            if method == "rank":
                texts = [candidate["text"] for candidate in params["candidates"]]
                scores = read_scores(result, len(texts))[0]
                best = None if scores is None else pick(scores, manifest["combine"])
                silent[method] += best is None
                shown = texts[best or 0]
                first_hits[method] += shown == case["answer"]
                listed_hits += texts[0] == case["answer"]
                if args.verbose and shown != case["answer"]:
                    print("  miss  %s [%s] -> %s, wanted %s" % (
                        params["context"], params["input"], shown, case["answer"]))
            else:
                words = None if result is None else read_words(result, params["count"])[0]
                if words is None:
                    silent[method] += 1
                    continue
                first_hits[method] += bool(words) and words[0] in case["answers"]
                page_hits += any(word in case["answers"] for word in words)
                if args.verbose:
                    print("  next  %s -> %s" % (params["context"], " | ".join(words)))
    except RuntimeError as error:
        report.error(str(error))
    plugin.stop()
    if started is not None:
        print("start %.0f ms; context cut to %d characters; cases: %s" % (
            started, args.context_chars, os.path.basename(args.cases)))
    for method in ("rank", "next"):
        count = len(times[method])
        if not count:
            continue
        print("%s: %d cases, no opinion on %d; time p50 %.1f ms, p95 %.1f ms, max %.1f ms" % (
            method, count, silent[method], percentile(times[method], 0.5),
            percentile(times[method], 0.95), max(times[method])))
        if method == "rank":
            print("  top-1 %.1f%% (the order as listed: %.1f%%; the built-in model is not run here)"
                  % (100.0 * first_hits[method] / count, 100.0 * listed_hits / count))
        else:
            print("  a listed answer first %.1f%%, among 5 words %.1f%%"
                  % (100.0 * first_hits[method] / count, 100.0 * page_hits / count))
    show_log(plugin, report.errors or args.verbose)
    return report.status(False)


def main(argv=None):
    # Agents read this output through a pipe: UTF-8 there too, not the console code page.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace", line_buffering=True)
    parser = argparse.ArgumentParser(
        description="Check or time a Zhiyi IME model plugin. This runs the plugin's program.")
    commands = parser.add_subparsers(dest="command")
    for name, text in (("check", "validate, start, send test requests, stop"),
                       ("bench", "latency and top-1 on a small test file")):
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("plugin", help="the plugin's folder (its name is the id)")
        sub.add_argument("--program", help="run this .exe instead of the one command[0] names")
        sub.add_argument("--context-chars", type=int, default=32,
                         help="context sent with the requests, as set in Settings (default 32)")
        sub.add_argument("--timeout", type=float, default=CALL_TIMEOUT,
                         help="seconds to wait for an answer (default 60, as the host)")
        sub.add_argument("--start-timeout", type=float, default=START_TIMEOUT,
                         help="seconds to wait for initialize (default 120, as the host)")
        sub.add_argument("--verbose", action="store_true", help="also show standard error")
        if name == "check":
            sub.add_argument("--manifest-only", action="store_true",
                             help="validate plugin.json and find the program; run nothing")
            sub.add_argument("--strict", action="store_true", help="warnings give exit status 1")
        else:
            sub.add_argument("--cases", default=os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "bench_cases.jsonl"),
                help="a .jsonl file of cases (default: bench_cases.jsonl beside this tool)")
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    return check(args) if args.command == "check" else bench(args)


if __name__ == "__main__":
    sys.exit(main())
