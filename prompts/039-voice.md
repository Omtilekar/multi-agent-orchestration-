# 039: Voice

Status: done
Branch: claude/project-thread-3itrnd (built on task 038)
Milestone: asked for by Om, outside the roadmap

## Goal
Ask a question or for the briefing aloud, and hear the answer, with speech handled on the PC.

## Scope
- In: a Talk page on the home page, `harness --voice`, a comparison of speech models on Om's PC, download and deletion of the models by a click.
- Out: a wake word, other languages than English, follow-ups by voice, replies and notes by voice, any action.

## Acceptance
- [x] The microphone opens only after a click or a key press, and closes by itself, tested
- [x] No sound is saved, logged or sent
- [x] Speech models chosen by measuring them, run on the processor
- [x] Made-up questions understood and answered with the real models and Bonsai
- [x] ruff, mypy, pytest green
- [ ] Tried with a real microphone (only Om can)

## Completion report
- **Result:** 6 of 6 made-up questions understood and answered. 7 to 26 s until the answer starts, of which 3 to 4 s are speech (docs/voice.md).
- **Changed:** package `harness.voice`, `agents/aloud.py`, `api/home/talker.py` and `talk_page.py`, `harness --voice`, `evals/voice.py`, `bench/speech.py`, ADR 0028. New dependency `sherpa-onnx`, approved by Om.
- **Tested:** unit and e2e tests with pretended sound on Linux, those of the voice on Windows too, and the eval on Om's PC. No microphone was opened.
- **Open:** a real microphone and a real voice, names that are written in more than one way, and something to hear while the agents work.
