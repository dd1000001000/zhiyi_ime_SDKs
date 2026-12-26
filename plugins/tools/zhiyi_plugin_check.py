#!/usr/bin/env python3
# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Checks a Zhiyi IME model plugin the way the input method's service runs it.

    python zhiyi_plugin_check.py check <plugin folder>   manifest, start, requests, shutdown
    python zhiyi_plugin_check.py bench <plugin folder>   speed and top-1 on bench_cases.jsonl

Both RUN the plugin's program, with your account's rights: only check code you trust. Nothing in
Zhiyi's settings or folders is read or changed. Standard library only, Python 3.8 or newer.
On macOS (that version of Zhiyi is not released) type python3; "command_macos" replaces "command" there.

Zhiyi's consent covers every file in the plugin's folder: "check" fails when the plugin changed
anything there while it ran (it would need consent again). The plugin gets a temporary data folder
("data_dir" in initialize, as the host gives %LOCALAPPDATA%/zhiyi/plugin-data/<id>), removed at the end.
A plugin that needs a file there (a key, say) gets your own folder with --data-dir, which is kept.

Exit status: 0 fine (warnings allowed), 1 warnings with --strict, 2 errors.
"""
import argparse
import atexit
import base64
import json
import math
import os
import queue
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import wave

PROTOCOL = 0
MAX_MANIFEST = 64 * 1024
MAX_LINE = 1024 * 1024
MAX_NESTING = 64
MAX_WORD_UNITS = 32          # UTF-16
MAX_SENTENCES = 16           # the host reads this many of a compose answer's "sentences"
MAX_SENTENCE_CHARS = 64      # a written sentence is 1..64 characters
MIN_PROBABILITY = 0.001      # laya.next_min_probability's default
START_TIMEOUT = 120.0
CALL_TIMEOUT = 60.0
STOP_GRACE = 2.0
MOST_SHOWN_COMMAND = 2000    # command and environment the consent dialog can show whole
METHOD_NOT_FOUND = -32601
NAME_SURROGATE_TAG = 0x20000000   # IsReparseTagNameSurrogate: a junction, symbolic link or mount point
# 联想, 选词, 组句, 翻译 (glosses in learning mode), 语音 (speech recognition, mode "final" or "stream");
# the advanced model's 混输, 改错 and 自动记忆
ADVANCED = ("convert", "correct", "remember")  # Zhiyi 1.9.4 or newer
CAPABILITIES = ("next", "rank", "compose", "translate", "voice") + ADVANCED
CAPABILITIES_ERROR = ('"capabilities" must list "next", "rank", "compose", "translate", "voice", "convert", "correct" '
                      'and/or "remember" (a newer Zhiyi may be needed)')
VOICE_MODES = ("final", "stream")
TRANSLATE_SOURCES = ("zh", "en")
TRANSLATE_TARGETS = ("en", "ja", "ko", "fr", "de", "es", "ru", "zh")
# Settings > Models: each row's Context number (code points before the caret), 0-1024. A plugin gets
# exactly that many (engine/include/cxxime/config.h, ContextConfig).
MAX_CONTEXT_CHARS = 1024
CONTEXT_DEFAULTS = {"rank": 128, "compose": 128, "next": 256, "translate": 32}
MAX_TRANSLATE_ITEMS = 100    # a translate page
MAX_POS_TAGS = 8             # read of a gloss's "pos"
MAX_ALTERNATIVES = 2         # read of a translation's "alternatives"
MAX_SENSE_BYTES = 96         # a gloss is cut to this many bytes
MIN_TRANSLATE_TIMEOUT = 1.0  # the host never gives a translate request less
CANCEL_GRACE = 10.0          # a cancelled request must still be answered within this long
MAX_NOTIFICATION = 16 * 1024  # a voice.partial / voice.progress line over this is dropped
MAX_VOICE_TEXT = 2047        # bytes of a recognised text or partial the host keeps
VOICE_BUDGET_MAX = 180.0     # seconds: the longest final answer the host waits for
SAMPLE_RATE = 16000
STREAM_PACKET = 3 * 512      # samples of one voice.audio packet
OWN_MODEL_TIMEOUT = 30.0     # playground.uni.own_model.timeout_ms: convert, correct and remember
MAX_CONVERT_CHARS = 1024     # of an answer
MAX_CORRECT_CHARS = 2048
MAX_EDITS = 16               # read of a remember answer
NOTE_CHARS = (4, 256)
SERVICE_ERRORS = {-32020: "the key is missing or wrong", -32021: "the service cannot be reached",
                  -32022: "the service has no such model", -32023: "out of credit, or too many requests"}
NO_SPEECH = -32010
MODE_MISMATCH = -32012
CANCELLED = -32800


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


def _command_member(data, key):
    command = data.get(key)
    if not isinstance(command, list) or not command or len(command) > 64:
        raise ManifestError('"%s" must be a list of strings' % key)
    for part in command:
        if not isinstance(part, str):
            raise ManifestError('"%s" must be a list of strings' % key)
        if _utf8_length(part) > 4096 or "\0" in part:
            raise ManifestError('a part of "%s" is too long' % key)
    if not command[0]:
        raise ManifestError('"%s" names no program' % key)
    return command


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
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\0" in raw[:4]:
        raise ManifestError("plugin.json is not UTF-8 text (it looks like UTF-16): save it as UTF-8")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ManifestError("plugin.json is not valid UTF-8 text (a legacy code page such as GBK?): "
                            "save it as UTF-8")
    try:
        data = json.loads(text, parse_constant=_no_constant, parse_float=_finite)
    except (ValueError, RecursionError) as error:
        raise ManifestError("plugin.json is not a JSON object (%s)" % error)
    if not isinstance(data, dict):
        raise ManifestError("plugin.json is not a JSON object (it must be JSON saved as UTF-8)")

    protocol = data.get("protocol")
    if type(protocol) is not int or protocol != PROTOCOL:
        raise ManifestError('"protocol" must be 0')
    manifest = {"id": plugin_id, "folder": folder, "data": data}
    manifest["name"] = _text_member(data, "name", 256, True)
    manifest["version"] = _text_member(data, "version", 64, True)
    _text_member(data, "description", 2048, False)

    command = _command_member(data, "command")
    # macOS only: replaces "command" there; Windows ignores the key.
    if sys.platform == "darwin" and "command_macos" in data:
        command = _command_member(data, "command_macos")
    manifest["command"] = command

    capabilities = data.get("capabilities")
    if (not isinstance(capabilities, list) or any(not isinstance(item, str) for item in capabilities)
            or not any(item in CAPABILITIES for item in capabilities)):
        raise ManifestError(CAPABILITIES_ERROR)
    manifest["unknown"] = [name for name in capabilities if name not in CAPABILITIES]
    # What this tool starts the plugin with and asks (the host grants what the user chose of these).
    manifest["capabilities"] = [name for name in CAPABILITIES if name in capabilities]
    manifest["declared"] = list(manifest["capabilities"])
    if "voice" in capabilities:
        manifest["voice"] = _voice_options(data)
    if "translate" in capabilities:
        manifest["translate"] = _translate_options(data)

    combine = _text_member(data, "combine", 16, False, "replace")
    if combine not in ("replace", "add"):
        raise ManifestError('"combine" must be "replace" or "add"')
    manifest["combine"] = combine  # "add" is read but treated as "replace" since v2

    cloud = data.get("cloud", False)
    if type(cloud) is not bool:
        raise ManifestError('"cloud" must be true or false')
    manifest["cloud"] = cloud

    generate = data.get("generate", False)
    if type(generate) is not bool:
        raise ManifestError('"generate" must be true or false')
    manifest["generate"] = generate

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
    # The consent dialog shows the command and the environment whole; what it cannot show cannot be
    # confirmed, so the host refuses such a manifest when it reads it (plugin_manifest.cc).
    shown = shown_units(command, env)
    if shown > MOST_SHOWN_COMMAND:
        raise ManifestError("the command and environment are too long to show whole (%d characters, "
                            "%d at most)" % (shown, MOST_SHOWN_COMMAND))
    return manifest


def _bool_option(options, scope, name, default):
    value = options.get(name, default)
    if type(value) is not bool:
        raise ManifestError('"%s.%s" must be true or false' % (scope, name))
    return value


def _whole_option(options, scope, name, least, most, default):
    value = options.get(name, default)
    if type(value) is not int or not least <= value <= most:
        raise ManifestError('"%s.%s" must be a whole number from %d to %d' % (scope, name, least, most))
    return value


def _codes_option(options, name, allowed, message, default):
    value = options.get(name, default)
    if (not isinstance(value, list) or not value or len(value) > 32
            or any(not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", code)
                   or (allowed and code not in allowed) for code in value)):
        raise ManifestError(message)
    return list(value)


def _voice_options(data):
    """plugin.json's "voice" object, as plugin_manifest.cc reads it (F3 design, section 3)."""
    options = data.get("voice")
    if not isinstance(options, dict):
        raise ManifestError('"voice" must be an object with "mode" ("final" or "stream")')
    mode = options.get("mode")
    if not isinstance(mode, str) or mode not in VOICE_MODES:
        raise ManifestError('"voice.mode" must be "final" or "stream"')
    stream = mode == "stream"
    out = {"mode": mode}
    out["languages"] = _codes_option(options, "languages", (),
                                     '"voice.languages" must be a list of language codes',
                                     ["auto", "zh", "en", "yue"])
    for name, default in (("itn", False), ("hotwords", False), ("punctuated", True), ("cloud", False)):
        out[name] = _bool_option(options, "voice", name, default)
    out["max_seconds"] = _whole_option(options, "voice", "max_seconds", 5, 300, 300)
    out["timeout_ms"] = _whole_option(options, "voice", "timeout_ms", 2000, 60000,
                                      10000 if stream else 15000)
    out["load_timeout_ms"] = _whole_option(options, "voice", "load_timeout_ms", 5000, 120000, 30000)
    rtf = options.get("rtf", 0.5 if stream else 1.0)
    if type(rtf) not in (int, float) or not 0 <= rtf <= 3:
        raise ManifestError('"voice.rtf" must be a number from 0 to 3')
    out["rtf"] = float(rtf)
    return out


