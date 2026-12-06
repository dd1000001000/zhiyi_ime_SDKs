# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Next words and word choice learned from your own texts. Standard library only, offline.

Put UTF-8 (or GB18030) .txt files you may use into texts\\ and click "Reload" in Settings.
MY_TEXT_DIR (plugin.json "env") names another folder.

This is a counting model, not a neural network: it shows the protocol, and it only speaks up
where your texts have something to say.
"""
import codecs
import collections
import math
import os
import re

import zhiyi_plugin

MAX_BYTES = 2 * 1024 * 1024  # of text read; the index below takes about 100 bytes a character
CHINESE = re.compile("[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]+")
ENGLISH = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)*")
SENTENCE_END = re.compile(r"[.!?;。！？；\n]")


def read_texts(folder):
    texts, left = [], MAX_BYTES
    if not os.path.isdir(folder):
        return texts
    for name in sorted(os.listdir(folder)):
        if left <= 0 or not name.lower().endswith(".txt"):
            continue
        with open(os.path.join(folder, name), "rb") as file:
            data = file.read(left)
            cut = bool(file.read(1))  # by the cap, maybe inside a character
        left -= len(data)
        try:
            # Not final: the half of a cut character is left out instead of failing.
            texts.append(codecs.getincrementaldecoder("utf-8-sig")().decode(data, not cut))
        except UnicodeDecodeError:
            texts.append(data.decode("gb18030", "replace"))
    return texts


class Bigram(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        folder = os.environ.get("MY_TEXT_DIR") or "texts"  # relative: the plugin's folder
        texts = read_texts(folder)
        self.text = "\n".join(texts)
        # After one, two or three Chinese characters: which character follows, how often.
        self.chinese = collections.defaultdict(collections.Counter)
        for run in CHINESE.findall(self.text):
            for end in range(1, len(run)):
                for size in range(1, min(3, end) + 1):
                    self.chinese[run[end - size:end]][run[end]] += 1
        # After an English word: which word follows.
        self.english = collections.defaultdict(collections.Counter)
        for sentence in SENTENCE_END.split(self.text):
            words = ENGLISH.findall(sentence)
            for before, after in zip(words, words[1:]):
                self.english[before.lower()][after] += 1
        zhiyi_plugin.log("read %d files, %d characters" % (len(texts), len(self.text)))

    # --- next words ---

    def next(self, request):
        if request.lang == "en":
            return self.next_english(request)
        return self.next_chinese(request)

    def following(self, before):
        """The characters seen after the longest ending of `before` (3 or 2 characters) that was
        seen at all. One character alone says too little to replace the built-in model's words."""
        for size in (3, 2):
            counts = self.chinese.get(before[-size:]) if len(before) >= size else None
            if counts:
                return counts
        return None

    def next_chinese(self, request):
        tail = re.search(CHINESE.pattern + "$", request.context)
        if not tail:
            return None  # after punctuation or nothing: no opinion
        # (a single character before the caret: following() finds nothing)
        before = tail.group()[-3:]
        counts = self.following(before)
        if not counts:
            return None
        total = sum(counts.values())
        words = []
        for first, times in counts.most_common(request.count):
            word = first
            # Grown while one continuation clearly dominates: "天" becomes "天气".
            while len(word) < 4:
                more = self.following((before + word)[-3:])
                if not more:
                    break
                character, often = more.most_common(1)[0]
                if often < 2 or often < 0.7 * sum(more.values()):
                    break
                word += character
            words.append((word, times / total))
        return words

    def next_english(self, request):
        words = ENGLISH.findall(request.context)
        counts = self.english.get(words[-1].lower()) if words else None
        if not counts:
            return None
        total = sum(counts.values())
        return [(word, times / total) for word, times in counts.most_common(request.count)]

    # --- word choice ---

    def rank(self, request):
        tail = re.search(CHINESE.pattern + "$", request.context)
        before = tail.group()[-2:] if tail else ""
        scores = []
        for candidate in request.candidates:
            score = 0.1 * math.log1p(self.text.count(candidate.text))
            if before:
                score += math.log1p(self.text.count(before[-1] + candidate.text))
            if len(before) == 2:
                score += 2.0 * math.log1p(self.text.count(before + candidate.text))
            scores.append(score)
        # Every candidate gets a score (only scored ones can win), unless the texts tell
        # nothing apart: then the built-in order stays untouched.
        if max(scores) - min(scores) <= 0.0:
            return None
        return scores


if __name__ == "__main__":
    zhiyi_plugin.run(Bigram())
