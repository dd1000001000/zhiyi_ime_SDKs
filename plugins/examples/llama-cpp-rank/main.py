# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Word choice by a GGUF language model through llama-cpp-python.

Needs (not part of this SDK, nothing is downloaded for you):
  pip install llama-cpp-python
  a GGUF model file; ZHIYI_GGUF in plugin.json names it (relative to this folder).

Each candidate's score is ln P(candidate | text before the caret). A base model (not a chat
model) suits this best. Written against llama-cpp-python's documented Llama API; not tested by
Zhiyi's own checks.
"""
import os

import zhiyi_plugin


class LlamaRank(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        from llama_cpp import Llama  # here, so that its output cannot reach the protocol

        path = os.environ.get("ZHIYI_GGUF") or "model.gguf"
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        self.model = Llama(model_path=path, n_ctx=512,
                           n_threads=int(os.environ.get("ZHIYI_THREADS") or 4),
                           logits_all=True, verbose=False)

    def tokens(self, text, bos):
        return self.model.tokenize(text.encode("utf-8"), add_bos=bos, special=False)

    def rank(self, request):
        before = self.tokens(request.context, True) or self.tokens("\n", False)
        scores = []
        for candidate in request.candidates:
            word = self.tokens(candidate.text, False)
            out = self.model.create_completion(before + word, max_tokens=1, echo=True,
                                               logprobs=1, temperature=0.0)
            logprobs = out["choices"][0]["logprobs"]["token_logprobs"]
            own = logprobs[len(before):len(before) + len(word)]
            scores.append(sum(own) if own and None not in own else None)
        return scores


if __name__ == "__main__":
    zhiyi_plugin.run(LlamaRank())
