# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Next words from a model served by Ollama on this computer.

Needs (not part of this SDK, nothing is downloaded for you): Ollama running, and the model named
by OLLAMA_MODEL already pulled. No Python packages. The text before the caret goes to
OLLAMA_URL (default http://127.0.0.1:11434): keep that on your own computer unless you mean to
send it elsewhere.

A few short continuations are generated (one greedy, the rest sampled); the first word of each
becomes a suggestion. A base model suits this better than a chat model.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

import zhiyi_plugin

CHINESE = re.compile("\\s*([\u3400-\u9fff\uf900-\ufaff]{1,4})")
ENGLISH = re.compile(r"\s*([A-Za-z]+(?:'[A-Za-z]+)?)")
SAMPLES = 5
BUDGET_SECONDS = 20  # for all the calls of one request together


class OllamaNext(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        self.url = (os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
        self.model = os.environ.get("OLLAMA_MODEL") or "qwen2.5:0.5b"
        # No system proxy: the request must not leave through one by accident.
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def generate(self, prompt, temperature, seed, timeout):
        body = {"model": self.model, "prompt": prompt, "raw": True, "stream": False,
                "keep_alive": "30m",
                "options": {"num_predict": 8, "temperature": temperature, "seed": seed}}
        request = urllib.request.Request(self.url + "/api/generate",
                                         data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        with self.http.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8")).get("response", "")

    def next(self, request):
        if not request.context.strip():
            return None
        pattern = ENGLISH if request.lang == "en" else CHINESE
        words = []
        # One budget for the whole request, far below the host's 60 s: a process that answers nothing
        # for 60 s is ended as hung (and turned off after 3 times in 10 minutes).
        deadline = time.monotonic() + BUDGET_SECONDS
        try:
            for sample in range(min(request.count, SAMPLES)):
                left = deadline - time.monotonic()
                if left < 1:
                    break  # out of time: what was found so far
                text = self.generate(request.context, 0.0 if sample == 0 else 0.8, sample, left)
                found = pattern.match(text)
                if found and found.group(1) not in words:
                    words.append(found.group(1))
        except OSError as error:  # Ollama is not running, or has no such model
            zhiyi_plugin.log("Ollama:", error)
            if not words:
                # An error, not None: Settings then says what is wrong.
                missing = isinstance(error, urllib.error.HTTPError) and error.code == 404
                raise zhiyi_plugin.PluginError(zhiyi_plugin.NO_MODEL if missing else zhiyi_plugin.UNREACHABLE)
        return [zhiyi_plugin.Word(word) for word in words]  # no probability: Ollama gives none here


if __name__ == "__main__":
    zhiyi_plugin.run(OllamaNext())
