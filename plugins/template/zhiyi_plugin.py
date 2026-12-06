# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Helper for Zhiyi IME model plugins, protocol 0 (plugins/docs/protocol.md).

Standard library only, Python 3.8 or newer. Copy this file into your plugin's folder.

    import zhiyi_plugin

    class MyPlugin(zhiyi_plugin.Plugin):
        def setup(self, capabilities):   # import and load your model here
            ...

        def next(self, request):         # next words: best first, or None (no opinion)
            return ["很好", ("不错", 0.12)]

        def rank(self, request):         # one score per candidate, or None (no opinion)
            return [0.0 for candidate in request.candidates]

    if __name__ == "__main__":
        zhiyi_plugin.run(MyPlugin())

Define only the methods your plugin.json lists under "capabilities".

Standard output belongs to the protocol. run() keeps a private copy of it and points the
process's own standard output at standard error, so that print(), native libraries and child
processes end up in plugin.log instead of breaking the protocol. Anything printed before run()
(while importing a module at the top of your file) is not covered: import heavy libraries in
setup().
"""
import json
import math
import os
import sys
import traceback
from dataclasses import dataclass, field
from typing import List

PROTOCOL = 0

_METHOD_NOT_FOUND = -32601
_FAILED = -32000
_MAX_LINE = 1024 * 1024  # the host ends a plugin that writes a longer line


@dataclass
class NextRequest:
    lang: str      # "zh" or "en"
    context: str   # the text before the caret (may be empty); line breaks are "\n"
    count: int     # how many words are shown at most (1..10)


@dataclass
class Candidate:
    text: str
    kind: str      # "word" (a dictionary word) or "sentence" (a composed sentence)


@dataclass
class RankRequest:
    scheme: str    # "pinyin" or "wubi"
    input: str     # the typed code
    pinyin: str    # its full pinyin ("gong'shi") when known; empty for Wubi
    context: str   # the text before the caret (may be empty); line breaks are "\n"
    candidates: List[Candidate] = field(default_factory=list)

    @property
    def texts(self) -> List[str]:
        return [candidate.text for candidate in self.candidates]


class Plugin:
    """Base class: override setup, next, rank, close as needed."""

    client: dict = {}  # {"name": "zhiyi", "version": ...}, set before setup()

    def setup(self, capabilities: List[str]) -> None:
        """Called once, while the host waits for "initialize" (up to 120 s).

        `capabilities` holds what the user lets this plugin do: "next", "rank" or both.
        """

    def next(self, request: NextRequest):
        """Words that may come after request.context, best first.

        Each is a str, or (text, p) / {"text": ..., "p": ...} with p a probability (the host
        drops words under the user's minimum, 0.01 by default). [] means "show none";
        None means "no opinion" (the built-in model's words are shown).
        """
        raise NotImplementedError

    def rank(self, request: RankRequest):
        """One score per candidate, higher is better (logits or ln p), in the same order.

        None means "no opinion": the built-in order stays. A None entry means no opinion on
        that candidate, and only candidates with a score can then be moved to the first place.
        """
        raise NotImplementedError

    def close(self) -> None:
        """Called before the process ends. About 2 s are left at that point."""


def log(*values) -> None:
    """A line in plugin.log. Do not log what was typed unless you mean to keep it on disk."""
    print(*values, file=sys.stderr, flush=True)


def claim_stdio():
    """Keeps the protocol's pipes for the caller alone.

    Returns (reader, writer), binary files on duplicates of fd 0 and 1, then points fd 1 at
    standard error and fd 0 at nothing, so that nothing else in this process or in its child
    processes can write into the protocol or take input from it. Call it once.
    """
    sys.stdout.flush()
    reading = os.dup(0)
    writing = os.dup(1)
    if os.name == "nt":
        import msvcrt
        msvcrt.setmode(reading, os.O_BINARY)
        msvcrt.setmode(writing, os.O_BINARY)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    os.dup2(2, 1)
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stdout = sys.stderr
    return os.fdopen(reading, "rb"), os.fdopen(writing, "wb")


def _newlines(text) -> str:
    return str(text).replace("\r\n", "\n").replace("\r", "\n")


def _number(value):
    """A finite float, or None. float() also takes NumPy and Torch scalars."""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _words(words):
    out = []
    for word in words:
        probability = None
        if isinstance(word, str):
            text = word
        elif isinstance(word, dict):
            text, probability = word.get("text"), word.get("p")
        else:
            text, probability = word
        if not isinstance(text, str):
            raise TypeError("a next word must be a str")
        if probability is None:
            out.append(text)
            continue
        probability = _number(probability)
        if probability is not None:  # NaN: not a word worth showing
            out.append({"text": text, "p": probability})
        if len(out) >= 100:
            break
    return out


def _defines(plugin: Plugin, method: str) -> bool:
    return method in vars(plugin) or getattr(type(plugin), method) is not getattr(Plugin, method)


def handle(plugin: Plugin, message: dict) -> dict:
    """The reply to one request of the host (a message with an "id")."""
    reply = {"jsonrpc": "2.0", "id": message.get("id")}
    method = message.get("method")
    try:
        params = message.get("params") or {}
        if method == "initialize":
            if params.get("protocol") != PROTOCOL:
                reply["error"] = {"code": _FAILED, "message": "unsupported protocol"}
                return reply
            plugin.client = params.get("client") or {}
            plugin.setup(list(params.get("capabilities") or []))
            reply["result"] = {"protocol": PROTOCOL}
        elif method == "next" and _defines(plugin, "next"):
            request = NextRequest(lang=params.get("lang", "zh"),
                                  context=_newlines(params.get("context", "")),
                                  count=int(params.get("count", 5)))
            words = plugin.next(request)
            reply["result"] = None if words is None else {"words": _words(words)}
        elif method == "rank" and _defines(plugin, "rank"):
            candidates = [Candidate(item.get("text", ""), item.get("kind", "word"))
                          for item in params.get("candidates") or []]
            request = RankRequest(scheme=params.get("scheme", "pinyin"),
                                  input=params.get("input", ""),
                                  pinyin=params.get("pinyin", ""),
                                  context=_newlines(params.get("context", "")),
                                  candidates=candidates)
            scores = plugin.rank(request)
            if scores is not None:
                scores = [_number(score) for score in scores]
                if len(scores) != len(candidates):
                    log("rank: %d scores for %d candidates; sent as no opinion"
                        % (len(scores), len(candidates)))
                    scores = None
            reply["result"] = None if scores is None else {"scores": scores}
        else:
            reply["error"] = {"code": _METHOD_NOT_FOUND, "message": "method not found"}
    except Exception as error:  # reported to the host; the plugin keeps running
        traceback.print_exc()
        reply.pop("result", None)
        reply["error"] = {"code": _FAILED, "message": type(error).__name__}
    return reply


def _encode(message: dict) -> bytes:
    line = json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return line.encode("utf-8", "replace") + b"\n"


def run(plugin: Plugin) -> None:
    """Serves the host until it says "shutdown" or closes standard input."""
    reader, writer = claim_stdio()
    try:
        for line in iter(reader.readline, b""):
            try:
                message = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                log("a line from the host is not JSON")
                continue
            if not isinstance(message, dict):
                continue
            if "id" not in message:  # a notification
                if message.get("method") == "shutdown":
                    break
                continue
            data = _encode(handle(plugin, message))
            if len(data) > _MAX_LINE:
                log("a reply over 1 MB was not sent")
                data = _encode({"jsonrpc": "2.0", "id": message["id"],
                                "error": {"code": _FAILED, "message": "reply too long"}})
            try:
                writer.write(data)
                writer.flush()
            except OSError:  # the host is gone
                break
    finally:
        plugin.close()