def _translate_options(data):
    """plugin.json's "translate" object (optional)."""
    options = data.get("translate", {})
    if not isinstance(options, dict):
        raise ManifestError('"translate" must be an object')
    out = {
        "sources": _codes_option(options, "sources", TRANSLATE_SOURCES,
                                 '"translate.sources" must list "zh" and/or "en"', list(TRANSLATE_SOURCES)),
        "targets": _codes_option(options, "targets", TRANSLATE_TARGETS,
                                 '"translate.targets" must list codes of en, ja, ko, fr, de, es, ru, zh',
                                 list(TRANSLATE_TARGETS)),
    }
    for name in ("pos", "alternatives", "cloud"):
        out[name] = _bool_option(options, "translate", name, False)
    out["timeout_ms"] = _whole_option(options, "translate", "timeout_ms", 1000, 30000, 10000)
    return out


def _is_absolute(path):
    return (len(path) >= 3 and path[1] == ":" and path[2] in "\\/") or path.startswith("\\\\")


def _is_file(path):
    # lexists: a Microsoft Store "python" is an alias that os.stat cannot follow.
    return os.path.lexists(path) and not os.path.isdir(path)


def _resolve_posix(manifest):
    """macOS / Linux: an absolute path, a path from the plugin's folder, or a name on PATH. No shell,
    and no script started through its "#!" line: name the interpreter. The Mac version of Zhiyi is
    not released, so its search folders may differ from this PATH."""
    first = manifest["command"][0]
    if os.path.isabs(first):
        candidates = [first]
    elif "/" in first:
        candidates = [os.path.join(manifest["folder"], first)]
    else:
        candidates = [os.path.join(entry, first)
                      for entry in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(entry)]
    for found in candidates:
        if os.path.isfile(found) and os.access(found, os.X_OK):
            with open(found, "rb") as file:
                if file.read(2) == b"#!":
                    raise ManifestError("scripts cannot be started directly: name the interpreter (%s "
                                        "starts with #!)" % found)
            return os.path.abspath(found)
    raise ManifestError("program not found: " + first)


def resolve_command(manifest):
    """The program command[0] names, found as Settings finds it when the user confirms."""
    if os.name != "nt":
        return _resolve_posix(manifest)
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


def shown_units(command, env, program=None):
    """What the consent dialog shows for the command and environment, in UTF-16 units. The host
    counts command[0] as the program when it reads the manifest (`program` is None); the dialog
    shows the resolved program."""
    line = command_line(command[0] if program is None else program, command)
    return _utf16_units(line) + sum(6 + _utf16_units(name) + _utf16_units(value)
                                    for name, value in env.items())


def check_manifest(folder, program_override, report):
    """Loads and reports; returns (manifest, program) or (None, None)."""
    try:
        manifest = load_manifest(folder)
    except ManifestError as error:
        report.error("plugin.json: %s" % error)
        return None, None
    report.ok("plugin.json: %s %s, %s%s" % (
        manifest["name"], manifest["version"], " + ".join(manifest["declared"]),
        ", generate" if manifest["generate"] else ""))
    data = manifest["data"]
    if manifest["unknown"]:
        report.warn("capabilities: %s: names this version does not know are left out; Zhiyi 1.9.3 and older "
                    "refuse the whole plugin" % ", ".join(manifest["unknown"]))
    if any(name in manifest["capabilities"] for name in ADVANCED):
        report.note("convert, correct and remember need Zhiyi 1.9.4 or newer; older versions refuse the "
                    "whole plugin")
    if manifest["cloud"]:
        report.note("cloud: the consent dialog says that what is typed goes to the network")
    if "voice" in manifest:
        voice = manifest["voice"]
        report.note('voice: mode "%s" (%s); answer within min(180 s, %d ms + %.2f x the audio\'s '
                    'length), recordings up to %d s' % (
                        voice["mode"], "one voice.recognize with the whole recording"
                        if voice["mode"] == "final" else "voice.begin / audio / partial / end",
                        voice["timeout_ms"], voice["rtf"], voice["max_seconds"]))
        if isinstance(data.get("voice"), dict) and "streaming" in data["voice"]:
            report.warn('voice: "streaming" is not read: "mode" ("final" or "stream") decides')
    if "translate" in manifest:
        translate = manifest["translate"]
        report.note("translate: %s -> %s; pages of up to %d items, each due %d ms after it is sent%s. "
                    "Settings also offers targets whose language pack is installed and the host does not "
                    "filter by these lists: answer null for a pair you do not handle" % (
                        "/".join(translate["sources"]), "/".join(translate["targets"]), MAX_TRANSLATE_ITEMS,
                        max(translate["timeout_ms"], MIN_TRANSLATE_TIMEOUT * 1000),
                        "; cloud" if translate["cloud"] else ""))
    for name in ("translate", "voice"):
        if name not in manifest["capabilities"] and name in data:
            report.warn('"%s" is ignored: "%s" is not in "capabilities"' % (name, name))
    if manifest["combine"] == "add":
        report.warn('combine: "add" is treated as "replace" since v2 (the built-in model does not '
                    'run for a scenario a plugin serves, so there are no built-in scores to add); '
                    'remove it or write "replace"')
    if manifest["generate"] and "compose" not in manifest["capabilities"]:
        report.warn('"generate" only matters for "compose", which is not in "capabilities"')
    known = {"protocol", "name", "version", "description", "command", "capabilities", "combine",
             "generate", "env", "$schema", "voice", "translate", "command_macos", "cloud"}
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
    shown = shown_units(manifest["command"], manifest["env"], program)
    if shown > MOST_SHOWN_COMMAND:
        report.error("the command and environment are too long to show whole (%d characters, "
                     "%d at most): Settings will not let the user confirm it"
                     % (shown, MOST_SHOWN_COMMAND))
    return manifest, program


# --- the process, as server/src/plugin_process.cc runs it ------------------------------------

def _kill_on_close_job(process):
    """Ends the plugin and what it started when called: a job (Windows), else its process group,
    which is also ended when this tool exits some other way (Ctrl-C, SIGTERM, SIGHUP)."""
    if os.name != "nt":
        def end_group():
            atexit.unregister(end_group)
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass  # nothing of the group is left
        atexit.register(end_group)
        return end_group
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


