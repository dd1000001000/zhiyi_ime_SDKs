# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""A starting point for your own plugin. Replace the two methods with your model.

选词（rank）的示例规则：上文里已经写过的词优先（名字、术语常常重复出现）。
联想（next）只返回 None，即“没有意见”，仍用内置模型。
"""
import zhiyi_plugin


class MyPlugin(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        # Load your model here (import heavy libraries here too, not at the top of the file).
        zhiyi_plugin.log("started for", ", ".join(capabilities))

    def next(self, request):
        # request.lang, request.context, request.count
        # return ["很好", ("不错", 0.12)]
        return None

    def rank(self, request):
        # request.scheme, request.input, request.pinyin, request.context, request.candidates
        scores = [1.0 if len(c.text) > 1 and c.text in request.context else 0.0
                  for c in request.candidates]
        # Nothing to say: leave the built-in order alone.
        return scores if any(scores) else None


if __name__ == "__main__":
    zhiyi_plugin.run(MyPlugin())
