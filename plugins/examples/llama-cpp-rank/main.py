# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Word choice and sentence composition by a GGUF language model through llama-cpp-python.

Needs (not part of this SDK, nothing is downloaded for you):
  pip install llama-cpp-python
  a GGUF model file; ZHIYI_GGUF in plugin.json names it (relative to this folder).

Each candidate's score is ln P(candidate | text before the caret). English word completion
(request.scheme == "english": the candidates are words that complete the typed letters) is scored
the same way: the word is the continuation of the text before the caret. A base model (not a chat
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
        # The text before the caret may be up to 1024 characters (each row's Context number in
        # Settings > Models); score() keeps only the tail that fits this window.
        self.model = Llama(model_path=path, n_ctx=int(os.environ.get("ZHIYI_CTX") or 512),
                           n_threads=int(os.environ.get("ZHIYI_THREADS") or 4),
                           logits_all=True, verbose=False)

    def tokens(self, text, bos):
        return self.model.tokenize(text.encode("utf-8"), add_bos=bos, special=False)

    def rank(self, request):
        if request.scheme not in ("pinyin", "wubi", "english"):
            return None  # a scheme this plugin does not know: no opinion
        return self.score(request)

    def compose(self, request):
        # Whole sentences with the same pinyin: the SUM of the log-probabilities, no length
        # normalisation, so a sentence is not preferred for being longer or shorter.
        return self.score(request)

    def fitted(self, before, word):
        """The tokens before the caret that fit the window beside `word` (and the one token
        create_completion asks for): the tail nearest the caret, the BOS token kept in front."""
        room = self.model.n_ctx() - len(word) - 1
        if room < 1:
            return None
        if len(before) <= room:
            return before
        head = before[len(before) - room:]
        bos = self.model.token_bos()
        if before[0] == bos and room >= 2:
            head = [bos] + head[1:]
        return head

    def score(self, request):
        before = self.tokens(request.context, True) or self.tokens("\n", False)
        scores = []
        for candidate in request.candidates:
            word = self.tokens(candidate.text, False)
            head = self.fitted(before, word)
            if head is None:  # the candidate alone does not fit the window
                scores.append(None)
                continue
            out = self.model.create_completion(head + word, max_tokens=1, echo=True,
                                               logprobs=1, temperature=0.0)
            logprobs = out["choices"][0]["logprobs"]["token_logprobs"]
            own = logprobs[len(head):len(head) + len(word)]
            scores.append(sum(own) if own and None not in own else None)
        return scores


if __name__ == "__main__":
    zhiyi_plugin.run(LlamaRank())
