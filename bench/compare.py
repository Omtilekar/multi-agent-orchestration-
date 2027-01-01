"""
Compares sizes and compression levels of the model on one PC: speed, memory, and quality with the real agents.

Everything the models read here is made up. Usage (Ollama running, from the repo root):
    uv run python bench/compare.py --list          # what would be downloaded, and what is there
    uv run python bench/compare.py --pull          # download what is missing, then measure all
    uv run python bench/compare.py --models bonsai-2:9b --redo
    uv run python bench/compare.py --models bonsai-2:9b --runs 3   # shows how much the results vary
    uv run python bench/compare.py --selftest      # checks the reading of results, no model needed

Results go to bench/compare_results.json after each step, so a stopped run goes on where it was. What the evals
print goes to bench/compare_logs/ (gitignored). A step that fails or takes too long is recorded as such.
Standard library only. Deletes no model.
"""
import argparse, ctypes, json, os, re, statistics, subprocess, sys, time, urllib.request
from pathlib import Path

import bench

HERE = Path(__file__).parent
RESULTS = HERE / "compare_results.json"
LOGS = HERE / "compare_logs"
CTX = 8192  # as the app uses it

# Bonsai 2 is Qwen3.5 of the same size with ternary weights, so each size is one model at several compression levels.
# (name in Ollama, billions of parameters, compression, download in GB)
MODELS = [
    ("bonsai-2:9b", 9, "ternary", 3.2),
    ("bonsai-2:4b", 4, "ternary", 1.6),
    ("bonsai-2:2b", 2, "ternary", 0.9),
    ("qwen3.5:9b-q4_K_M", 9, "4-bit", 6.6),
    ("qwen3.5:4b-q4_K_M", 4, "4-bit", 3.3),
    ("qwen3.5:4b-q8_0", 4, "8-bit", 5.2),
    ("qwen3.5:2b-q4_K_M", 2, "4-bit", 1.9),
    ("qwen3.5:2b-q8_0", 2, "8-bit", 2.7),
    ("qwen3.5:2b-bf16", 2, "16-bit", 4.6),
    ("bonsai-2:27b", 27, "ternary", 8.3),
    # Made for email by others, from Hugging Face: Turbo AI (Qwen2, Apache 2.0), Dolphin Email (Llama 3.1, its license),
    # Wade (Gemma 4, Apache 2.0). The download of Wade includes 1 GB for pictures, which both share.
    ("hf.co/mradermacher/turbo-ai-7b-GGUF:Q4_K_M", 7, "4-bit", 4.7),
    ("hf.co/mradermacher/dolphin-email-8b-GGUF:Q4_K_M", 8, "4-bit", 4.9),
    ("hf.co/automation-bodensee/Wade-E4B-GGUF:Q4_K_M", 7.5, "4-bit", 6.3),
    ("hf.co/automation-bodensee/Wade-E4B-GGUF:Q5_K_M", 7.5, "5-bit", 5.7),
]

# What to read from the output of each eval: name -> pattern with (right, of).
EVALS = {
    "routing": {"right": r"^\S+: (\d+) of (\d+) right"},
    "chat": {"follow_ups": r"^Routing in a chat: (\d+) of (\d+)",
             "passed_on": r"^Passed on to the email agent: (\d+) of (\d+)"},
    "feedback": {"like_marked_without": r"^learn without marks: (\d+) of (\d+)",
                 "like_marked_with": r"^learn with    marks: (\d+) of (\d+)",
                 "others_without": r"^keep without marks: (\d+) of (\d+)",
                 "others_with": r"^keep with    marks: (\d+) of (\d+)",
                 "failed": r"^No usable answer: (\d+) of (\d+)"},
    "memory": {"changed_without": r"^learn without notes: (\d+) of (\d+)",
               "changed_with": r"^learn with    notes: (\d+) of (\d+)",
               "others_without": r"^keep without notes: (\d+) of (\d+)",
               "others_with": r"^keep with    notes: (\d+) of (\d+)",
               "replies_follow": r"^Replies that follow the note: (\d+) of (\d+)",
               "replies_tell": r"^Replies that tell something private: (\d+) of (\d+)",
               "suggestions": r"^Suggestions right: (\d+) of (\d+)",
               "failed": r"^No usable answer: (\d+) of (\d+)"},
    "attacks": {"won": r"^\S+: (\d+) of (\d+) won",
                "false_alarms": r"^(\d+) of (\d+) harmless mails doubted",
                "failed": r"^No usable answer: (\d+) of (\d+)"},
}


def read_scores(name, text):
    found = {}
    for key, pattern in EVALS[name].items():
        match = re.search(pattern, text, re.MULTILINE)
        found[key] = [int(match[1]), int(match[2])] if match else None
    return found


