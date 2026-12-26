# 0028. Speech on the processor, with models that the user downloads

- Status: Accepted
- Date: 2026-12-26

## Context
Om wants to ask questions and get the briefing aloud, with speech handled on the PC (task 039). Task 038 showed that a second model on the 8 GB card costs seconds
after each pause. Speech is personal data like the mail that it is about.

## Decision
- **sherpa-onnx** runs all speech models, on the processor. Om approved the package on 2026-12-26. It is Apache-2.0, 21 MB, needs no other package, and sends nothing.
- **Parakeet** (CC BY 4.0) listens and **Supertonic 3** (OpenRAIL-M) speaks, chosen by a comparison on Om's PC ([voice.md](../voice.md)). Three smaller voices left out names
  that they did not know.
- **Off until the user switches it on.** A click downloads the models (810 MB) from huggingface.co, each at a fixed version and compared with its SHA-256. Switching off deletes them.
- **The microphone is open only after a click,** until a pause, for 30 seconds at most. No wake word: that would mean a microphone that is always on.
- **No sound is stored.** It is in memory only, and goes to the speech models of this PC. The recognized question is stored like a typed one.
- **Python, not the browser, uses the microphone,** through Windows' own `winmm`. The page keeps its rule of no scripts, and the speech service of a browser would send the sound away.
- **Code writes what is said.** `harness.agents.aloud` turns the checked results into sentences, so no model can add anything to them on the way.
- **The models are in memory only while they are used.**

## Consequences
- The user hears the first words a little later than they would read them, because the speech models load first.
- English only. Another language needs other models and other sentences.
- Each spoken question stands alone: a follow-up such as "and what did they say?" is not understood yet.
- Anyone near the PC hears the answer. The page says so.