def _has_surrogate(value):
    """A lone surrogate in a decoded JSON value: Python's json keeps a lone surrogate escape as it is."""
    if isinstance(value, str):
        return any(0xD800 <= ord(c) <= 0xDFFF for c in value)
    if isinstance(value, dict):
        return any(_has_surrogate(k) or _has_surrogate(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_has_surrogate(v) for v in value)
    return False


def parse_line(line, errors="strict"):
    """A line of the plugin's output as the host reads it: (message or None, had NaN).
    errors="replace": an invalid byte reads as U+FFFD (to learn which request a line that is not valid
    UTF-8 answers)."""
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

    def number(text):
        # As the host (plugin_host.cc, number_overflows): out of a double's range is null, that one
        # value only; the rest of the answer counts.
        value = float(text)
        if math.isinf(value):
            constants.append(text)
            return None
        return value

    def whole(text):
        if len(text) > 308 and math.isinf(float(text)):
            constants.append(text)
            return None
        return int(text)

    try:
        message = json.loads(line.decode("utf-8", errors), parse_float=number, parse_int=whole,
                             parse_constant=lambda name: constants.append(name))
    except (ValueError, RecursionError):
        return None, False
    return (message if isinstance(message, dict) else None), bool(constants)


class PluginProcess:
    def __init__(self, manifest, program, data_dir=None):
        # Where it may write, as the host's <local data>\zhiyi\plugin-data\<id>; never its own folder.
        self.keep_data = data_dir is not None
        self.data_dir = os.path.abspath(data_dir) if self.keep_data else tempfile.mkdtemp(prefix="zhiyi-plugin-data-")
        # Names are one name in any case on Windows only.
        env_name = str.upper if os.name == "nt" else str
        env = {env_name(name): value for name, value in os.environ.items()}
        # As the host with a data folder: Python's bytecode cache goes there (written at the first start),
        # never into the plugin's folder; no PYTHONDONTWRITEBYTECODE (with the prefix set, Python would
        # then compile every module, the standard library's too, at every start).
        env.update({"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
                    "PYTHONPYCACHEPREFIX": os.path.join(self.data_dir, "pycache")})
        for name, value in manifest["env"].items():
            env[env_name(name)] = value
        flags = 0
        if os.name == "nt":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        # Windows takes one quoted line; elsewhere each part is an argument of its own, and the
        # plugin gets its own process group so that what it starts can be ended with it.
        arguments = (command_line(program, manifest["command"]) if os.name == "nt"
                     else [program] + manifest["command"][1:])
        self.process = subprocess.Popen(
            arguments, executable=program, cwd=manifest["folder"],
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0, creationflags=flags, start_new_session=os.name != "nt")
        self.close_job = _kill_on_close_job(self.process)
        self.replies = queue.Queue()
        self.junk = []         # output lines that are not messages
        self.ignored = 0       # messages the host ignores
        self.voice = "voice" in manifest["capabilities"]
        self.notifications = []  # (method, params, bytes) of voice.partial / voice.progress
        self.had_nan = False
        self.not_utf8 = 0      # answers that are not valid UTF-8 (an invalid byte, a lone surrogate)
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
        bad = message is not None and _has_surrogate(message)
        if message is None:
            # Not valid UTF-8? The host learns which request it answers, fails that answer at once
            # and sends the request again (at most twice). Here it counts as an error and is used.
            message, had_nan = parse_line(line, "replace")
            bad = message is not None
        self.had_nan = self.had_nan or had_nan
        if message is None:
            self.junk.append(line[:120])
        elif "method" in message:
            # Of a plugin's messages with a method the host takes only voice.partial and voice.progress
            # notifications of a plugin granted voice (plugin_host.cc, take_notification).
            if (self.voice and "id" not in message
                    and message.get("method") in ("voice.partial", "voice.progress")):
                params = message.get("params")
                self.notifications.append((message["method"], params if isinstance(params, dict) else {},
                                           len(line)))
            else:
                self.ignored += 1
        elif type(message.get("id")) is not int:
            self.ignored += 1
        else:
            if bad:
                self.not_utf8 += 1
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

    def initialize(self, manifest, timeout):
        reply, ms = self.call("initialize", initialize_params(manifest, self.data_dir), timeout)
        error = reply.get("error")
        if isinstance(error, dict) and error.get("code") == MODE_MISMATCH:
            raise RuntimeError('"initialize" was answered with error %d: the plugin is written for the other '
                               'voice mode than plugin.json\'s "voice.mode" ("%s"); the host cannot run it'
                               % (MODE_MISMATCH, manifest["voice"]["mode"]))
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
        if not self.keep_data:
            shutil.rmtree(self.data_dir, ignore_errors=True)
        return left

    def log_tail(self, lines=15):
        text = self.errors.decode("utf-8", "replace").rstrip()
        return text.splitlines()[-lines:]


def initialize_params(manifest, data_dir):
    """initialize's params as the host sends them (plugin_host.cc, start_plugin): the granted
    capabilities (never none), "features" with translate or voice, "voice_mode" with voice."""
    capabilities = list(manifest["capabilities"])
    if not capabilities:
        raise RuntimeError("plugin.json lists no capability to grant; the host would not start it")
    params = {"protocol": PROTOCOL, "client": {"name": "zhiyi", "version": "check"},
              "capabilities": capabilities, "data_dir": data_dir}
    if "translate" in capabilities or "voice" in capabilities:
        params["features"] = ["cancel", "voice.progress"]
    elif any(name in capabilities for name in ADVANCED):
        params["features"] = ["cancel"]
    if "voice" in capabilities:
        params["voice_mode"] = manifest["voice"]["mode"]
    return params


# --- answers, as server/src/plugin_host.cc and engine/src/plugin_rank.cc use them -------------

def last_chars(text, count):
    return text[-count:] if count > 0 else ""


def refused_char(c):
    """A character the host refuses in a word or a sentence (server/src/plugin_text.cc): C0 and C1
    controls, DEL, U+2028/2029 and the bidirectional controls."""
    o = ord(c)
    return (o < 0x20 or 0x7F <= o <= 0x9F or o in (0x2028, 0x2029, 0x061C, 0x200E, 0x200F)
            or 0x202A <= o <= 0x202E or 0x2066 <= o <= 0x2069)


def invisible_char(c):
    """A character that shows nothing: text made only of these is blank (plugin_text.cc)."""
    o = ord(c)
    return (o in (0x20, 0xA0, 0xAD, 0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180E, 0x202F, 0x205F,
                  0x3000, 0x3164, 0xFEFF, 0xFFA0)
            or 0x2000 <= o <= 0x200F or 0x2060 <= o <= 0x206F or 0xFE00 <= o <= 0xFE0F
            or 0xFFF9 <= o <= 0xFFFB or 0xE0000 <= o <= 0xE01EF)


def text_problem(text):
    """Why the host refuses `text` as a word or sentence by its characters, or None."""
    if any(refused_char(c) for c in text):
        return "has a control or bidirectional character"
    if all(invisible_char(c) for c in text):
        return "blank"
    return None


def word_problem(word):
    if not isinstance(word, str):
        return "not a string"
    if not word:
        return "blank"
    if _utf16_units(word) > MAX_WORD_UNITS:
        return "over 32 UTF-16 units"
    return text_problem(word)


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
            if item.get("p") is not None:  # "p": null is the same as no "p"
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


def pick(scores):
    """The candidate that goes first: the highest score, the earlier one on a tie; None when no
    candidate has a score. (The built-in model does not run for a scenario a plugin serves, so
    there is nothing to add to, whatever "combine" says.)"""
    best = None
    for i, score in enumerate(scores):
        if score is not None and (best is None or float(score) > float(scores[best])):
            best = i
    return best


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def sentence_problem(text, score):
    if not isinstance(text, str):
        return 'no string "text"'
    if not _number(score):
        return '"score" is not a finite number'
    if not 1 <= len(text) <= MAX_SENTENCE_CHARS:
        return "%d characters (1 to %d are taken)" % (len(text), MAX_SENTENCE_CHARS)
    return text_problem(text)


def read_sentences(items):
    """([(text, score)] the host keeps, [(dropped item, why)]): at most 16 are read."""
    if not isinstance(items, list):
        return [], [(items, '"sentences" is not a list')]
    sentences, dropped, seen = [], [], set()
    for item in items[:MAX_SENTENCES]:
        text = item.get("text") if isinstance(item, dict) else None
        score = item.get("score") if isinstance(item, dict) else None
        problem = "not an object" if not isinstance(item, dict) else sentence_problem(text, score)
        if problem is None and text in seen:
            problem = "repeated"
        if problem:
            dropped.append((text if isinstance(text, str) else item, problem))
        else:
            seen.add(text)
            sentences.append((text, float(score)))
    return sentences, dropped


class ComposeAnswer:
    """A compose answer as the host reads it."""

    def __init__(self):
        self.scores = None          # one per hint, or None (absent or unusable)
        self.scores_problem = None  # why "scores" is ignored
        self.sentences = []         # [(text, score)] written by the plugin
        self.dropped = []           # [(item, why)]
        self.unusable = None        # the whole result is not an object
        self.more_than_read = 0     # items of "sentences" beyond the 16 that are read


def read_compose(result, size):
    answer = ComposeAnswer()
    if result is None:
        return answer
    if not isinstance(result, dict):
        answer.unusable = "the result is neither null nor an object"
        return answer
    if "scores" in result:
        answer.scores, answer.scores_problem = read_scores(result, size)
    if "sentences" in result:
        answer.sentences, answer.dropped = read_sentences(result["sentences"])
        if isinstance(result["sentences"], list):
            answer.more_than_read = max(len(result["sentences"]) - MAX_SENTENCES, 0)
    return answer


def compose_first(answer, texts):
    """(text, written by the plugin) of the entry that goes first, or None for no opinion: hints
    and sentences are ordered by score together; on a tie a hint, then the plugin's order. A
    sentence equal to a hint is that hint (its score counts only when the hint has none)."""
    scored = []
    hints = {}
    for i, text in enumerate(texts):
        score = answer.scores[i] if answer.scores else None
        hints.setdefault(text, i)
        scored.append([score, text, False])
    for text, score in answer.sentences:
        if text in hints:
            entry = scored[hints[text]]
            if entry[0] is None:
                entry[0] = score
        else:
            scored.append([score, text, True])
    best = None
    for entry in scored:
        if entry[0] is not None and (best is None or entry[0] > best[0]):
            best = entry
    return None if best is None else (best[1], best[2])


def rank_params(case, context_chars, kind="word"):
    """The params of a rank request (kind "word") or a compose request (kind "sentence"). English
    word completion (scheme "english") has no "pinyin" member: exactly
    {"scheme", "input", "context", "candidates"}. The context is cut to the role's number
    (`context_chars`; a case may set its own "context_chars")."""
    candidates = [item if isinstance(item, dict) else {"text": item, "kind": kind}
                  for item in case["candidates"]]
    context = last_chars(case.get("context", ""), case.get("context_chars", context_chars))
    params = {"scheme": case.get("scheme", "pinyin"), "input": case.get("input", ""),
              "candidates": candidates, "context": context}
    if params["scheme"] != "english":
        params["pinyin"] = case.get("pinyin", "")
    if "after" in case:  # only when asked for the advanced model
        params["after"] = case["after"]
    return params


def english_order(scores):
    """The order the host puts English completions in: every candidate with a score in front,
    best first (a tie keeps the listed order), the others behind them in their listed order.
    [] when no candidate has a score (no opinion: the word-frequency order stays)."""
    scored = [i for i, score in enumerate(scores) if score is not None]
    if not scored:
        return []
    scored.sort(key=lambda i: -float(scores[i]))  # sort is stable
    return scored + [i for i, score in enumerate(scores) if score is None]


# --- check ---------------------------------------------------------------------------------

def longest_context():
    """1024 characters: what the host sends with a row's Context number at its most."""
    text = "今天的会议讨论了下个季度的计划，大家都提出了自己的想法。" * 37 + "我们"
    return text[-MAX_CONTEXT_CHARS:]


def next_cases():
    """(name, params, context characters or None for the next-words number)."""
    return [
        ("Chinese", {"lang": "zh", "count": 5, "context": "今天天气"}, None),
        ("English", {"lang": "en", "count": 5, "context": "Thank you for "}, None),
        ("no context", {"lang": "zh", "count": 5, "context": ""}, None),
        ("line breaks, quotes, emoji", {"lang": "zh", "count": 5,
                                        "context": "第一行\n“引号” \\ {\"a\"} \U0001F600\U00020000\n"}, None),
        ("one word wanted", {"lang": "zh", "count": 1, "context": "我们一起去"}, None),
        ("256 characters", {"lang": "zh", "count": 10, "context": "好的，" * 85 + "好"}, None),
        ("for the advanced model (with the text behind the caret)",
         {"lang": "zh", "count": 10, "context": "我们明天去", "after": "，记得带伞"}, None),
        ("the longest context (1024 characters, the row set to 1024)",
         {"lang": "zh", "count": 5, "context": longest_context()}, MAX_CONTEXT_CHARS),
    ]


def next_params(params, chars):
    out = dict(params)
    out["context"] = last_chars(params["context"], chars)
    return out


def rank_cases():
    ten = ["你好", "拟好", "你还", "年后", "男孩", "那好", "能耗", "内涵", "南海", "农户"]
    return [
        ("homophones", {"input": "gongshi", "pinyin": "gong'shi", "context": "这道题要用",
                        "candidates": ["公司", "公式", "攻势"]}),
        ("no context", {"input": "shiyan", "pinyin": "shi'yan", "context": "",
                        "candidates": ["实验", "誓言"]}),
        ("a sentence kind (older hosts sent one)", {"input": "womenzoulema",
                                 "pinyin": "wo'men'zou'le'ma", "context": "", "candidates": [
                                     {"text": "我们走了吗", "kind": "sentence"},
                                     {"text": "我们", "kind": "word"}]}),
        ("initials, ten candidates", {"input": "nh", "pinyin": "ni'hao", "context": "他说：",
                                      "candidates": ten}),
        ("Wubi (no pinyin)", {"scheme": "wubi", "input": "wqvb", "pinyin": "", "context": "",
                              "candidates": ["你好", "你妇"]}),
        ("line breaks and emoji", {"input": "haode", "pinyin": "hao'de",
                                   "context": "行一\r\n行二 \U0001F600\r\n",
                                   "candidates": ["好的", "好得"]}),
        # English word completion: a plugin that has nothing to say about it answers null.
        ("English completion", {"scheme": "english", "input": "th", "context": "Thank you for ",
                                "candidates": ["the", "this", "that", "them", "there", "then"]}),
        ("English, two candidates, no context", {"scheme": "english", "input": "he", "context": "",
                                                 "candidates": ["her", "help"]}),
        ("English, line breaks and emoji", {"scheme": "english", "input": "wor",
                                            "context": "line one\r\nline two \U0001F600\r\n",
                                            "candidates": ["work", "world", "word", "worry"]}),
        ("for the advanced model (with the text behind the caret)", {
            "input": "gongshi", "pinyin": "gong'shi", "context": "这道题要用", "after": "来解",
            "candidates": ["公司", "公式", "攻势"]}),
        ("the longest context (1024 characters, the row set to 1024)", {
            "input": "jihua", "pinyin": "ji'hua", "context": longest_context(),
            "context_chars": MAX_CONTEXT_CHARS, "candidates": ["计划", "几画", "记话"]}),
    ]


def compose_params(case, context_chars):
    return rank_params(case, context_chars, "sentence")


def compose_cases(generate=True):
    """What the host sends for composition: whole sentences, all "sentence" (made up here): the
    default composer's, no model scored them. A plugin that writes sentences (`generate`) is also
    asked with a single one; the others are not."""
    sixteen = ["今天天气很好", "今天天气很号", "今天天汽很好", "今天田气很好", "今天天气狠好", "今天天器很好",
               "金天天气很好", "今天添气很好", "今添天气很好", "今天天启很好", "今天天气很郝", "今天天气很浩",
               "今天天契很好", "今天天弃很好", "今天天泣很好", "今天天砌很好"]
    cases = [
        ("homophone sentences", {"input": "jintiantianqihenhao",
                                 "pinyin": "jin'tian'tian'qi'hen'hao", "context": "周末出门前看了看窗外，",
                                 "candidates": sixteen[:3]}),
        ("no context, two sentences", {"input": "womenzoulema", "pinyin": "wo'men'zou'le'ma",
                                       "context": "", "candidates": ["我们走了吗", "我们奏了吗"]}),
        ("hints with a wrong character", {"input": "jintiantianqihenhao",
                                          "pinyin": "jin'tian'tian'qi'hen'hao",
                                          "context": "今天天气很好，我们出去玩吧",
                                          "candidates": ["今天天汽很好", "金天添器很号"]}),
        ("sixteen sentences", {"input": "jintiantianqihenhao",
                               "pinyin": "jin'tian'tian'qi'hen'hao", "context": "", "candidates": sixteen}),
        ("line breaks and emoji", {"input": "mingtianqugongyuan", "pinyin": "ming'tian'qu'gong'yuan",
                                   "context": "行一\r\n行二 \U0001F600\r\n",
                                   "candidates": ["明天去公园", "明天去公元", "名天去公园"]}),
        ("the longest context (1024 characters, the row set to 1024)", {
            "input": "xiageyuezaikaihui", "pinyin": "xia'ge'yue'zai'kai'hui", "context": longest_context(),
            "context_chars": MAX_CONTEXT_CHARS, "candidates": ["下个月再开会", "下个月在开会"]}),
    ]
    if generate:
        cases.append(("one sentence (a generator is asked with one)", {
            "input": "jintiantianqihenhao", "pinyin": "jin'tian'tian'qi'hen'hao",
            "context": "", "candidates": ["今天天气很好"]}))
    return cases


TRANSLATE_WORDS = {"zh": ["很好", "天气", "学习", "电脑", "朋友", "明天", "喜欢", "问题"],
                   "en": ["weather", "computer", "friend", "good", "learn", "tomorrow", "like", "question"]}


def translate_pairs(options):
    """(source, target) pairs plugin.json lists, a target other than its source first."""
    pairs = [(source, target) for source in options["sources"] for target in options["targets"]
             if target != source]
    return pairs or [(options["sources"][0], options["targets"][0])]


def translate_items(pairs, count):
    items = []
    while len(items) < count:
        for source, target in pairs:
            words = TRANSLATE_WORDS[source]
            items.append({"text": words[len(items) // len(pairs) % len(words)], "source": source,
                          "target": target})
            if len(items) >= count:
                break
    return items


def translate_cases(options):
    """(name, params, context characters or None for the translation number, unlisted target)."""
    pairs = translate_pairs(options)
    cases = [
        ("a page", {"context": "今天天气", "items": translate_items(pairs, min(len(pairs) * 2, 8))},
         None, False),
        ("one item, no context", {"context": "", "items": translate_items(pairs, 1)}, None, False),
        ("a full page (%d items)" % MAX_TRANSLATE_ITEMS,
         {"context": "我们明天一起去图书馆学习，" * 12, "items": translate_items(pairs, MAX_TRANSLATE_ITEMS)},
         None, False),
        ("line breaks in the context", {"context": "第一行\r\n第二行\r“引号” \U0001F600",
                                        "items": translate_items(pairs, 2)}, None, False),
        ("the longest context (1024 characters, the row set to 1024)",
         {"context": longest_context(), "items": translate_items(pairs, 2)}, MAX_CONTEXT_CHARS, False),
    ]
    unlisted = [target for target in TRANSLATE_TARGETS
                if target not in options["targets"] and target != options["sources"][0]]
    if unlisted:
        source = options["sources"][0]
        cases.append(("a target plugin.json does not list (%s; Settings offers it when its language pack "
                      "is installed)" % unlisted[0],
                      {"context": "", "items": [{"text": TRANSLATE_WORDS[source][0], "source": source,
                                                 "target": unlisted[0]}]}, None, True))
    return cases


def fold_text(text):
    """A plugin's text as the host folds it (plugin_text.cc, fold_plugin_text): control characters
    and U+2028/2029 become spaces, bidirectional controls go, spaces are merged and trimmed."""
    out = []
    for c in text:
        o = ord(c)
        if o < 0x20 or o in (0x2028, 0x2029) or 0x7F <= o <= 0x9F:
            c = " "
        elif refused_char(c):
            continue
        if c == " " and (not out or out[-1] == " "):
            continue
        out.append(c)
    folded = "".join(out).strip()
    return folded if any(not invisible_char(c) for c in folded) else ""


def cut_bytes(text, limit):
    data = text.encode("utf-8", "replace")
    return text if len(data) <= limit else data[:limit].decode("utf-8", "ignore")


def read_gloss(item, notes):
    """The text of one gloss (a string or {text, pos?}) as the host keeps it, "" for none."""
    text = item
    if isinstance(item, dict):
        text = item.get("text")
        pos = item.get("pos")
        if pos is not None and not isinstance(pos, list):
            notes.add('"pos" is not a list (ignored)')
        elif isinstance(pos, list):
            tagged = [entry for entry in pos if isinstance(entry, dict) and isinstance(entry.get("tag"), str)]
            if len(tagged) < len(pos):
                notes.add('a "pos" entry without a string "tag" is skipped')
            if len(tagged) > MAX_POS_TAGS:
                notes.add("only the first %d pos tags are read" % MAX_POS_TAGS)
            for entry in tagged[:MAX_POS_TAGS]:
                p = entry.get("p")
                if p is not None and (type(p) not in (int, float) or not 0 <= p <= 1):
                    notes.add('a pos "p" outside 0..1 is clamped (a non-number counts 0)')
    if not isinstance(text, str):
        notes.add('an object without a string "text" counts as no translation')
        return ""
    folded = fold_text(text)
    if text and not folded:
        notes.add("a text that folds to nothing counts as no translation")
    if len(folded.encode("utf-8", "replace")) > MAX_SENSE_BYTES:
        notes.add("a gloss over %d bytes is cut" % MAX_SENSE_BYTES)
    return cut_bytes(folded, MAX_SENSE_BYTES)


def read_translations(result, size):
    """([gloss text or None per item], why the page fails, notes), as plugin_host.cc reads it."""
    notes = set()
    if not isinstance(result, dict) or not isinstance(result.get("translations"), list):
        return None, 'the result is not {"translations": [...]}', notes
    items = result["translations"]
    if len(items) != size:
        return None, "%d translations for %d items" % (len(items), size), notes
    out = []
    for item in items:
        if item is not None and not isinstance(item, (str, dict)):
            return None, "an entry is neither a string, an object nor null", notes
        if item is None:
            out.append(None)
            continue
        text = read_gloss(item, notes)
        if isinstance(item, dict):
            alternatives = item.get("alternatives")
            if isinstance(alternatives, list):
                if len(alternatives) > MAX_ALTERNATIVES:
                    notes.add("only the first %d alternatives are read" % MAX_ALTERNATIVES)
                for alternative in alternatives[:MAX_ALTERNATIVES]:
                    if isinstance(alternative, (str, dict)):
                        read_gloss(alternative, notes)
        out.append(text or None)
    return out, None, notes


def show_translate(report, name, params, reply, ms, due, unlisted):
    label = "translate, " + name
    if reply.get("error") is not None:
        if unlisted:
            code = reply["error"].get("code") if isinstance(reply["error"], dict) else None
            return report.warn("%s: error %s: answer null for a target you do not handle (an error fails "
                               "the page, and 3 failed pages in a row pause translate for 60 s)" % (label, code))
        return show_error(report, label, reply["error"])
    glosses, problem, notes = read_translations(reply.get("result"), len(params["items"]))
    if problem:
        return report.error("%s: %s: the whole page fails (not \"no translation\")" % (label, problem))
    if ms > due * 1000:
        report.error("%s: answered after %.0f ms, past translate.timeout_ms (%.0f ms): the host cancels it "
                     "and the page fails" % (label, ms, due * 1000))
    shown = ["%s -> %s" % (item["text"], gloss) for item, gloss in zip(params["items"], glosses) if gloss]
    report.ok("%s: %d of %d translated%s  %.0f ms" % (
        label, len(shown), len(glosses), (": " + " | ".join(shown[:4]) + (" ..." if len(shown) > 4 else ""))
        if shown else "", ms))
    for note in sorted(notes):
        report.note("%s: %s" % (label, note))


def check_cancelled(report, plugin, label, method, params, cancel):
    """Sends a request and at once the cancel the host would send; it must still be answered once."""
    request = plugin.send(method, params)
    plugin.send(cancel[0], cancel[1](request), notify=True)
    started = time.perf_counter()
    try:
        reply = plugin.wait([request], CANCEL_GRACE)[request]
    except RuntimeError as error:
        raise RuntimeError("%s: %s; a cancelled request must still be answered once within %g s (-32800 at "
                           "once is fine), or the host restarts the plugin" % (label, error, CANCEL_GRACE))
    error = reply.get("error")
    how = "error %s" % error.get("code") if isinstance(error, dict) else "a result"
    report.ok("%s: answered with %s  %.0f ms" % (label, how, (time.perf_counter() - started) * 1000.0))
    return reply


# --- the advanced model's functions ---------------------------------------------------------

def convert_cases():
    """(name, params). "input" is what mixed_keys.cc writes: see protocol.md, 8.2."""
    def case(input, scheme="pinyin", script="hans", context="", after="", **more):
        return dict({"scheme": scheme, "script": script, "input": input, "context": context, "after": after}, **more)
    return [
        ("pinyin and English", case("wo jin tian  yao qu  Starbucks  kai hui", context="下午好，")),
        ("numbers, symbols and code", case("ba  sum  ( x+y )  gai cheng  sum  ( x-y ) ,  3  dian qian")),
        ("words and notes", case("wo men zuo ju shen zhi neng", after="。", words=["具身智能"], notes=["公司在望京"])),
        ("Zhuyin (tones as digits), Traditional", case("ni3 hao3 ， wo3 zai4 tai2 bei3", script="hant")),
        ("Jyutping", case("nei hou ,  ngo hai hoeng gong", scheme="jyutping", script="hant")),
        ("English only", case("he  can  come  at  3", scheme="english")),
        ("the longest context, line breaks", case("zai shuo yi bian", context=longest_context()[-512:], after="\n好的\n")),
    ]


def correct_cases():
    def case(text, script="hans", context="", after="", **more):
        return dict({"script": script, "text": text, "context": context, "after": after}, **more)
    return [
        ("wrong characters", case("我门明天在开会讨论一下这个方按。", context="大家好。", after="谢谢。",
                                  words=["望京"], notes=["同事叫李雷"])),
        ("nothing wrong", case("今天天气很好。")),
        ("two lines, a link, a number", case("第一行有个错别子\n第二行见 https://example.com/a?b=1，共 1999 元")),
        ("Traditional", case("我門明天見。", script="hant")),
        ("English", case("I has a apple.")),
    ]


def remember_cases():
    notes = [{"id": 1, "text": "住在北京"}, {"id": 2, "text": "喜欢打羽毛球"},
             {"id": 3, "text": "我叫小明", "locked": True}]
    return [
        ("something new, something changed",
         {"text": "我下个月搬到杭州，以后不打羽毛球了，改打网球", "notes": notes}),
        ("nothing to note", {"text": "好的，我知道了，等会儿再说吧", "notes": notes}),
        ("no notes yet", {"text": "我叫小红，在图书馆上班\n我每天早上跑步", "notes": []}),
    ]


ADVANCED_CASES = {"convert": convert_cases, "correct": correct_cases, "remember": remember_cases}


def read_text(method, result, asked):
    """(text, problem) of a convert or correct answer as plugin_host.cc reads it; text None for null."""
    text = result.get("text", "") if isinstance(result, dict) else result
    if text is None:
        return None, None
    if not isinstance(result, dict) or not isinstance(text, str):
        return None, 'the result is not {"text": ...}'
    text = text.strip(" \t\r\n")
    if all(invisible_char(c) for c in text):
        return None, "the text is empty"
    if method == "correct":
        text = text.replace("\r\n", "\n")
        bad = [c for c in text if refused_char(c) and c != "\n" and c not in asked]
        most = MAX_CORRECT_CHARS
    else:
        bad = [c for c in text if refused_char(c)]
        most = MAX_CONVERT_CHARS
    if len(text) > most:
        return None, "the text is over %d characters" % most
    if bad:
        return None, "the text has a line break, a control or a bidirectional character (%r)" % bad[0]
    return text, None


def read_edits(result, notes):
    """(edits kept as text, dropped [(edit, why)], problem) of a remember answer."""
    if result is None:
        return [], [], None
    edits = result.get("edits") if isinstance(result, dict) else None
    if not isinstance(edits, list):
        return [], [], 'the result is not {"edits": [...]}'
    locked = {note["id"]: note.get("locked", False) for note in notes}
    kept, dropped = [], [(edit, "only %d are read" % MAX_EDITS) for edit in edits[MAX_EDITS:]]
    for edit in edits[:MAX_EDITS]:
        op = edit.get("op") if isinstance(edit, dict) else None
        text = edit.get("text") if op in ("add", "change") else ""
        if op not in ("add", "change", "delete"):
            dropped.append((edit, 'its "op" is not add, change or delete'))
        elif op != "add" and (type(edit.get("id")) is not int or edit["id"] not in locked):
            dropped.append((edit, "no note has its id"))
        elif op != "add" and locked[edit["id"]]:
            dropped.append((edit, "the note is locked"))
        elif op != "delete" and (not isinstance(text, str) or any(refused_char(c) for c in text.strip(" \t\r\n"))
                                 or not NOTE_CHARS[0] <= len(text.strip(" \t\r\n")) <= NOTE_CHARS[1]):
            dropped.append((edit, "its text is not a line of %d to %d characters" % NOTE_CHARS))
        else:
            kept.append(" ".join(str(part) for part in (op, edit.get("id") if op != "add" else None, text)
                                 if part not in (None, "")))
    return kept, dropped, None


def show_advanced(report, method, name, params, reply, ms):
    label = "%s, %s" % (method, name)
    if reply.get("error") is not None:
        return show_error(report, label, reply["error"])
    if ms > OWN_MODEL_TIMEOUT * 1000:
        report.error("%s: answered after %.0f ms: the host waits %.0f ms" % (label, ms, OWN_MODEL_TIMEOUT * 1000))
    if method == "remember":
        kept, dropped, problem = read_edits(reply.get("result"), params["notes"])
        if problem:
            return report.error("%s: %s" % (label, problem))
        report.ok("%s: %s  %.0f ms" % (label, " | ".join(kept) or "(nothing to note)", ms))
        for edit, why in dropped:
            report.warn("%s: %r is left out: %s" % (label, edit, why))
        return None
    asked = params["input" if method == "convert" else "text"]
    text, problem = read_text(method, reply.get("result"), asked)
    if problem:
        return report.error("%s: %s: the host cannot use it" % (label, problem))
    if text is None:
        text = "(null: %s)" % ("Zhiyi's own sentence stays" if method == "convert" else "nothing to change")
    elif method == "convert":
        syllables = params["input"] if "Zhuyin" not in name else ""  # its digits are tones
        if any(number not in text for number in re.findall(r"\d+", syllables)):
            report.warn("%s: a number that was typed is missing: Zhiyi compares the text with the keys and "
                        "keeps its own sentence then" % label)
        if params["context"] and text.startswith(params["context"][-4:]):
            report.warn("%s: the text repeats the context" % label)
    return report.ok("%s: %r  %.0f ms" % (label, text, ms))


def pcm_text(samples, seconds):
    """`seconds` of 16 kHz s16le audio, base64 (a quiet 440 Hz tone when `samples` is "tone")."""
    count = int(SAMPLE_RATE * seconds)
    if samples == "tone":
        data = bytearray()
        for i in range(count):
            value = int(1000 * math.sin(2 * math.pi * 440 * i / SAMPLE_RATE))
            data += value.to_bytes(2, "little", signed=True)
        return base64.b64encode(bytes(data)).decode("ascii"), count
    return base64.b64encode(bytes(count * 2)).decode("ascii"), count


def voice_language(options):
    for code in ("zh", "auto"):
        if code in options["languages"]:
            return code
    return options["languages"][0]


def voice_due(options, seconds):
    """Seconds the host gives the final answer: min(180 s, timeout_ms + rtf x the audio's length)."""
    return min(VOICE_BUDGET_MAX, options["timeout_ms"] / 1000.0 + options["rtf"] * seconds)


def recognize_params(options, audio, seconds, reason):
    pcm, count = pcm_text(audio, seconds)
    params = {"language": voice_language(options)}
    if options["itn"]:
        params["itn"] = False
    params.update({"sample_rate": SAMPLE_RATE, "channels": 1, "format": "s16le", "samples": count,
                   "reason": reason, "pcm": pcm})
    return params


def show_voice(report, label, reply, ms, due):
    """The answer to voice.recognize or voice.end: {"text": string | null}, null, or an error."""
    error = reply.get("error")
    if error is not None:
        code = error.get("code") if isinstance(error, dict) else None
        if code == NO_SPEECH:
            return report.ok("%s: no speech (%d)  %.0f ms" % (label, NO_SPEECH, ms))
        return show_error(report, label, error)
    result = reply.get("result")
    if result is not None and (not isinstance(result, dict)
                               or ("text" in result and not isinstance(result["text"], (str, type(None))))):
        return report.error('%s: the answer is not {"text": string or null} or null: the host counts it as '
                            'a failure' % label)
    if ms > due * 1000:
        report.error("%s: answered after %.0f ms, past its deadline (%.0f ms): the host cancels it"
                     % (label, ms, due * 1000))
    text = result.get("text") if isinstance(result, dict) else None
    if not isinstance(text, str):
        return report.ok("%s: nothing to say (null)  %.0f ms" % (label, ms))
    folded = fold_text(text)
    report.ok("%s: %r  %.0f ms" % (label, cut_bytes(folded, 400), ms))
    if len(folded.encode("utf-8", "replace")) > MAX_VOICE_TEXT:
        report.warn("%s: the text is over %d bytes: the host cuts it" % (label, MAX_VOICE_TEXT))


def read_wav(path):
    """The samples of a 16 kHz mono 16-bit .wav file, as bytes."""
    with wave.open(path, "rb") as file:
        if (file.getframerate(), file.getnchannels(), file.getsampwidth()) != (SAMPLE_RATE, 1, 2):
            raise argparse.ArgumentTypeError("the recording must be 16 kHz, mono, 16-bit")
        return file.readframes(file.getnframes())


def check_wav(report, plugin, options, timeout, pcm):
    """The user's own recording; "stream" gets it as fast as it was spoken."""
    seconds = len(pcm) / 2 / SAMPLE_RATE
    if options["mode"] == "final":
        params = recognize_params(options, "silence", 0, "user")
        params.update(samples=len(pcm) // 2, pcm=base64.b64encode(pcm).decode("ascii"))
        reply, ms = plugin.call("voice.recognize", params, timeout)
        return show_voice(report, "voice.recognize, your recording", reply, ms, voice_due(options, seconds))
    first = len(plugin.notifications)
    request = stream_begin(plugin, options, "wav")
    if not wait_begin(report, plugin, options, request, "voice.begin, your recording", timeout):
        return None
    started = time.perf_counter()
    for offset in range(0, len(pcm) // 2, STREAM_PACKET):
        time.sleep(max(0.0, started + offset / SAMPLE_RATE - time.perf_counter()))
        packet = base64.b64encode(pcm[offset * 2:(offset + STREAM_PACKET) * 2]).decode("ascii")
        plugin.send("voice.audio", {"session": "wav", "seq": offset // STREAM_PACKET, "offset": offset,
                                    "speaking": True, "pcm": packet}, notify=True)
    reply, ms = plugin.call("voice.end", {"session": "wav", "total_samples": len(pcm) // 2, "reason": "user"}, timeout)
    show_voice(report, "voice.end, your recording", reply, ms, voice_due(options, seconds))
    if not show_partials(report, plugin.notifications[first:], "wav"):
        report.warn("voice.partial: none came while your recording was sent: the user sees no text while speaking "
                    '(call session.partial() in feed(), or use "mode": "final")')
    return None


def check_final(report, plugin, options, timeout):
    """voice.mode "final": one voice.recognize with the whole recording."""
    for name, audio, seconds, reason in (("1 s of silence", "silence", 1.0, "user"),
                                         ("2 s of a quiet tone, auto-stop", "tone", 2.0, "pause")):
        params = recognize_params(options, audio, seconds, reason)
        reply, ms = plugin.call("voice.recognize", params, timeout)
        show_voice(report, "voice.recognize, " + name, reply, ms, voice_due(options, seconds))
    check_cancelled(report, plugin, "voice.recognize, cancelled at once", "voice.recognize",
                    recognize_params(options, "silence", 1.0, "user"),
                    ("cancel", lambda request: {"id": request}))


def stream_audio(plugin, session, count, start=0):
    """voice.audio packets of silence for `session` from sample `start`, as the host writes them
    (3 x 512 samples, the last may be shorter); returns the samples sent."""
    offset, end = start, start + count
    while offset < end:
        size = min(STREAM_PACKET, end - offset)
        plugin.send("voice.audio", {"session": session, "seq": offset // STREAM_PACKET, "offset": offset,
                                    "speaking": False,
                                    "pcm": base64.b64encode(bytes(size * 2)).decode("ascii")}, notify=True)
        offset += size
    return count


def begin_params(options, session):
    params = {"session": session, "language": voice_language(options)}
    if options["itn"]:
        params["itn"] = False
    params.update({"sample_rate": SAMPLE_RATE, "channels": 1, "format": "s16le",
                   "max_seconds": options["max_seconds"]})
    return params


def stream_begin(plugin, options, session):
    """voice.begin; the host writes the audio after it at once, before the answer comes."""
    return plugin.send("voice.begin", begin_params(options, session))


def wait_begin(report, plugin, options, request, label, timeout):
    started = time.perf_counter()
    reply = plugin.wait([request], timeout)[request]
    ms = (time.perf_counter() - started) * 1000.0
    if reply.get("error") is not None:
        show_error(report, label, reply["error"])
        return False
    if ms > options["load_timeout_ms"]:
        report.error("%s: answered after %.0f ms, past load_timeout_ms: keep voice.begin light (load the "
                     "model in setup())" % (label, ms))
    else:
        report.ok("%s: ready  %.0f ms" % (label, ms))
    return True


def check_stream(report, plugin, options, timeout):
    """voice.mode "stream": voice.begin, voice.audio packets, voice.end; then a cancelled session and
    one with a stale packet of the cancelled one in its audio."""
    seconds = 1.0
    count = int(SAMPLE_RATE * seconds)
    # 1. A whole session.
    first = len(plugin.notifications)
    request = stream_begin(plugin, options, "s1")
    sent = stream_audio(plugin, "s1", count)
    if wait_begin(report, plugin, options, request, "voice.begin, s1", timeout):
        reply, ms = plugin.call("voice.end", {"session": "s1", "total_samples": sent, "reason": "user"}, timeout)
        show_voice(report, "voice.end, s1 (1 s of silence)", reply, ms, voice_due(options, seconds))
    show_partials(report, plugin.notifications[first:], "s1")
    # 2. Cancelled: voice.cancel, no answer is due for it.
    request = stream_begin(plugin, options, "s2")
    stream_audio(plugin, "s2", STREAM_PACKET * 2)
    if wait_begin(report, plugin, options, request, "voice.begin, s2", timeout):
        plugin.send("voice.cancel", {"session": "s2"}, notify=True)
        report.ok("voice.cancel, s2: sent")
    # 3. The next session, with a late packet of s2 among its audio (to be dropped).
    request = stream_begin(plugin, options, "s3")
    half = STREAM_PACKET * 5  # whole packets, so the packets' seq stays in step with offset
    sent = stream_audio(plugin, "s3", half)
    stream_audio(plugin, "s2", STREAM_PACKET, start=STREAM_PACKET * 2)
    sent += stream_audio(plugin, "s3", count - half, start=half)
    if wait_begin(report, plugin, options, request, "voice.begin, s3", timeout):
        reply, ms = plugin.call("voice.end", {"session": "s3", "total_samples": sent, "reason": "pause"}, timeout)
        if reply.get("error") is not None and reply["error"].get("code") != NO_SPEECH:
            report.error("voice.end, s3: error after a cancelled session (or with a stale packet of it among "
                         "the audio): drop voice.audio of any session but the current one")
        else:
            show_voice(report, "voice.end, s3 (after a cancelled session)", reply, ms,
                       voice_due(options, sent / SAMPLE_RATE))


def show_partials(report, notifications, session):
    partials = [(method, params, size) for method, params, size in notifications if method == "voice.partial"]
    for method, params, size in notifications:
        if size > MAX_NOTIFICATION:
            report.error("%s: a line of %d bytes, over %d: the host drops it" % (method, size, MAX_NOTIFICATION))
    bad = [params for _, params, _ in partials
           if not isinstance(params.get("session"), str) or not isinstance(params.get("text"), str)]
    if bad:
        report.error('voice.partial: %d without a string "session" and "text": ignored' % len(bad))
    other = [params for _, params, _ in partials if isinstance(params.get("session"), str)
             and params["session"] != session]
    if other:
        report.warn("voice.partial: %d for another session than %s: the host ignores them" % (len(other), session))
    if partials:
        report.ok("voice.partial, %s: %d received (the host draws the newest at most every 100 ms)"
                  % (session, len(partials)))
    return len(partials)


def show_error(report, name, error):
    code = error.get("code") if isinstance(error, dict) else None
    if code in SERVICE_ERRORS:
        report.error("%s: error %d: %s" % (name, code, SERVICE_ERRORS[code]))
    elif code == METHOD_NOT_FOUND:
        report.error('%s: "method not found": the host stops asking until "Reload"' % name)
    else:
        report.error("%s: the plugin answered with error %s (see its log below)" % (name, code))


def show_next(report, name, params, reply, ms):
    if reply.get("error") is not None:
        return show_error(report, "next, " + name, reply["error"])
    result = reply.get("result")
    if result is None:
        return report.ok("next, %s: no opinion (no next words; there is no built-in "
                         "fallback)  %.0f ms" % (name, ms))
    words, dropped = read_words(result, params["count"])
    if words is None:
        return report.error('next, %s: the result is not {"words": [...]}: treated as no opinion'
                            % name)
    report.ok("next, %s: %s  %.0f ms" % (name, " | ".join(words) or "(no words shown)", ms))
    for item, why in dropped:
        report.warn("next, %s: %r is dropped: %s" % (name, item, why))
    plain = sum(isinstance(item, str) for item in result["words"])
    if plain and not getattr(report, "warned_plain_words", False):
        report.warned_plain_words = True  # once for the whole check, not for every request
        report.warn('next, %s: %d word(s) are plain strings: use {"text": ..., "p": ...} objects '
                    '("p", a probability 0..1, may be left out); strings still work for now'
                    % (name, plain))
    if len(result["words"]) > params["count"]:
        report.note("next, %s: only the first %d usable words are shown" % (name, params["count"]))


def show_rank(report, name, params, reply, ms):
    """The result of a rank request."""
    if reply.get("error") is not None:
        return show_error(report, "rank, " + name, reply["error"])
    size = len(params["candidates"])
    result = reply.get("result")
    scores, problem = read_scores(result, size)
    if problem:
        return report.error("rank, %s: %s: treated as no opinion" % (name, problem))
    if isinstance(result, dict) and "sentences" in result:
        report.note("rank, %s: \"sentences\" is ignored (word choice never makes new words)" % name)
    if params["scheme"] == "english":
        return show_english(report, name, params, scores, ms)
    best = None if scores is None else pick(scores)
    if best is None:
        return report.ok("rank, %s: no opinion (default order)  %.0f ms" % (name, ms))
    report.ok("rank, %s: first place: %s  %.0f ms" % (name, params["candidates"][best]["text"], ms))
    missing = sum(score is None for score in scores)
    if missing:
        report.note("rank, %s: %d of %d candidates have no score and cannot go first"
                    % (name, missing, size))
    if size - missing == 1:
        report.note("rank, %s: a single score does nothing in 高级选词, which averages two models over the "
                    "words both scored: score at least two" % name)


def show_english(report, name, params, scores, ms):
    """English word completion: every scored word goes in front in score order, the unscored
    ones keep their order behind them; no scores = no opinion (word-frequency order)."""
    order = [] if scores is None else english_order(scores)
    if not order:
        return report.ok("rank, %s: no opinion (word-frequency order; the built-in model is not "
                         "a fallback)  %.0f ms" % (name, ms))
    words = [params["candidates"][i]["text"] for i in order]
    report.ok("rank, %s: %s  %.0f ms" % (name, " > ".join(words), ms))
    missing = sum(score is None for score in scores)
    if missing:
        report.note("rank, %s: %d of %d words have no score and stay behind the scored ones"
                    % (name, missing, len(scores)))


def plain_syllables(params):
    """The syllable count when the input is plain full pinyin (the pinyin spells the input), else None."""
    pinyin = params.get("pinyin", "")
    if pinyin and params["input"] == pinyin.replace("'", ""):
        return len([part for part in pinyin.split("'") if part])
    return None


def show_compose(report, name, params, reply, ms, generate):
    """The result of a compose request: scores for the hints and/or written sentences."""
    if reply.get("error") is not None:
        return show_error(report, "compose, " + name, reply["error"])
    size = len(params["candidates"])
    answer = read_compose(reply.get("result"), size)
    label = "compose, " + name
    if answer.unusable:
        return report.error("%s: %s: treated as no opinion" % (label, answer.unusable))
    if answer.scores_problem and not answer.sentences:
        return report.error("%s: %s: treated as no opinion" % (label, answer.scores_problem))
    if answer.scores_problem:
        report.warn("%s: %s: the scores are ignored, the sentences still count"
                    % (label, answer.scores_problem))
    for item, why in answer.dropped:
        report.warn("%s: sentence %r is dropped: %s" % (label, item, why))
    if answer.more_than_read:
        report.warn("%s: only the first %d sentences are read, %d more are ignored"
                    % (label, MAX_SENTENCES, answer.more_than_read))
    if answer.sentences and not generate:
        report.warn('%s: the answer has sentences but plugin.json has no "generate": true '
                    '(without it the plugin is asked only when the composer made two sentences or more)'
                    % label)
    syllables = plain_syllables(params)
    if syllables is not None:
        for text, _ in answer.sentences:
            if len(text) != syllables:
                report.warn("%s: %r has %d characters for %d syllables: Zhiyi drops a sentence that "
                            "does not read as the typed pinyin" % (label, text, len(text), syllables))
    texts = [candidate["text"] for candidate in params["candidates"]]
    first = compose_first(answer, texts)
    if first is None:
        return report.ok("%s: no opinion (default order)  %.0f ms" % (label, ms))
    report.ok("%s: first place: %s%s  %.0f ms" % (label, first[0], " (written)" if first[1] else "", ms))
    note = "%d hint(s)" % size
    if answer.sentences:
        note += ", %d sentence(s) written (Zhiyi also checks their readings; this tool cannot)" % len(answer.sentences)
    missing = sum(score is None for score in answer.scores or [])
    if missing:
        note += ", %d hint(s) without a score go after the scored ones" % missing
    report.note("%s: %s" % (label, note))


def show_log(plugin, wanted):
    tail = plugin.log_tail()
    if wanted and tail:
        print("--- standard error (the host writes it to plugin.log) ---")
        for line in tail:
            print("  " + line)


def is_link(path):
    """A symbolic link or a junction: the host refuses a plugin folder that holds one. On Windows,
    as the host: any reparse point whose tag is a name surrogate (a junction, a symbolic link, a
    mount point); os.path.isjunction only exists from Python 3.12, so read lstat's tag instead."""
    if os.path.islink(path):
        return True
    if os.name != "nt":
        return False
    try:
        info = os.lstat(path)
    except OSError:
        return False
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return bool(reparse and getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE_TAG)


def folder_files(folder):
    """{relative path: (size, time written)} of every file the consent covers (all but __pycache__),
    and the links found (never followed)."""
    files, links = {}, []
    for top, folders, names in os.walk(folder):
        for name in list(folders):
            if is_link(os.path.join(top, name)):
                links.append(os.path.relpath(os.path.join(top, name), folder).replace(os.sep, "/"))
        folders[:] = [name for name in folders
                      if name != "__pycache__" and not is_link(os.path.join(top, name))]
        for name in names:
            # Finder's own files are not part of the package on macOS (they are on Windows).
            if sys.platform == "darwin" and (name == ".DS_Store" or name.startswith("._")):
                continue
            path = os.path.join(top, name)
            relative = os.path.relpath(path, folder).replace(os.sep, "/")
            if is_link(path):
                links.append(relative)
                continue
            try:
                info = os.stat(path)
            except OSError:
                continue
            files[relative] = (info.st_size, info.st_mtime_ns)
    return files, links


def check_folder_unchanged(before, after, report):
    changed = sorted(set(before) ^ set(after) |
                     {name for name in set(before) & set(after) if before[name] != after[name]})
    if changed:
        report.error("the plugin changed its own folder (%s%s): Zhiyi's consent covers every file "
                     "there, so the user would be asked to confirm it again. Write to the \"data_dir\" "
                     "given in initialize instead" % (", ".join(changed[:5]),
                                                       ", ..." if len(changed) > 5 else ""))
    else:
        report.ok("its folder is unchanged (the consent still holds)")


def check(args):
    report = Report()
    print("checking " + os.path.abspath(args.plugin))
    manifest, program = check_manifest(args.plugin, args.program, report)
    if manifest is None or args.manifest_only:
        return report.status(args.strict)
    before, links = folder_files(manifest["folder"])
    if links:
        report.error("links (junctions or symbolic links) are not allowed in a plugin folder: %s"
                     % ", ".join(links[:5]))
        return report.status(args.strict)
    capabilities = manifest["capabilities"]
    try:
        plugin = PluginProcess(manifest, program, args.data_dir)
    except OSError as error:
        report.error("cannot start the program: %s" % error)
        return report.status(args.strict)
    failed = False  # it crashed or hung: how it leaves says nothing more
    try:
        ms = plugin.initialize(manifest, args.start_timeout)
        report.ok("initialize (%s)  %.0f ms" % (", ".join(capabilities), ms))
        if "next" in capabilities:
            for name, params, chars in next_cases():
                params = next_params(params, args.context_next if chars is None else chars)
                reply, ms = plugin.call("next", params, args.timeout)
                show_next(report, name, params, reply, ms)
        if "rank" in capabilities:
            for name, case in rank_cases():
                params = rank_params(case, args.context_rank)
                reply, ms = plugin.call("rank", params, args.timeout)
                show_rank(report, name, params, reply, ms)
        if "compose" in capabilities:
            for name, case in compose_cases(manifest["generate"]):
                params = compose_params(case, args.context_compose)
                reply, ms = plugin.call("compose", params, args.timeout)
                show_compose(report, name, params, reply, ms, manifest["generate"])
        if "translate" in capabilities:
            options = manifest["translate"]
            due = max(options["timeout_ms"] / 1000.0, MIN_TRANSLATE_TIMEOUT)
            for name, params, chars, unlisted in translate_cases(options):
                params = dict(params, context=last_chars(params["context"],
                                                         args.context_translate if chars is None else chars))
                reply, ms = plugin.call("translate", params, args.timeout)
                show_translate(report, name, params, reply, ms, due, unlisted)
            check_cancelled(report, plugin, "translate, cancelled at once (a newer page replaced it)",
                            "translate", dict(translate_cases(options)[0][1], context=""),
                            ("cancel", lambda request: {"id": request}))
        for method in ADVANCED:
            if method not in capabilities:
                continue
            for name, params in ADVANCED_CASES[method]():
                reply, ms = plugin.call(method, params, args.timeout)
                show_advanced(report, method, name, params, reply, ms)
            check_cancelled(report, plugin, method + ", cancelled at once (the user typed on)", method,
                            ADVANCED_CASES[method]()[0][1], ("cancel", lambda request: {"id": request}))
        if "voice" in capabilities:
            if manifest["voice"]["mode"] == "final":
                check_final(report, plugin, manifest["voice"], args.timeout)
            else:
                check_stream(report, plugin, manifest["voice"], args.timeout)
            if args.wav:
                check_wav(report, plugin, manifest["voice"], args.timeout, args.wav)
            else:
                report.note("voice was tested with silence and a tone; --wav FILE sends a recording of yours")
        together = [name for name in ("next", "rank", "compose", "translate") + ADVANCED if name in capabilities]
        if len(together) >= 2:
            # The host may send one of each before any is answered.
            ids = []
            if "next" in together:
                ids.append(plugin.send("next", next_params(next_cases()[0][1], args.context_next)))
            if "rank" in together:
                ids.append(plugin.send("rank", rank_params(rank_cases()[0][1], args.context_rank)))
            if "compose" in together:
                ids.append(plugin.send("compose",
                                       compose_params(compose_cases()[0][1], args.context_compose)))
            if "translate" in together:
                ids.append(plugin.send("translate", translate_cases(manifest["translate"])[0][1]))
            for method in ADVANCED:
                if method in together:
                    ids.append(plugin.send(method, ADVANCED_CASES[method]()[0][1]))
            plugin.wait(ids, args.timeout)
            report.ok("%s sent together: all answered" % " and ".join(together))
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
    if plugin.not_utf8:
        report.error("%d answer(s) are not valid UTF-8 (an invalid byte or a lone surrogate): the host "
                     "fails such an answer at once and sends the request again, at most twice"
                     % plugin.not_utf8)
    if plugin.had_nan:
        report.warn("NaN, Infinity or a number out of a double's range in an answer: the host reads that "
                    "value as null")
    if plugin.ignored:
        report.note("%d message(s) the host ignores (notifications other than voice.partial / voice.progress "
                    "of a voice plugin, ids that are not integers)" % plugin.ignored)
    check_folder_unchanged(before, folder_files(manifest["folder"])[0], report)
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
            elif case.get("method") == "compose":
                # "answer": a hint that should win; "expect_sentence": the (written or hint)
                # sentence that should win.
                ok = bool(case.get("candidates")) and any(
                    isinstance(case.get(key), str) for key in ("answer", "expect_sentence"))
            else:
                ok = case.get("method") == "next" and bool(case.get("answers"))
            if not ok:
                raise ValueError("%s, line %d: not a rank, compose or next case" % (path, number))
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
    if not cases:
        report.error("nothing to time: bench knows next, rank and compose only; \"check\" shows the times of the others")
        return report.status(False)
    if not manifest["generate"]:  # only a plugin that writes sentences can find a missing one
        cases = [case for case in cases if "expect_sentence" not in case]
    try:
        plugin = PluginProcess(manifest, program, args.data_dir)
    except OSError as error:
        report.error("cannot start the program: %s" % error)
        return report.status(False)
    times = {"next": [], "rank": [], "compose": []}
    silent = {"next": 0, "rank": 0, "compose": 0}
    first_hits = {"next": 0, "rank": 0, "compose": 0}
    listed_hits = {"rank": 0, "compose": 0}
    page_hits = 0
    started = None
    try:
        started = plugin.initialize(manifest, args.start_timeout)
        for case in cases:
            method = case["method"]
            if method == "rank":
                params = rank_params(case, args.context_rank)
            elif method == "compose":
                params = compose_params(case, args.context_compose)
            else:
                params = {"lang": case.get("lang", "zh"), "count": 5,
                          "context": last_chars(case.get("context", ""), args.context_next)}
            reply, ms = plugin.call(method, params, args.timeout)
            times[method].append(ms)
            if reply.get("error") is not None:
                report.warn("%s: error %s" % (method, reply["error"]))
            result = None if reply.get("error") is not None else reply.get("result")
            if method in ("rank", "compose"):
                texts = [candidate["text"] for candidate in params["candidates"]]
                wanted = case.get("expect_sentence", case.get("answer"))
                if method == "compose":
                    first = compose_first(read_compose(result, len(texts)), texts)
                    silent[method] += first is None
                    shown = texts[0] if first is None else first[0]
                else:
                    scores = read_scores(result, len(texts))[0]
                    best = None if scores is None else pick(scores)
                    silent[method] += best is None
                    shown = texts[best or 0]
                first_hits[method] += shown == wanted
                listed_hits[method] += texts[0] == wanted
                if args.verbose and shown != wanted:
                    print("  miss  %s [%s] -> %s, wanted %s" % (
                        params["context"], params["input"], shown, wanted))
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
        print("start %.0f ms; context cut to %d (rank), %d (compose), %d (next) characters; cases: %s" % (
            started, args.context_rank, args.context_compose, args.context_next, os.path.basename(args.cases)))
    for method in ("rank", "compose", "next"):
        count = len(times[method])
        if not count:
            continue
        print("%s: %d cases, no opinion on %d; time p50 %.1f ms, p95 %.1f ms, max %.1f ms" % (
            method, count, silent[method], percentile(times[method], 0.5),
            percentile(times[method], 0.95), max(times[method])))
        if method in ("rank", "compose"):
            print("  top-1 %.1f%% (the order as listed: %.1f%%; no built-in model is involved)"
                  % (100.0 * first_hits[method] / count, 100.0 * listed_hits[method] / count))
        else:
            print("  a listed answer first %.1f%%, among 5 words %.1f%%"
                  % (100.0 * first_hits[method] / count, 100.0 * page_hits / count))
    show_log(plugin, report.errors or args.verbose)
    return report.status(False)


def _exit_on_signal(signum, frame):
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.SIG_IGN)  # the way out is not interrupted again
    sys.exit(128 + signum)


def context_number(text):
    value = int(text)
    if not 0 <= value <= MAX_CONTEXT_CHARS:
        raise argparse.ArgumentTypeError("from 0 to %d" % MAX_CONTEXT_CHARS)
    return value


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
                       ("bench", "latency and top-1 of next, rank and compose on a small test file")):
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("plugin", help="the plugin's folder (its name is the id)")
        sub.add_argument("--program", help="run this program instead of the one command[0] names")
        for role, title in (("rank", "word choice"), ("compose", "composition"), ("next", "next words"),
                            ("translate", "translation")):
            sub.add_argument("--context-" + role, type=context_number, default=CONTEXT_DEFAULTS[role],
                             metavar="N",
                             help="characters before the caret sent with %s requests: the %s row's "
                                  "Context number in Settings > Models, 0-1024 (default %d)"
                             % (role, title, CONTEXT_DEFAULTS[role]))
        sub.add_argument("--timeout", type=float, default=CALL_TIMEOUT,
                         help="seconds to wait for an answer (default 60, as the host)")
        sub.add_argument("--start-timeout", type=float, default=START_TIMEOUT,
                         help="seconds to wait for initialize (default 120, as the host)")
        sub.add_argument("--data-dir", metavar="FOLDER",
                         help="the plugin's data folder, for one that needs a file there (a key); kept. Default: "
                              "an empty one, removed at the end")
        sub.add_argument("--verbose", action="store_true", help="also show standard error")
        if name == "check":
            sub.add_argument("--manifest-only", action="store_true",
                             help="validate plugin.json and find the program; run nothing")
            sub.add_argument("--wav", type=read_wav, metavar="FILE",
                             help="also send this recording (16 kHz, mono, 16-bit) to a voice plugin")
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
    if os.name != "nt":
        # The plugin has its own process group: exit normally on these, so that atexit ends it.
        for number in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(number) == signal.SIG_DFL:  # nohup's "ignore" stays
                signal.signal(number, _exit_on_signal)
    sys.exit(main())
