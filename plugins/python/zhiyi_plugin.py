# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Helper for Zhiyi IME model plugins, protocol 0 (plugins/docs/protocol.md).

Standard library only, Python 3.8 or newer. Copy this file into your plugin's folder.

    import zhiyi_plugin

    class MyPlugin(zhiyi_plugin.Plugin):
        def setup(self, capabilities):   # import and load your model here
            ...

        def next(self, request):         # next words: best first, or None (no opinion)
            return [zhiyi_plugin.Word("很好", 0.31), zhiyi_plugin.Word("不错")]

        def rank(self, request):         # word choice: one score per word, or None (no opinion)
            return [0.0 for candidate in request.candidates]

        def compose(self, request):      # sentence composition: scores, and/or sentences you write
            return [0.0 for candidate in request.candidates]

    if __name__ == "__main__":
        zhiyi_plugin.run(MyPlugin())

Define only the methods your plugin.json lists under "capabilities".

A scenario with a plugin is served by the plugin alone: the built-in model does not run for it
and is not a fallback. When a method returns None (or fails, or is too slow), word choice and
sentence composition stay in the default (dictionary / frequency) order and no next words are
shown. Word choice also serves English word completion (request.scheme == "english", section 4.3
of plugins/docs/protocol.md): answer None for a scheme you do not support. compose() may also WRITE sentences: return {"scores": [...], "sentences": [("text", score)]}
and put "generate": true in plugin.json (see plugins/docs/protocol.md, 4.4).

Translation and speech recognition (protocol.md, section 7): override
translate(self, request) for "translate". For "voice", plugin.json names the mode and the class must
match it (initialize fails with MODE_MISMATCH otherwise):

    "voice": {"mode": "final"}   override recognize(self, audio): the whole recording, after the
                                 user stopped; return the text (None = nothing heard)
    "voice": {"mode": "stream"}  override feed(self, session, pcm, offset, speaking) (begin, end and
                                 cancel_session are optional) and call session.partial(text)

Load models in setup() for both. raise PluginError(NO_SPEECH) when nothing was said.

The advanced model's functions (Zhiyi 1.9.4 or newer; protocol.md, section 8): override
convert(self, request), correct(self, request) and/or remember(self, request). They write longer
texts, so look at request.cancelled while you do. rank() and next() serve its word choice and next
words too; there request.after holds the text behind the caret.

Requests are handled one at a time, in order. A plugin that mostly waits (for a web service) sets
`parallel = True` in its class: then each capability gets a thread of its own, and a slow convert()
does not hold up rank(). Its methods must be safe to call from several threads.

