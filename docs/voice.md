# Voice: which speech models, and how well they work

The Talk page of `uv run harness --home`, or `uv run harness --voice`, lets you ask with your voice and hear the answer. Both directions run on the PC, on its processor,
because the graphics card belongs to the language model (ADR 0028). **Everything that was said in these tests is made up or from a public test set.**

**Result:** NVIDIA Parakeet listens and Supertonic speaks. Together with a small model that notices pauses, they are a download of 810 MB.

## Listening
20 questions like those for this app, read by a synthetic voice, once clean and once with the noise of a loud room, and 73 public recordings of people who read aloud.

| Model | Size | Questions fully right | In a loud room | People: wrong words | Time per question |
| --- | --- | --- | --- | --- | --- |
| **Parakeet TDT 0.6B v2** | 661 MB | **19 of 20** | **16 of 20** | **3.0 %** | 0.23 s |
| Whisper small.en | 374 MB | 18 of 20 | 15 of 20 | 6.0 % | 0.75 s |
| Moonshine base v2 | **140 MB** | **19 of 20** | 13 of 20 | 7.5 % | **0.08 s** |
| Whisper base.en | 159 MB | **19 of 20** | 14 of 20 | 9.9 % | 0.26 s |

- A mistake that every model made is "Sophia" for "Sofia". Nobody can hear that, and the search for a mail may miss it. The page lets the user correct the question.
- Moonshine is the choice if 661 MB are too much: as good in a quiet room, and worse with noise and with real people.

## Speaking
10 sentences like those of a briefing. "Lost words" are what Parakeet did not hear in the result, so a few can be its own mistakes.

| Voice | Size | Wrong or lost words | Time until a sentence is ready |
| --- | --- | --- | --- |
| **Supertonic 3** | 145 MB | **1.1 %** | 0.69 s |
| Windows' own voice | **0** | **1.1 %** | 0.36 s |
| Piper, lessac | 81 MB | 3.2 % | **0.15 s** |
| Kitten mini | 99 MB | 3.2 % | 1.57 s |
| Kokoro 82M | 189 MB | 6.5 % | 2.86 s |

**Piper, Kitten and Kokoro leave out words without a warning** if they are not in their dictionary, such as the name "Priya" or the word "adverts". In an app that reads out who wrote, that rules them out.
Windows' own voice said everything too, but sounds like a machine, which is our opinion and was not measured.

## The whole way, with Bonsai
Six questions about made-up mail, Slack and news, asked by the synthetic voice in the speed of a real one, once each (`evals/voice.py`). All six were understood word for word, and the answers told what the
mails and messages say.

| Question | From the last word to the first of the answer | of which the agents |
| --- | --- | --- |
| "What needs my attention?" | 26.3 s | 23.7 s |
| "Give me my morning briefing." | 22.7 s | 20.0 s |
| "Is there any news about Quillmind?" | 14.1 s | 10.6 s |
| "When do I have to sign the vendor contract?" | 7.9 s | 3.8 s |
| "What did they say in Slack about the demo account?" | 6.9 s | 3.7 s |
| "What does the school want from me?" | 6.6 s | 3.8 s |

Hearing and speaking add 3 to 4 seconds, and 1.2 of them are the pause that ends the question. The rest is the work of the agents, as for a typed question.

**Not tried yet:** a real microphone and a real person. The questions were clean and came from the same voice that reads the answers, so six of six says little about a real room.

## How it was measured
AMD Ryzen 9 8940HX, Windows, plugged in, four threads, sherpa-onnx 2.0.4, on 2026-12-26. Other programs used 11 to 33 % of the processor, so the times are not those of an idle PC.
Raw numbers: [speech_results.json](../bench/speech_results.json). To repeat it: `uv run python bench/speech.py --help`.
