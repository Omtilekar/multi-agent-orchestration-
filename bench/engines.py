"""
Compares inference engines on one PC with the same model: speed for one user, for four at once, and memory.

Start one engine at a time, with a server that speaks the OpenAI API, then measure it. Every prompt is made up:
    uv run python bench/engines.py --name ollama --url http://127.0.0.1:11434/v1 --model qwen3.5:4b-q4_K_M --idle-mb 830
    uv run python bench/engines.py --show

--idle-mb is what `nvidia-smi` said before the engine was started. The clock of this program measures all engines in
the same way, from the stream of words, so the numbers can be a bit lower than what an engine says about itself.
Results go to bench/engine_results.json. Only addresses on this PC are allowed. Standard library only.
"""
import argparse, ipaddress, json, statistics, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import bench
from compare import filler, plugged_in

RESULTS = Path(__file__).parent / "engine_results.json"
TOKENS = 256
TASK = "\n\nTell in about 400 words what these notes are about, person by person."


def stream(url, model, prompt):
    """Seconds until the first word, seconds from the first to the last, and the counts of tokens."""
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": True, "temperature": 0,
            "max_tokens": TOKENS, "stream_options": {"include_usage": True}}
    request = urllib.request.Request(url + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer none"})
    started, first, last, usage = time.perf_counter(), None, None, None
    with urllib.request.urlopen(request, timeout=600) as answer:
        for line in answer:
            line = line.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[5:])
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices", []):
                delta = choice.get("delta", {})
                # Thinking models may start with thoughts. For the speed these are words like any other.
                if delta.get("content") or delta.get("reasoning") or delta.get("reasoning_content"):
                    last = time.perf_counter()
                    first = first or last
    if not usage or not first or last == first:
        raise RuntimeError("the engine sent no words, or did not count them")
    return {"first_s": first - started, "write_s": last - first, "end": last, "start": started,
            "prompt_tokens": usage["prompt_tokens"], "tokens": usage["completion_tokens"]}


def measure(url, model, idle_mb):
    result = {"plugged_in": plugged_in()}
    for kind, words in (("short", 200), ("long", 2500)):
        rows = [stream(url, model, filler(words, (i + 1) * 1000) + TASK) for i in range(6)][1:]  # the first warms up
        result[kind] = {
            "prompt_tokens": rows[0]["prompt_tokens"], "tokens": [r["tokens"] for r in rows],
            "first_word_s": round(statistics.median(r["first_s"] for r in rows), 2),
            "write_tok_s": round(statistics.median((r["tokens"] - 1) / r["write_s"] for r in rows), 1)}
    totals = []
    for turn in range(3):
        with ThreadPoolExecutor(4) as pool:
            rows = list(pool.map(lambda i: stream(url, model, filler(200, 50000 + (turn * 4 + i) * 1000) + TASK), range(4)))
        totals.append(sum(r["tokens"] for r in rows) / (max(r["end"] for r in rows) - min(r["start"] for r in rows)))
    result["four_at_once_tok_s"] = round(statistics.median(totals), 1)
    used = bench.vram_used_mb()
    result["vram_mb"] = used - idle_mb if used is not None and idle_mb is not None else None
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name")
    ap.add_argument("--url")
    ap.add_argument("--model")
    ap.add_argument("--idle-mb", type=int)
    ap.add_argument("--note", default="", help="version, file and settings of the engine")
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()
    data = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    if args.show:
        print(json.dumps(data, indent=1))
        return
    if not (args.name and args.url and args.model):
        ap.error("--name, --url and --model are needed")
    if not ipaddress.ip_address(urlsplit(args.url).hostname).is_loopback:
        ap.error("only addresses on this PC, such as 127.0.0.1")
    data[args.name] = {"model": args.model, "note": args.note, "day": time.strftime("%Y-%m-%d"),
                       **measure(args.url.rstrip("/"), args.model, args.idle_mb)}
    RESULTS.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(data[args.name], indent=1))


if __name__ == "__main__":
    main()