Standard output belongs to the protocol. run() keeps a private copy of it and points the
process's own standard output at standard error, so that print(), native libraries and child
processes end up in plugin.log instead of breaking the protocol. Anything printed before run()
(while importing a module at the top of your file) is not covered: import heavy libraries in
setup().
"""
import array
import base64
import binascii
import contextlib
import json
import math
import os
import queue
import sys
import tempfile
import threading
import time
import traceback
import wave
from dataclasses import dataclass, field
from typing import Callable, List, Optional

PROTOCOL = 0

_METHOD_NOT_FOUND = -32601
_FAILED = -32000
_MAX_LINE = 1024 * 1024  # the host ends a plugin that writes a longer line

# Error codes a method may answer with: raise PluginError(NO_SPEECH).
NO_SPEECH = -32010       # voice: nothing was said
LANGUAGE = -32011        # voice: the language asked for is not supported
MODE_MISMATCH = -32012   # voice: the class does not match plugin.json's "voice.mode" (initialize)
CANCELLED = -32800       # the host cancelled the request
# A model behind a service: Settings says in words what is wrong (Zhiyi 1.9.4 or newer).
BAD_KEY = -32020         # the key is missing or wrong
UNREACHABLE = -32021     # the service cannot be reached
NO_MODEL = -32022        # the service has no model of that name
LIMIT = -32023           # out of credit, or too many requests

_MAX_TEXT_BYTES = 2047   # a recognised text or a partial is cut to this many UTF-8 bytes (as the host)
_MAX_ITEMS = 100         # a translate request's items
_MAX_ALTERNATIVES = 2
_MAX_POS = 8
_PARTIAL_INTERVAL = 0.1  # seconds between two voice.partial notifications at most


class PluginError(Exception):
    """An error with a code of the protocol, answered as it is (other exceptions answer -32000).
    The message is neither shown nor kept by the host."""

    def __init__(self, code: int, message: str = ""):
        super().__init__(message or str(code))
        self.code = int(code)
        self.message = message or "error"


@dataclass
class Word:
    """A next word (what next() returns): its text and, when known, its probability."""
    text: str
    p: Optional[float] = None   # 0..1; None = unknown (the host's minimum probability does not apply)


@dataclass
class NextRequest:
    lang: str      # "zh" or "en"
    context: str   # the text before the caret (may be empty); line breaks are "\n"
    count: int     # how many words are shown at most (1..10)
    after: str = ""  # the text behind the caret; only when asked for the advanced model


@dataclass
class Candidate:
    text: str
    kind: str      # "word" in rank requests, "sentence" in compose requests


@dataclass
class RankRequest:
    scheme: str    # "pinyin", "wubi" or "english"
    input: str     # the typed code (for "english": the letters typed so far)
    pinyin: str    # its full pinyin ("gong'shi") when known; empty for Wubi and English
    context: str   # the text before the caret (may be empty); line breaks are "\n"
    candidates: List[Candidate] = field(default_factory=list)
    after: str = ""  # the text behind the caret; only when asked for the advanced model

    @property
    def is_english(self) -> bool:
        """English word completion: the candidates are English words that complete or correct
        `input` (kind "word"), `pinyin` is empty."""
        return self.scheme == "english"

    @property
    def texts(self) -> List[str]:
        return [candidate.text for candidate in self.candidates]

    @property
    def syllables(self) -> List[str]:
        """`pinyin` split into syllables (["gong", "shi"]); [] when it is empty. Only an
        approximation for mixed initials and full pinyin."""
        return [syllable for syllable in self.pinyin.split("'") if syllable]


# A compose request has the same fields: scheme is always "pinyin", the candidates are the
# HINTS: 1..16 whole sentences of the default composer (no model scored them), each covering
# the whole input (their kind is "sentence"). 2..16 unless plugin.json says "generate": true.
ComposeRequest = RankRequest


@dataclass
class Sentence:
    """A whole sentence the plugin wrote for the typed pinyin (compose only)."""
    text: str      # 1..64 characters; Zhiyi drops it unless it reads as the typed pinyin
    score: float   # the sum of the characters' ln p; the same scale as the candidates' scores


@dataclass
class TranslateItem:
    text: str      # a candidate word (at most 32 characters)
    source: str    # "zh" or "en"
    target: str    # "en", "ja", "ko", "fr", "de", "es", "ru" or "zh"


@dataclass
class TranslateRequest:
    context: str   # the text before the caret (may be empty); line breaks are "\n"
    items: List[TranslateItem] = field(default_factory=list)   # 1..100, answer in this order
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass
class Translation:
    """One item of translate()'s answer: the gloss, optionally its parts of speech ([("ADJ", 0.6)]
    or [{"tag": "ADJ", "p": 0.6}], at most 8 are read) and up to 2 more senses (str or Translation)."""
    text: str
    pos: Optional[list] = None
    alternatives: Optional[list] = None


@dataclass
class ConvertRequest:
    """A line typed in 混输 (pinyin, English and numbers mixed), to be written as text."""
    scheme: str    # "pinyin", "jyutping" or "english" (nothing Chinese in it)
    script: str    # "hans" (Simplified) or "hant" (Traditional)
    input: str     # "wo jin tian  yao qu  Starbucks": one space between syllables, two where the
                   # user typed a space; a tone, when typed, is a digit ("ni3 hao3"); v is ü
    context: str = ""   # the text before the caret; do not write it again
    after: str = ""     # the text behind the caret
    words: List[str] = field(default_factory=list)   # words of the user's own with these readings
    notes: List[str] = field(default_factory=list)   # the user's notes (记忆), when that is on
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass
class CorrectRequest:
    """A piece of text to set right."""
    script: str
    text: str
    context: str = ""   # before and behind the piece, for reference only
    after: str = ""
    words: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass
class Note:
    id: int              # counts in this request only
    text: str
    locked: bool = False  # may not be changed or deleted


@dataclass
class RememberRequest:
    """What was typed in 混输 lately, and up to 8 notes there are already."""
    text: str
    notes: List[Note] = field(default_factory=list)
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass
class Edit:
    """One change of the notes: Edit("add", text), Edit("change", text, id), Edit("delete", id=id)."""
    op: str
    text: Optional[str] = None
    id: Optional[int] = None


def _wav_folder(data_dir: str) -> str:
    """Where wav_path() writes: <data_dir>/voice-tmp, never the plugin's own folder."""
    base = data_dir or os.path.join(tempfile.gettempdir(), "zhiyi-plugin")
    return os.path.join(base, "voice-tmp")


