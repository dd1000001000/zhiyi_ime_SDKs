# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Next words, word choice and sentence composition learned from your own texts. Standard library only, offline.

Put UTF-8 (or GB18030) .txt files you may use into the texts\\ folder of this plugin's data folder,
%LOCALAPPDATA%\\zhiyi\\plugin-data\\my-text-bigram\\texts\\ (make it), and click "Reload" in Settings.
Texts there need no new confirmation: the data folder is not part of the plugin. While it is missing,
the packaged texts\\sample.txt is read. Editing files in the plugin's own folder (texts\\ there
included) changes the plugin, so Settings asks for the confirmation again at "Reload".
MY_TEXT_DIR (plugin.json "env") names another folder.

This is a counting model, not a neural network: it shows the protocol, and it only speaks up
where your texts have something to say.
"""
import codecs
import collections
import math
import os
import re
import sys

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
        if sys.platform == "darwin" and name.startswith("._"):
            continue  # macOS metadata beside a file on some disks, not text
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
    def texts_folder(self):
        """texts\\ in the data folder when it is there (the user's texts: no new confirmation when
        they change), else the packaged texts\\ (relative: the plugin's folder)."""
        if self.data_dir:
            mine = os.path.join(self.data_dir, "texts")
            if os.path.isdir(mine):
                return mine
        return "texts"

    def setup(self, capabilities):
        folder = os.environ.get("MY_TEXT_DIR") or self.texts_folder()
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
        seen at all. One character alone says too little to show next words."""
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
            words.append(zhiyi_plugin.Word(word, times / total))
        return words

    def next_english(self, request):
        words = ENGLISH.findall(request.context)
        counts = self.english.get(words[-1].lower()) if words else None
        if not counts:
            return None
        total = sum(counts.values())
        return [zhiyi_plugin.Word(word, times / total) for word, times in counts.most_common(request.count)]

    # --- word choice ---

    def rank(self, request):
        if request.is_english:
            return self.rank_english(request)
        if request.scheme not in ("pinyin", "wubi"):
            return None  # a scheme this plugin does not know: no opinion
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
        # nothing apart: then the default (dictionary) order stays untouched.
        if max(scores) - min(scores) <= 0.0:
            return None
        return scores

    def rank_english(self, request):
        """English word completion: the candidates complete the letters being typed; a word that
        followed the word before the caret in your texts goes first, the others stay behind it in
        their (word frequency) order."""
        words = ENGLISH.findall(request.context)
        counts = self.english.get(words[-1].lower()) if words else None
        if not counts:
            return None
        scores = [math.log1p(counts[c.text]) if counts[c.text] else None for c in request.candidates]
        # A candidate without a score has no opinion: it is not put in front of a scored one.
        return scores if any(score is not None for score in scores) else None

    # --- sentence composition ---

    def compose(self, request):
        """Whole sentences with the same pinyin: the sentence whose neighbouring characters
        were seen together most often in your texts goes first."""
        tail = re.search(CHINESE.pattern + "$", request.context)
        before = tail.group()[-1:] if tail else ""
        scores = []
        for candidate in request.candidates:
            text = before + candidate.text
            score = sum(math.log1p(self.text.count(text[i:i + 2])) for i in range(len(text) - 1))
            scores.append(score)
        if max(scores) - min(scores) <= 0.0:
            return None
        return scores


if __name__ == "__main__":
    zhiyi_plugin.run(Bigram())
