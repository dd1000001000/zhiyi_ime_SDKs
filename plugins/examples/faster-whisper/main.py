# Copyright (c) 2026 Zhiyi IME Contributors. Apache-2.0.
"""Speech recognition by a Whisper model on this computer (faster-whisper, on the CPU), "mode": "final".

Needs (not part of this SDK, nothing is downloaded for you): the Python package faster-whisper and a
model in CTranslate2 format, whose folder WHISPER_MODEL in plugin.json names.
"""
import os

import zhiyi_plugin

MIN_SECONDS = 0.4  # Whisper makes up a sentence for a shorter recording
# Whisper writes Simplified or Traditional, with or without punctuation, as this does.
PROMPT = {"zh": "以下是普通话的句子，使用简体中文和标点。", "yue": "以下係廣東話嘅句子。"}


class Whisper(zhiyi_plugin.Plugin):
    def setup(self, capabilities):
        folder = os.environ.get("WHISPER_MODEL", "")
        if not os.path.isdir(folder):
            raise ValueError("WHISPER_MODEL in plugin.json must name the model's folder")
        import numpy
        from faster_whisper import WhisperModel
        self.numpy = numpy
        self.model = WhisperModel(folder, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
        # The first run is slow: now, not while the user waits.
        list(self.model.transcribe(numpy.zeros(16000, "float32"), language="zh", beam_size=1)[0])

    def recognize(self, audio):
        parts = []
        if audio.seconds >= MIN_SECONDS:
            samples = self.numpy.frombuffer(audio.pcm, "<i2").astype("float32") / 32768.0
            language = None if audio.language == "auto" else audio.language
            segments, _ = self.model.transcribe(samples, language=language, beam_size=1, vad_filter=True,
                                                condition_on_previous_text=False, initial_prompt=PROMPT.get(language))
            for segment in segments:  # worked out one by one
                if audio.cancelled.is_set():
                    raise zhiyi_plugin.PluginError(zhiyi_plugin.CANCELLED)
                parts.append(segment.text)
        text = "".join(parts).strip()
        if not text:
            raise zhiyi_plugin.PluginError(zhiyi_plugin.NO_SPEECH)
        return text


if __name__ == "__main__":
    zhiyi_plugin.run(Whisper())