@contextlib.contextmanager
def _wav_file(data_dir: str, pcm: bytes, sample_rate: int):
    """A temporary .wav of `pcm` (16-bit mono) for engines that read files; removed afterwards."""
    folder = _wav_folder(data_dir)
    os.makedirs(folder, exist_ok=True)
    handle, path = tempfile.mkstemp(prefix="voice-", suffix=".wav", dir=folder)
    try:
        with os.fdopen(handle, "wb") as file, wave.open(file, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(sample_rate)
            out.writeframes(pcm)
        yield path
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _samples_of(pcm: bytes) -> array.array:
    samples = array.array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


@dataclass
class Audio:
    """A whole recording ("voice.mode": "final"): 16 kHz mono signed 16-bit little-endian, from the
    moment the voice key was pressed (silence before speech included)."""
    pcm: bytes
    language: str = "auto"        # "auto", "zh", "en" or "yue" (the user's setting)
    itn: Optional[bool] = None    # numbers as digits; None unless plugin.json says "itn": true
    sample_rate: int = 16000
    reason: str = ""              # "user", "pause" (auto-stop) or "max" (the length limit)
    cancelled: threading.Event = field(default_factory=threading.Event)
    data_dir: str = ""
    # audio.progress(): still working, for a model that takes long. Only shown, it extends no deadline.
    progress: Callable[[], None] = lambda: None

    def samples(self) -> array.array:
        """The samples as array('h')."""
        return _samples_of(self.pcm)

    @property
    def seconds(self) -> float:
        return len(self.pcm) / 2 / self.sample_rate

    def wav_path(self):
        """with audio.wav_path() as path: ... a .wav in the data folder, removed after the block."""
        return _wav_file(self.data_dir, self.pcm, self.sample_rate)


class Session:
    """One recording ("voice.mode": "stream"). `id` is opaque: compare it for equality only."""

    def __init__(self, params: dict, send, data_dir: str = ""):
        self.id = str(params.get("session", ""))
        self.language = params.get("language", "auto")
        self.itn = params.get("itn")
        self.sample_rate = int(params.get("sample_rate", 16000))
        self.max_seconds = params.get("max_seconds")
        self.cancelled = threading.Event()
        self.state = None             # yours
        self.last_partial = None      # the text of the last partial()
        self._send = send
        self._sent_at = None
        self._pcm = bytearray()
        self._data_dir = data_dir

    def partial(self, text: str, stable: Optional[int] = None) -> None:
        """The whole hypothesis so far (a snapshot, not an addition), shown on the voice bar. At most
        one is sent per 100 ms; end() returns the last one by default."""
        text = _cut(str(text))
        self.last_partial = text
        now = time.monotonic()
        if self.cancelled.is_set() or self._send is None:
            return
        if self._sent_at is not None and now - self._sent_at < _PARTIAL_INTERVAL:
            return
        self._sent_at = now
        params = {"session": self.id, "text": text}
        if stable is not None:
            params["stable"] = int(stable)
        self._send({"jsonrpc": "2.0", "method": "voice.partial", "params": params})

    def progress(self) -> None:
        """Still working, for a model that takes long: only shown, it extends no deadline."""
        if self._send is not None:
            self._send({"jsonrpc": "2.0", "method": "voice.progress", "params": {"session": self.id}})

    def samples(self) -> array.array:
        """All the samples received so far, as array('h')."""
        return _samples_of(bytes(self._pcm))

    def wav_path(self):
        return _wav_file(self._data_dir, bytes(self._pcm), self.sample_rate)


class Plugin:
    """Base class: override the methods of the capabilities in plugin.json, and setup and close
    as needed."""

    client: dict = {}  # {"name": "zhiyi", "version": ...}, set before setup()
    # A folder this plugin may write in (caches, logs, user data), set before setup(); "" with an
    # older Zhiyi. Never write into the plugin's own folder: the user's consent covers every file
    # there, and any change means asking the user again.
    data_dir: str = ""
    # True: each capability is served on a thread of its own (see the top of this file).
    parallel: bool = False

    def setup(self, capabilities: List[str]) -> None:
        """Called once, while the host waits for "initialize" (up to 120 s).

        `capabilities` holds what the user lets this plugin do: any of "next", "rank",
        "compose", "translate", "voice", "convert", "correct" and "remember".
        """

    def next(self, request: NextRequest):
        """Words that may come after request.context, best first.

        Each is a Word("text", p) or {"text": ..., "p": ...}, p the probability 0..1 or left out
        when unknown (the host drops words with a p under the user's minimum, 0.001 by default; a
        word without p is not filtered). A plain str and a (text, p) tuple are taken too. Whatever
        you return, the helper puts objects on the wire: {"words": [{"text": ..., "p": ...}]}.
        [] and None both mean "show none": the built-in model is not a fallback for a scenario
        served by a plugin. When something went wrong (no connection), raise instead.
        """
        raise NotImplementedError

    def rank(self, request: RankRequest):
        """Word choice: one score per dictionary word, higher is better (logits or ln p), in
        the same order. The candidates are words that cover the whole input (kind "word").

        None means "no opinion": the default (dictionary) order stays. A None entry means no
        opinion on that candidate, and only candidates with a score can then be moved to the
        first place. Word choice only reorders the words; it cannot add one. "No opinion" is kept
        for this input: when something went wrong (no connection), raise instead.

        Score at least two words. For the advanced model the scores are averaged with another
        model's over the words both scored: a single score says nothing there. To pick just one,
        answer [-5, 0, -5], not [None, 0, None].

        English: the same method is asked to order English word completions, with
        request.scheme == "english", request.input the typed letters, request.pinyin empty and the
        candidates English words (kind "word"). Every candidate that has a score is put in front
        in score order (best first), the others keep their order behind them. A plugin that cannot
        say anything about a scheme answers None (or a None entry) for it; the built-in model is
        never asked instead.
        """
        raise NotImplementedError

    def compose(self, request: ComposeRequest):
        """Sentence composition (pinyin only). The candidates are HINTS: whole sentences the
        default composer made for the typed pinyin (kind "sentence", 1..16; no model scored them).
        Return one of

        * None: no opinion, the default order stays;
        * a list of scores, one per candidate in the same order (higher is better; a None entry
          means no opinion on that sentence, and it then goes after the scored ones);
        * a dict {"scores": [...], "sentences": [...]}: either member may be left out. Each item
          of "sentences" is a sentence YOU wrote for the whole input: ("text", score), a Sentence
          or {"text": ..., "score": ...}. Zhiyi shows it only when every character reads as the
          typed pinyin, and orders it together with the hints by score. At most 16 are sent,
          1..64 characters each; list the best first. Needs "generate": true in plugin.json only
          to be asked when the composer made a single sentence.

        All sentences have the same pinyin, so give the SUM of the token log-probabilities
        (no length normalisation), the same scale for scores and sentences.
        """
        raise NotImplementedError

    def translate(self, request: TranslateRequest):
        """Glosses for request.items, a list of the same length and order: a str, a Translation or
        None. None means "this word has no translation into that language" for sure; a passing
        failure (a network error, a rate limit) must raise instead, so that it is asked again."""
        raise NotImplementedError

    def convert(self, request: ConvertRequest):
        """混输: the text the line request.input stands for (a str of 1..1024 characters, no line
        breaks), without request.context. Keep English, numbers and code as they are. None, or an
        exception: Zhiyi keeps the sentence of its own composer."""
        raise NotImplementedError

    def correct(self, request: CorrectRequest):
        """改错: the whole piece set right (a str of 1..2048 characters), or None when nothing needs
        changing. Zhiyi shows the changes, and the user decides."""
        raise NotImplementedError

    def remember(self, request: RememberRequest):
        """自动记忆: a list of Edit (or {"op": ..., "id": ..., "text": ...}), at most 16; [] or None for
        nothing to note. A text has 4..256 characters. Zhiyi checks each edit and may drop it."""
        raise NotImplementedError

    def recognize(self, audio: Audio):
        """"voice.mode": "final". The text of the whole recording (str), or None for nothing.
        raise PluginError(NO_SPEECH) when nothing was said."""
        raise NotImplementedError

    def begin(self, session: Session) -> None:
        """"voice.mode": "stream", optional: a recording starts. Keep it light (the model is loaded
        in setup())."""

    def feed(self, session: Session, pcm: bytes, offset: int, speaking: bool) -> None:
        """"voice.mode": "stream": about 100 ms of audio (no fixed size); `offset` is the index of
        its first sample in the recording, `speaking` the host's voice detection for its end. Call
        session.partial(text) when the hypothesis changes."""
        raise NotImplementedError

    def end(self, session: Session):
        """"voice.mode": "stream", optional: the recording ended; return the final text. None
        makes Zhiyi take the last partial."""
        return session.last_partial

    def cancel_session(self, session: Session) -> None:
        """"voice.mode": "stream", optional: the user cancelled (session.cancelled is set)."""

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


def _word_parts(word):
    """(text, p) of one thing next() returned: a str, a Word, a dict or a (text, p) pair."""
    if isinstance(word, str):
        return word, None
    if isinstance(word, Word):
        return word.text, word.p
    if isinstance(word, dict):
        return word.get("text"), word.get("p")
    text, probability = word
    return text, probability


def _words(words):
    """The wire form of next words: a list of {"text": ..., "p": ...} objects ("p" only when it
    is known; a word whose p is not a finite number is dropped)."""
    out = []
    for word in words:
        text, probability = _word_parts(word)
        if not isinstance(text, str):
            raise TypeError("a next word must be a str")
        if probability is None:
            out.append({"text": text})
        else:
            probability = _number(probability)
            if probability is not None:  # NaN: not a word worth showing
                out.append({"text": text, "p": probability})
        if len(out) >= 100:
            break
    return out


_MAX_SENTENCES = 16     # the host reads at most this many
_MAX_SENTENCE_CHARS = 64


def _clean_scores(method: str, scores, count: int):
    """A list with one finite number or None per candidate, or None when it cannot be one."""
    if scores is None:
        return None
    scores = [_number(score) for score in scores]
    if len(scores) != count:
        log("%s: %d scores for %d candidates; the scores are left out"
            % (method, len(scores), count))
        return None
    return scores


def _refused_char(c: str) -> bool:
    """A character the host refuses in a next word or a written sentence: C0 and C1 controls, DEL,
    U+2028/2029 and the bidirectional controls (server/src/plugin_text.cc, refused_char)."""
    o = ord(c)
    return (o < 0x20 or 0x7F <= o <= 0x9F or o in (0x2028, 0x2029, 0x061C, 0x200E, 0x200F)
            or 0x202A <= o <= 0x202E or 0x2066 <= o <= 0x2069)


def _invisible_char(c: str) -> bool:
    """A character that shows nothing: text made only of these is blank to the host (invisible_char)."""
    o = ord(c)
    return (o in (0x20, 0xA0, 0xAD, 0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180E, 0x202F, 0x205F,
                  0x3000, 0x3164, 0xFEFF, 0xFFA0)
            or 0x2000 <= o <= 0x200F or 0x2060 <= o <= 0x206F or 0xFE00 <= o <= 0xFE0F
            or 0xFFF9 <= o <= 0xFFFB or 0xE0000 <= o <= 0xE01EF)


def _bad_text(text: str) -> bool:
    """Outside 1..64 characters, with a character the host refuses, or nothing visible."""
    if not 1 <= len(text) <= _MAX_SENTENCE_CHARS:
        return True
    return any(_refused_char(c) for c in text) or all(_invisible_char(c) for c in text)


def _sentences(items) -> list:
    """The sentences a compose method wrote, as the host takes them: at most 16, finite scores,
    1..64 characters, no control or bidirectional characters, something visible, no repeats. Bad ones are dropped (and logged)."""
    out, seen = [], set()
    for item in items:
        if isinstance(item, Sentence):
            text, score = item.text, item.score
        elif isinstance(item, dict):
            text, score = item.get("text"), item.get("score")
        else:
            try:
                text, score = item
            except (TypeError, ValueError):
                log("compose: a sentence was dropped (not a pair)")  # never the text: it was typed
                continue
        number = not isinstance(score, bool) and hasattr(score, "__float__")  # NumPy scalars too
        score = _number(score) if number else None
        if not isinstance(text, str) or score is None or _bad_text(text) or text in seen:
            log("compose: a sentence was dropped (text, score, length or repeat)")
            continue
        seen.add(text)
        out.append({"text": text, "score": score})
        if len(out) >= _MAX_SENTENCES:
            break
    return out


def _composed(scores, candidates: int):
    """The result of a compose request: {"scores"?, "sentences"?}, or None for no opinion."""
    sentences = []
    if isinstance(scores, dict):
        sentences = _sentences(scores.get("sentences") or [])
        scores = scores.get("scores")
    scores = _clean_scores("compose", scores, candidates)
    result = {}
    if scores is not None:
        result["scores"] = scores
    if sentences:
        result["sentences"] = sentences
    return result or None


def _scored(plugin: Plugin, method: str, params: dict):
    """The result of a rank or compose request: {"scores": [...]} (compose: also "sentences"),
    or None for no opinion."""
    candidates = [Candidate(item.get("text", ""), item.get("kind", "word"))
                  for item in params.get("candidates") or []]
    request = RankRequest(scheme=params.get("scheme", "pinyin"),
                          input=params.get("input", ""),
                          pinyin=params.get("pinyin", ""),
                          context=_newlines(params.get("context", "")),
                          candidates=candidates,
                          after=_newlines(params.get("after", "")))
    answer = getattr(plugin, method)(request)
    if method == "compose":
        return _composed(answer, len(candidates))
    scores = _clean_scores(method, answer, len(candidates))
    return None if scores is None else {"scores": scores}


def _defines(plugin: Plugin, method: str) -> bool:
    return method in vars(plugin) or getattr(type(plugin), method) is not getattr(Plugin, method)


def voice_mode(plugin: Plugin) -> Optional[str]:
    """The voice mode a Plugin subclass is written for: "final" (it overrides recognize), "stream"
    (it overrides feed), "both" (an error) or None (no voice)."""
    final, stream = _defines(plugin, "recognize"), _defines(plugin, "feed")
    if final and stream:
        return "both"
    return "final" if final else "stream" if stream else None


def _cut(text: str, limit: int = _MAX_TEXT_BYTES) -> str:
    """`text` cut to `limit` UTF-8 bytes at a code point."""
    data = text.encode("utf-8", "replace")
    if len(data) <= limit:
        return text
    return data[:limit].decode("utf-8", "ignore")


def _pcm(params: dict) -> bytes:
    """The audio of a voice message: base64 of s16le, an even number of bytes."""
    try:
        pcm = base64.b64decode(params.get("pcm") or "", validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise PluginError(_FAILED, "pcm is not base64")
    if len(pcm) % 2:
        raise PluginError(_FAILED, "pcm is not 16-bit")
    return pcm


def _recognized(text) -> dict:
    return {"text": "" if text is None else _cut(str(text))}


def _recognize(plugin: Plugin, params: dict, cancelled: threading.Event, progress) -> dict:
    pcm = _pcm(params)
    if params.get("samples") != len(pcm) // 2:
        raise PluginError(_FAILED, "the number of samples does not match")
    itn = params.get("itn")
    audio = Audio(pcm=pcm, language=params.get("language", "auto"),
                  itn=itn if isinstance(itn, bool) else None,
                  sample_rate=int(params.get("sample_rate", 16000)), reason=params.get("reason", ""),
                  cancelled=cancelled, data_dir=plugin.data_dir, progress=progress)
    return _recognized(plugin.recognize(audio))


def _pos(items) -> list:
    out = []
    for item in list(items or [])[:_MAX_POS]:
        tag, p = (item.get("tag"), item.get("p")) if isinstance(item, dict) else item
        out.append({"tag": str(tag), "p": _number(p) or 0.0})
    return out


def _translation(item, alternatives=True):
    """The wire form of one gloss: a str, an object or None."""
    if item is None or isinstance(item, str):
        return item
    if isinstance(item, dict):
        item = Translation(item.get("text"), item.get("pos"), item.get("alternatives"))
    if not isinstance(item, Translation) or not isinstance(item.text, str):
        raise TypeError("a translation must be a str, a Translation or None")
    out = {"text": item.text}
    if item.pos:
        out["pos"] = _pos(item.pos)
    if alternatives and item.alternatives:
        more = [_translation(Translation(a) if isinstance(a, str) else a, False)
                for a in list(item.alternatives)[:_MAX_ALTERNATIVES]]
        out["alternatives"] = [a if isinstance(a, dict) else {"text": a} for a in more if a]
    return out if len(out) > 1 else item.text


def _translate(plugin: Plugin, params: dict, cancelled: threading.Event) -> dict:
    items = [TranslateItem(item.get("text", ""), item.get("source", "zh"), item.get("target", "en"))
             for item in (params.get("items") or [])[:_MAX_ITEMS]]
    answer = plugin.translate(TranslateRequest(context=_newlines(params.get("context", "")),
                                               items=items, cancelled=cancelled))
    if answer is None or len(answer) != len(items):
        # A wrong length is a failure, not "no translation" (that is a None per item).
        raise PluginError(_FAILED, "translate must answer one item per item")
    return {"translations": [_translation(item) for item in answer]}


def _around(params: dict, cancelled: threading.Event) -> dict:
    """The members ConvertRequest and CorrectRequest have in common."""
    return {"script": params.get("script", "hans"), "context": _newlines(params.get("context", "")),
            "after": _newlines(params.get("after", "")), "words": list(params.get("words") or []),
            "notes": list(params.get("notes") or []), "cancelled": cancelled}


def _written(text):
    """The result of convert and correct: {"text": ...} or None."""
    if text is None:
        return None
    if not isinstance(text, str):
        raise TypeError("the text must be a str or None")
    return {"text": text}


def _convert(plugin: Plugin, params: dict, cancelled: threading.Event):
    return _written(plugin.convert(ConvertRequest(
        scheme=params.get("scheme", "pinyin"), input=params.get("input", ""), **_around(params, cancelled))))


def _correct(plugin: Plugin, params: dict, cancelled: threading.Event):
    return _written(plugin.correct(CorrectRequest(
        text=_newlines(params.get("text", "")), **_around(params, cancelled))))


def _edit(edit) -> dict:
    """The wire form of one change of the notes."""
    if isinstance(edit, dict):
        edit = Edit(edit.get("op"), edit.get("text"), edit.get("id"))
    if not isinstance(edit, Edit):
        raise TypeError("an edit must be an Edit or a dict")
    out = {"op": edit.op}
    if edit.id is not None:
        out["id"] = edit.id
    if edit.text is not None:
        out["text"] = edit.text
    return out


def _remember(plugin: Plugin, params: dict, cancelled: threading.Event) -> dict:
    notes = [Note(note.get("id"), note.get("text", ""), bool(note.get("locked", False)))
             for note in params.get("notes") or []]
    edits = plugin.remember(RememberRequest(text=_newlines(params.get("text", "")), notes=notes,
                                            cancelled=cancelled))
    return {"edits": [_edit(edit) for edit in edits or []]}


# The methods that see `cancelled`; the others are never cancelled by the host.
_CANCELLABLE = {"translate": _translate, "convert": _convert, "correct": _correct, "remember": _remember}


def _sessions(plugin: Plugin) -> dict:
    """The stream state kept on the plugin: the current session and its counters."""
    state = vars(plugin).get("_zhiyi_voice")
    if state is None:
        state = {"session": None, "samples": 0, "error": None}
        plugin._zhiyi_voice = state
    return state


def _begin(plugin: Plugin, params: dict, send) -> dict:
    state = _sessions(plugin)
    session = Session(params, send, plugin.data_dir)
    state["session"], state["samples"], state["error"] = session, 0, None
    plugin.begin(session)
    return {}


def _end(plugin: Plugin, params: dict) -> dict:
    state = _sessions(plugin)
    session = state["session"]
    if session is None or session.id != str(params.get("session", "")):
        raise PluginError(_FAILED, "unknown session")
    try:
        if state["error"] is not None:
            raise state["error"]
        if params.get("total_samples") != state["samples"]:
            raise PluginError(_FAILED, "audio was lost")
        text = plugin.end(session)
    finally:
        state["session"] = None
    return {"text": None if text is None else _cut(str(text))}


def _log_failure(error: Exception) -> None:
    """Where it failed, without the exception's message: that may hold what was typed."""
    log("%s (its message is left out)\n%s" % (type(error).__name__, "".join(traceback.format_tb(error.__traceback__))))


def handle_notification(plugin: Plugin, message: dict, send=None) -> None:
    """A message of the host without an "id": voice.audio and voice.cancel ("stream" plugins).
    "cancel" is for run(), which knows the requests that are not answered yet."""
    method = message.get("method")
    params = message.get("params") or {}
    if method not in ("voice.audio", "voice.cancel") or not _defines(plugin, "feed"):
        return
    state = _sessions(plugin)
    session = state["session"]
    if session is None or session.id != str(params.get("session", "")):
        return  # another (an older) session's
    try:
        if method == "voice.cancel":
            state["session"] = None
            session.cancelled.set()
            plugin.cancel_session(session)
            return
        if state["error"] is not None:
            return  # feed() failed: voice.end says so
        pcm = _pcm(params)
        session._pcm += pcm
        state["samples"] += len(pcm) // 2
        plugin.feed(session, pcm, int(params.get("offset", 0)), bool(params.get("speaking", False)))
    except Exception as error:
        _log_failure(error)
        state["error"] = error if isinstance(error, PluginError) else PluginError(_FAILED, "feed failed")


def handle(plugin: Plugin, message: dict, send=None, cancelled=None) -> dict:
    """The reply to one request of the host (a message with an "id"). `send` writes a notification
    (voice.partial) to the host; `cancelled` is the Event the request's method gets."""
    if cancelled is None:
        cancelled = threading.Event()
    reply = {"jsonrpc": "2.0", "id": message.get("id")}
    method = message.get("method")
    try:
        params = message.get("params") or {}
        if method == "initialize":
            if params.get("protocol") != PROTOCOL:
                reply["error"] = {"code": _FAILED, "message": "unsupported protocol"}
                return reply
            capabilities = list(params.get("capabilities") or [])
            mode = voice_mode(plugin)
            if "voice" in capabilities and mode != params.get("voice_mode"):
                log("the class is written for voice mode %s, plugin.json says %s"
                    % (mode, params.get("voice_mode")))
                reply["error"] = {"code": MODE_MISMATCH, "message": "voice mode mismatch"}
                return reply
            if mode == "both":
                log("both recognize and feed are overridden: voice needs one of them")
            plugin.client = params.get("client") or {}
            plugin.data_dir = params.get("data_dir") or ""
            plugin.setup(capabilities)
            reply["result"] = {"protocol": PROTOCOL}
        elif method == "next" and _defines(plugin, "next"):
            request = NextRequest(lang=params.get("lang", "zh"),
                                  context=_newlines(params.get("context", "")),
                                  count=int(params.get("count", 5)),
                                  after=_newlines(params.get("after", "")))
            words = plugin.next(request)
            reply["result"] = None if words is None else {"words": _words(words)}
        elif method in ("rank", "compose") and _defines(plugin, method):
            reply["result"] = _scored(plugin, method, params)
        elif method in _CANCELLABLE and _defines(plugin, method):
            reply["result"] = _CANCELLABLE[method](plugin, params, cancelled)
        elif method == "voice.recognize" and voice_mode(plugin) == "final":
            def progress():
                if send is not None:
                    send({"jsonrpc": "2.0", "method": "voice.progress", "params": {"id": message.get("id")}})
            reply["result"] = _recognize(plugin, params, cancelled, progress)
        elif method == "voice.begin" and voice_mode(plugin) == "stream":
            reply["result"] = _begin(plugin, params, send)
        elif method == "voice.end" and voice_mode(plugin) == "stream":
            reply["result"] = _end(plugin, params)
        else:
            reply["error"] = {"code": _METHOD_NOT_FOUND, "message": "method not found"}
    except PluginError as error:
        reply.pop("result", None)
        reply["error"] = {"code": error.code, "message": error.message}
    except Exception as error:  # reported to the host; the plugin keeps running
        if method == "initialize":
            traceback.print_exc()
        else:
            _log_failure(error)
        reply.pop("result", None)
        reply["error"] = {"code": _FAILED, "message": type(error).__name__}
    return reply


def _encode(message: dict) -> bytes:
    line = json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return line.encode("utf-8", "replace") + b"\n"


def run(plugin: Plugin) -> None:
    """Serves the host until it says "shutdown" or closes standard input. Lines from the host have
    no length limit (a whole recording is one line of up to about 12.2 MiB).

    A thread reads all the time, so that "cancel" gets through while a request is being worked on:
    it sets the request's `cancelled` and answers it at once; what the method returns later is
    dropped. A request cancelled before its turn never reaches the method."""
    reader, writer = claim_stdio()
    lock = threading.Lock()
    messages = queue.Queue()  # from the reader; None = the end
    waiting = {}              # id -> the `cancelled` Event of each request not answered yet

    def send(message: dict) -> bool:
        data = _encode(message)
        if len(data) > _MAX_LINE:
            return False
        try:
            with lock:
                writer.write(data)
                writer.flush()
            return True
        except OSError:  # the host is gone
            return False

    def read() -> None:
        for line in iter(reader.readline, b""):
            try:
                message = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                log("a line from the host is not JSON")
                continue
            if not isinstance(message, dict):
                continue
            method, params = message.get("method"), message.get("params") or {}
            if "id" in message:
                waiting[message["id"]] = threading.Event()
            elif method == "shutdown":
                break
            elif method == "cancel":
                cancelled = waiting.pop(params.get("id"), None)
                if cancelled is not None:  # else it is answered already
                    cancelled.set()
                    send({"jsonrpc": "2.0", "id": params["id"],
                          "error": {"code": CANCELLED, "message": "cancelled"}})
                continue
            elif method == "voice.cancel":  # seen by a feed() or end() at work, too
                session = _sessions(plugin)["session"]
                if session is not None and session.id == str(params.get("session", "")):
                    session.cancelled.set()
            messages.put(message)
        for cancelled in list(waiting.values()):  # nobody waits for them any more
            cancelled.set()
        messages.put(None)

    def work(message: dict) -> None:
        if "id" not in message:
            handle_notification(plugin, message, send)
            return
        cancelled = waiting.get(message["id"])
        if cancelled is None:
            return  # cancelled before its turn
        reply = handle(plugin, message, send, cancelled)
        if len(_encode(reply)) > _MAX_LINE:
            log("a reply over 1 MB was not sent")
            reply = {"jsonrpc": "2.0", "id": message["id"],
                     "error": {"code": _FAILED, "message": "reply too long"}}
        if waiting.pop(message["id"], None) is not None:  # else cancelled meanwhile, and answered
            send(reply)

    def work_through(own: queue.Queue) -> None:
        for message in iter(own.get, None):
            work(message)

    workers = {}  # with plugin.parallel: capability -> (its messages, its thread)
    threading.Thread(target=read, daemon=True).start()
    try:
        for message in iter(messages.get, None):
            if not plugin.parallel or message.get("method") == "initialize":
                work(message)
                continue
            capability = str(message.get("method")).split(".")[0]  # all of voice.* in order
            if capability not in workers:
                own = queue.Queue()
                thread = threading.Thread(target=work_through, args=(own,), daemon=True)
                workers[capability] = (own, thread)
                thread.start()
            workers[capability][0].put(message)
        for own, _ in workers.values():
            own.put(None)
        for _, thread in workers.values():
            thread.join(1.0)  # the host waits about 2 s in all
    finally:
        plugin.close()