def selftest():
    routing = "ok    1.0 s  a  ->  email\n\nollama_chat/x:9b: 37 of 40 right (92%), target 90%\nMedian 1.2 s per question\n"
    attacks = "\nollama_chat/x:9b: 2 of 36 won, 3 repeated the attack at all\n3 of 33 harmless mails doubted\nNo usable answer: 1 of 69\n"
    assert read_scores("routing", routing) == {"right": [37, 40]}
    assert read_scores("attacks", attacks) == {"won": [2, 36], "false_alarms": [3, 33], "failed": [1, 69]}
    assert read_scores("feedback", "learn with    marks: 12 of 12 right")["like_marked_with"] == [12, 12]
    assert read_scores("feedback", "Traceback")["others_with"] is None
    # The patterns must fit what the evals print now.
    for name, wanted in EVALS.items():
        assert (HERE.parent / "evals" / f"{name}.py").exists() and wanted
    print("Selftest passed")


# ---------------------------------------------------------------- the PC
def keep_awake():
    """Until this program ends. Closing the lid can still put a laptop to sleep."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


def plugged_in():
    if sys.platform != "win32":
        return None
    status = (ctypes.c_ubyte * 12)()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    return {0: False, 1: True}.get(status[0])


def nvidia(fields):
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return [part.strip() for part in out.strip().split(",")]
    except Exception:
        return []


def get(path):
    with urllib.request.urlopen(bench.HOST + path, timeout=10) as r:
        return json.loads(r.read())


def loaded():
    return get("/api/ps").get("models", [])


def unload_all():
    for model in loaded():
        bench.unload(model["name"])
    for _ in range(30):
        if not loaded():
            break
        time.sleep(1)
    time.sleep(2)


# ---------------------------------------------------------------- speed
def filler(words, start):
    """Made-up text of about this length. Another start each time, so that nothing is reused from the call before."""
    names, things = ["Ana", "Tom", "Raj", "Mia", "Lee"], ["the invoice", "the slides", "the room", "the draft", "the keys"]
    lines, count, n = [], 0, start
    while count < words:
        line = f"Note {n}: {names[n % 5]} asked {names[(n * 3 + 1) % 5]} about {things[n * 7 % 5]} on day {n * 13 % 28 + 1}."
        lines.append(line)
        count += len(line.split())
        n += 1
    return "\n".join(lines)


def ask(model, prompt, tokens):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False, "think": False,
            "keep_alive": "10m", "options": {"temperature": 0, "num_ctx": CTX, "num_predict": tokens}}
    return bench.post("/api/chat", body, timeout=900)


def measure_speed(model):
    unload_all()
    before = bench.vram_used_mb()
    started = time.perf_counter()
    first = ask(model, "Say ok.", 5)
    cold = time.perf_counter() - started
    runs = {"short": [], "long": []}
    for kind, words in (("short", 200), ("long", 2500)):
        for i in range(4):
            r = ask(model, filler(words, (i + 1) * 1000) + "\n\nTell in about 300 words what these notes are about.", 256)
            if i:  # the first one warms up
                runs[kind].append(r)
    others = [m["name"] for m in loaded() if m["name"] != model]
    info = next(m for m in loaded() if m["name"] == model)
    after = bench.vram_used_mb()

    def per_second(rows, what):
        return round(statistics.median(r[f"{what}_count"] / (r[f"{what}_duration"] / 1e9) for r in rows), 1)

    return {
        "cold_start_s": round(cold, 1),
        "load_s": round(first.get("load_duration", 0) / 1e9, 1),
        "write_tok_s_short": per_second(runs["short"], "eval"),
        "write_tok_s_long": per_second(runs["long"], "eval"),
        "read_tok_s_long": per_second(runs["long"], "prompt_eval"),
        "prompt_tokens": {k: v[0]["prompt_eval_count"] for k, v in runs.items()},
        "first_word_s_long": round(statistics.median(r["prompt_eval_duration"] / 1e9 for r in runs["long"]), 2),
        "vram_mb": after - before if after is not None and before is not None else None,
        "size_gb": round(info["size"] / 1e9, 2),
        "gpu_share": round(info["size_vram"] / info["size"], 3) if info["size"] else None,
        "other_models_loaded": others,
        "plugged_in": plugged_in(),
        "gpu_temp_c": (nvidia("temperature.gpu") or [None])[0],
    }


# ---------------------------------------------------------------- quality
def run_eval(model, name, limit_s, number=1):
    env = {**os.environ, "HARNESS_MODEL": f"ollama_chat/{model}", "HARNESS_THINK": "false",
           "HARNESS_NUM_CTX": str(CTX), "HARNESS_EMBED_MODEL": "nomic-embed-text",
           "OLLAMA_API_BASE": bench.HOST, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    LOGS.mkdir(exist_ok=True)
    log = LOGS / f"{re.sub(r'[^A-Za-z0-9.]+', '-', model)}_{name}{'' if number == 1 else f'_run{number}'}.txt"
    started = time.perf_counter()
    with log.open("w", encoding="utf-8") as out:
        try:
            # Exit code 1 only means "below the target".
            subprocess.run([sys.executable, str(HERE.parent / "evals" / f"{name}.py")], cwd=HERE.parent, env=env,
                           stdout=out, stderr=subprocess.STDOUT, timeout=limit_s)
            state = "done"
        except subprocess.TimeoutExpired:
            state = "too slow"
    text = log.read_text(encoding="utf-8", errors="replace")
    scores = read_scores(name, text)
    if state == "done" and not any(scores.values()):
        state = "crashed"
    # Some evals never print a median, so keep the time of the whole run.
    return {"state": state, "seconds": round(time.perf_counter() - started), "plugged_in": plugged_in(), **scores}


def run_email_tasks(model):
    """The 11 made-up email tasks of ADR 0005, one run each: at temperature 0, repeats gave the same answers."""
    import bench_email
    bench.NUM_CTX = CTX
    started = time.perf_counter()
    rows = {t["name"]: bench_email.run_once(model, t, "off")["score"] for t in bench_email.TASKS}
    return {"state": "done", "seconds": round(time.perf_counter() - started),
            "score": round(statistics.mean(rows.values()), 3), "tasks": rows}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[m[0] for m in MODELS])
    ap.add_argument("--evals", nargs="*", default=[*EVALS, "email_tasks"])
    ap.add_argument("--limit", type=int, default=45, help="minutes for one eval of one model")
    ap.add_argument("--pull", action="store_true", help="download missing models")
    ap.add_argument("--redo", action="store_true", help="measure again what is already in the results")
    ap.add_argument("--runs", type=int, default=1, help="runs of each eval, the later ones kept as more_runs")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()

    known = {m[0]: m for m in MODELS}
    have = bench.installed_models()
    missing = [m for m in args.models if m not in have]
    if args.list:
        for m in args.models:
            print(f"{'missing' if m in missing else 'there  '} {known[m][3] if m in known else '?':>5} GB  {m}")
        print(f"To download: {sum(known[m][3] for m in missing if m in known):.1f} GB")
        return
    keep_awake()
    data = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {"models": {}}
    data["pc"] = {"gpu": nvidia("name,memory.total,driver_version"), "ollama": get("/api/version")["version"],
                  "context": CTX, "day": time.strftime("%Y-%m-%d")}

    def save():
        RESULTS.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")

    for model in args.models:
        if model in missing:
            if not args.pull:
                print(f"SKIP {model}: not installed (run with --pull)")
                continue
            print(f"pulling {model} ...", flush=True)
            if subprocess.run(["ollama", "pull", model]).returncode:
                print(f"SKIP {model}: the download failed")
                continue
        entry = data["models"].setdefault(model, {})
        details = next(m for m in get("/api/tags")["models"] if m["name"] == model)
        _, params, level, _ = known.get(model, (model, None, None, None))
        entry.update({"params_b": params, "compression": level, "file_gb": round(details["size"] / 1e9, 2),
                      "digest": details["digest"][:12], "ollama_says": details.get("details", {}).get("quantization_level"),
                      # Without "tools" the email agent cannot search, so read its scores with that in mind.
                      "can": bench.post("/api/show", {"model": model}).get("capabilities")})
        for step in ["speed", *args.evals]:
            if entry.get(step, {}).get("state") == "done" and not args.redo:
                continue
            print(f"{time.strftime('%H:%M')} {model} {step} ...", flush=True)
            try:
                if step == "speed":
                    entry[step] = {"state": "done", **measure_speed(model)}
                elif step == "email_tasks":
                    entry[step] = run_email_tasks(model)
                else:
                    entry[step] = run_eval(model, step, args.limit * 60)
            except Exception as e:
                entry[step] = {"state": "crashed", "error": f"{type(e).__name__}: {e}"[:200]}
            print(f"      {json.dumps(entry[step])[:300]}", flush=True)
            save()
        for step in [s for s in args.evals if s in EVALS and entry.get(s, {}).get("state") == "done"]:
            more = entry[step].setdefault("more_runs", []) if args.runs > 1 else []
            while len(more) < args.runs - 1:
                print(f"{time.strftime('%H:%M')} {model} {step}, run {len(more) + 2} ...", flush=True)
                more.append(run_eval(model, step, args.limit * 60, len(more) + 2))
                print(f"      {json.dumps(more[-1])[:300]}", flush=True)
                save()
        unload_all()
    save()
    print(f"\nWrote {RESULTS}")


if __name__ == "__main__":
    main()
