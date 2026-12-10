# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""A starting point for your own plugin. Replace the methods with your model.

选了插件的场景完全由插件负责，知意内置模型不参与，也不会在插件答不上来时顶上：
选词、组句答不上来（返回 None）时保持默认的词库顺序，联想返回 None 或空列表时不显示联想。

下面所有的规则和数字都是**占位示例**，不是真的模型：换成你自己的模型再用，别原样上线。

选词（rank）的示例规则：上文里已经写过的词优先（名字、术语常常重复出现）。选词只重排词，不能加词。
  同一个 rank 也负责英文单词补全（request.scheme == "english"：request.input 是打的字母，request.pinyin 为空，
  候选是英文单词）；这里的示例是上文里出现过的单词优先。不会处理的 scheme 就返回 None（没有意见），
  知意不会改用内置模型。
组句（compose）有两种做法，这里都演示：
  * 挑：对默认组句器给的句子（request.candidates，只是提示）打分，上文里出现过的片段多的句子优先；
  * 写：用一个很小的词表（PHRASES）把全拼贪心地拼成整句，放进答复的 sentences。
    知意会检查每个字读起来是不是输入的拼音，对不上的句子直接丢掉，所以这里不用操心读音以外的事。
    plugin.json 里 "generate": true，表示“只有一个提示句时也来问我”。
    提示的分数和你写的句子的分数要在**同一个刻度**上（真模型：同一个模型给的、每个字的对数概率之和）。
    没有分数的提示总排在有分数的后面，所以只返回 sentences 会让你写的句子排在所有提示前面；这里的示例
    给每个提示都打分，并且让自己写的句子低于所有提示（占位刻度，只为了原样复制出去也不会抢第一），
    也不重复默认组句器已经给出的句子。
联想（next）只返回 None，即这个场景什么都不显示；要联想就返回词表：每项是 {"text": 词, "p": 概率}，
p（0~1）不知道就不写，如 [{"text": "很好", "p": 0.31}, {"text": "不错"}]（Word("很好", 0.31) 也行）。
"""
import re

import zhiyi_plugin

# 音节 -> 词。真正的模型当然不会用词表；这只是说明“插件自己写句子”。
PHRASES = {
    ("jin", "tian"): "今天",
    ("tian", "qi"): "天气",
    ("ming", "tian"): "明天",
    ("ni", "hao"): "你好",
    ("zhong", "guo"): "中国",
    ("wo",): "我",
    ("ni",): "你",
    ("hen",): "很",
    ("hao",): "好",
}
LONGEST = max(len(key) for key in PHRASES)


def generate(syllables):
    """Greedy longest match over the syllables; None unless every syllable is covered."""
    out, at = [], 0
    while at < len(syllables):
        for size in range(min(LONGEST, len(syllables) - at), 0, -1):
            word = PHRASES.get(tuple(syllables[at:at + size]))
            if word:
                out.append(word)
                at += size
                break
        else:
            return None
    return "".join(out) or None


class MyPlugin(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        # Load your model here (import heavy libraries here too, not at the top of the file).
        zhiyi_plugin.log("started for", ", ".join(capabilities))

    def next(self, request):
        # request.lang, request.context, request.count
        # return [{"text": "很好", "p": 0.31}, {"text": "不错"}]   ("p" is optional: 0..1)
        return None  # no next words

    def rank(self, request):
        # request.scheme ("pinyin", "wubi" or "english"), request.input, request.pinyin (empty for
        # wubi and english), request.context, request.candidates
        if request.is_english:
            # English word completion: request.input is the letters typed so far, the candidates
            # are words that complete (or correct) them. Placeholder rule: a word already written
            # in the context first.
            seen = set(re.findall(r"[a-z']+", request.context.lower()))
            scores = [1.0 if len(c.text) > 1 and c.text.lower() in seen else 0.0
                      for c in request.candidates]
        elif request.scheme in ("pinyin", "wubi"):
            scores = [1.0 if len(c.text) > 1 and c.text in request.context else 0.0
                      for c in request.candidates]
        else:
            return None  # a scheme this plugin does not know: no opinion
        # Nothing to say: the default (dictionary / word-frequency) order stays.
        return scores if any(scores) else None

    def compose(self, request):
        # request.input, request.pinyin, request.syllables, request.context, request.candidates:
        # 1..16 hints, whole sentences with the same pinyin from the default composer.
        # Score each as a whole (a real model: the SUM of the token log-probabilities, no length
        # normalisation; scores and sentences share one scale).
        scores = [float(sum(1 for size in (2, 3, 4)
                            for start in range(len(c.text) - size + 1)
                            if c.text[start:start + size] in request.context))
                  for c in request.candidates]
        # A sentence of your own. Zhiyi drops it unless every character reads as the typed pinyin.
        # Not one the composer already gave: that is a hint, and it has its score above.
        sentence = generate(request.syllables)
        if sentence and sentence not in request.texts:
            # The hints are scored too (ties keep the composer's order): hints without a score go
            # behind every scored sentence, which would put this one in front of all of them. The
            # placeholder scale here is "counts", so its sentence gets less than any hint; with a
            # real model both come from the same model and the scores simply compare.
            return {"scores": scores, "sentences": [(sentence, min(scores) - 1.0)]}
        if len(set(scores)) > 1:
            return {"scores": scores}
        return None  # no opinion, the default order stays


if __name__ == "__main__":
    zhiyi_plugin.run(MyPlugin())
