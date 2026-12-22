"""
Local model bake-off for local-harness.

Runs the same harness-shaped tasks against several Ollama models and reports
speed (tokens/sec, time to first token, load time), VRAM, and task accuracy.

Usage (Windows PowerShell, Ollama running):
    python bench.py                       # default model list below
    python bench.py --models llama3.1:8b granite4.2:8b
    python bench.py --runs 5 --pull       # pull missing models first, 5 runs per task

Writes results.csv (one row per model/task/run) and summary.md next to this file.
Standard library only.
"""
import argparse, csv, json, os, statistics, subprocess, sys, time, urllib.request

NUM_CTX = 4096  # set by --ctx
# 127.0.0.1, not localhost: Windows tries IPv6 first, which adds about 2 s to every call.
HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
if not HOST.startswith("http"):
    HOST = "http://" + HOST

# Target: RTX 5060 laptop, 8 GB VRAM, ~6 GB budget for the model.
DEFAULT_MODELS = [
    "llama3.1:8b",                         # baseline: change to your current model (~4.9 GB)
    "granite4.2:8b",                       # IBM, 8B dense, tools + JSON (~5.3 GB)
    "maternion/mimo-v2.6:9b-instruct",     # Xiaomi MiMo 9B distill, community build (~5.6 GB)
    "bonsai-2:9b",                         # Prism ML, 9B ternary weights, tools (~3.2 GB)
    "lfm3:1.7b",                           # Liquid AI, 1.7B agent/tool model (~1.1 GB)
]

# ---------------------------------------------------------------- tasks
EMAIL_TOOL = {
    "type": "function",
    "function": {
        "name": "search_email",
        "description": "Search the user's local mailbox.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "search terms"},
                "from_addr": {"type": "string", "description": "sender email, optional"},
                "days": {"type": "integer", "description": "how many days back"},
            },
            "required": ["query", "days"],
        },
    },
}
CAL_TOOL = {
    "type": "function",
    "function": {
        "name": "create_event",
        "description": "Create a calendar event.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "time": {"type": "string", "description": "HH:MM 24h"},
            },
            "required": ["title", "date", "time"],
        },
    },
}


def check_tool_email(msg):
    calls = msg.get("tool_calls") or []
    if not calls:
        return 0.0, "no tool call"
    fn = calls[0]["function"]
    args = fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            return 0.0, "args not JSON"
    score = 0.0
    score += 0.4 if fn.get("name") == "search_email" else 0
    score += 0.3 if "invoice" in str(args.get("query", "")).lower() else 0
    score += 0.3 if str(args.get("days")) == "7" else 0
    return score, json.dumps({"name": fn.get("name"), "args": args})[:200]


def check_tool_choice(msg):
    calls = msg.get("tool_calls") or []
    if not calls:
        return 0.0, "no tool call"
    fn = calls[0]["function"]
    args = fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            return 0.0, "args not JSON"
    score = 0.0
    score += 0.4 if fn.get("name") == "create_event" else 0
    score += 0.3 if args.get("date") == "2027-01-05" else 0
    score += 0.3 if str(args.get("time", "")).startswith("15:00") else 0
    return score, json.dumps({"name": fn.get("name"), "args": args})[:200]


def parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def check_router(msg):
    try:
        obj = parse_json(msg.get("content", ""))
    except Exception:
        return 0.0, "invalid JSON"
    agents = [a.lower() for a in obj.get("agents", [])]
    expected = {"email", "calendar"}
    score = 0.5  # valid JSON
    score += 0.5 * len(expected & set(agents)) / len(expected)
    if set(agents) - expected:
        score -= 0.25
    return max(score, 0.0), json.dumps(obj)[:200]


def check_extract(msg):
    try:
        obj = parse_json(msg.get("content", ""))
    except Exception:
        return 0.0, "invalid JSON"
    score = 0.25
    score += 0.25 if str(obj.get("vendor", "")).lower().startswith("acme") else 0
    score += 0.25 if str(obj.get("amount", "")).replace(",", "").replace("$", "").startswith("1249.5") else 0
    score += 0.25 if obj.get("due_date") == "2027-01-15" else 0
    return score, json.dumps(obj)[:200]


def check_math(msg):
    # 3 red + 5 blue + g green = 3*5 + 27 = 42  ->  g = 34
    lines = msg.get("content", "").strip().splitlines() or [""]
    last = lines[-1].strip().strip("*. ")
    return (1.0 if last.endswith("34") else 0.0), last[:120]


TASKS = [
    {
        "name": "tool_call_email",
        "messages": [{"role": "user", "content": "Find emails about the invoice from the last 7 days."}],
        "tools": [EMAIL_TOOL, CAL_TOOL],
        "check": check_tool_email,
    },
    {
        "name": "tool_choice_calendar",
        "messages": [
            {"role": "system", "content": "Today is 2027-01-04."},
            {"role": "user", "content": "Put 'Dentist' on my calendar for tomorrow at 3pm."},
        ],
        "tools": [EMAIL_TOOL, CAL_TOOL],
        "check": check_tool_choice,
    },
    {
        "name": "planner_routing_json",
        "messages": [
            {"role": "system", "content": (
                "You are the planner. Available agents: email, calendar, files, web, code. "
                "Reply ONLY with JSON: {\"agents\": [...], \"steps\": [...]}.")},
            {"role": "user", "content": "Check if Priya emailed me about the review and, if so, book 30 minutes with her Friday."},
        ],
        "format": "json",
        "check": check_router,
    },
    {
        "name": "extract_json",
        "messages": [{"role": "user", "content": (
            "Extract vendor, amount (number), due_date (YYYY-MM-DD) as JSON only.\n\n"
            "Hi Om, attached is invoice #8812 from ACME Tools Ltd. Total due: $1,249.50, "
            "payable by January 15, 2027. Thanks!")}],
        "format": "json",
        "check": check_extract,
    },
    {
        "name": "reasoning",
        "messages": [{"role": "user", "content": (
            "A box has 3 red, 5 blue and some green balls. There are 3 times as many balls "
            "in total as blue balls, plus 27. How many green balls? Think briefly, then put "
            "only the final number on the last line.")}],
        "check": check_math,
    },
]

# ---------------------------------------------------------------- helpers
def post(path, body, timeout=600):
    req = urllib.request.Request(HOST + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def installed_models():
    with urllib.request.urlopen(HOST + "/api/tags", timeout=10) as r:
        return {m["name"] for m in json.loads(r.read())["models"]}


def vram_used_mb():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return sum(int(x) for x in out.split())
    except Exception:
        return None


def gpu_share(model):
    """Fraction of the loaded model that sits in VRAM (1.0 = fully on GPU), from /api/ps."""
    try:
        with urllib.request.urlopen(HOST + "/api/ps", timeout=10) as r:
            for m in json.loads(r.read()).get("models", []):
                if m.get("name") in (model, f"{model}:latest") or m.get("model") in (model, f"{model}:latest"):
                    size, vram = m.get("size", 0), m.get("size_vram", 0)
                    return round(vram / size, 2) if size else None, round(size / 2**30, 2)
    except Exception:
        pass
    return None, None


def unload(model):
    try:
        post("/api/generate", {"model": model, "keep_alive": 0}, timeout=60)
    except Exception:
        pass


def run_task(model, task, think):
    body = {"model": model, "messages": task["messages"], "stream": False,
            "options": {"temperature": 0, "num_ctx": NUM_CTX}, "keep_alive": "10m"}
    if "tools" in task:
        body["tools"] = task["tools"]
    if "format" in task:
        body["format"] = task["format"]
    if think is not None:
        body["think"] = think
    t0 = time.perf_counter()
    r = post("/api/chat", body)
    wall = time.perf_counter() - t0
    ns = 1e9
    ev, evd = r.get("eval_count", 0), r.get("eval_duration", 0) or 1
    pe, ped = r.get("prompt_eval_count", 0), r.get("prompt_eval_duration", 0) or 1
    score, note = task["check"](r.get("message", {}))
    return {
        "wall_s": round(wall, 2),
        "load_s": round(r.get("load_duration", 0) / ns, 2),
        "gen_tok": ev,
        "gen_tok_s": round(ev / (evd / ns), 1),
        "prompt_tok_s": round(pe / (ped / ns), 1),
        "ttft_s": round((r.get("load_duration", 0) + r.get("prompt_eval_duration", 0)) / ns, 2),
        "score": round(score, 2),
        "note": note,
    }


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--pull", action="store_true", help="ollama pull missing models")
    ap.add_argument("--ctx", type=int, default=4096, help="context length (KV cache eats VRAM)")
    ap.add_argument("--think", choices=["on", "off", "default"], default="off",
                    help="thinking mode for models that support it (off = fair speed test)")
    args = ap.parse_args()
    global NUM_CTX
    NUM_CTX = args.ctx
    think = {"on": True, "off": False, "default": None}[args.think]
    here = os.path.dirname(os.path.abspath(__file__))

    have = installed_models()
    rows = []
    for model in args.models:
        if model not in have and f"{model}:latest" not in have:
            if args.pull:
                print(f"pulling {model} ...")
                subprocess.run(["ollama", "pull", model], check=False)
            else:
                print(f"SKIP {model}: not installed (run with --pull)")
                continue
        print(f"\n=== {model} ===")
        for m in args.models:
            unload(m)
        base_vram = vram_used_mb()
        cold = True
        for task in TASKS:
            for i in range(args.runs):
                try:
                    res = run_task(model, task, think)
                except Exception as e:
                    # some models reject think=False; retry without it
                    try:
                        res = run_task(model, task, None)
                    except Exception as e2:
                        res = {"wall_s": None, "score": 0.0, "note": f"ERROR {e2}"[:200]}
                res.update({"model": model, "task": task["name"], "run": i + 1, "cold": cold})
                cold = False
                rows.append(res)
                print(f"  {task['name']:<22} run{i+1} score={res.get('score')} "
                      f"{res.get('gen_tok_s')} tok/s wall={res.get('wall_s')}s  {res.get('note','')[:60]}")
        v = vram_used_mb()
        share, size_gb = gpu_share(model)
        if share is not None and share < 1.0:
            print(f"  WARNING: only {share:.0%} of {model} is on the GPU, the rest runs on CPU (slow)")
        for r in rows:
            if r["model"] == model:
                r["vram_mb"] = (v - base_vram) if (v is not None and base_vram is not None) else None
                r["gpu_share"], r["loaded_gb"] = share, size_gb
        unload(model)

    if not rows:
        print("nothing ran"); return
    fields = ["model", "task", "run", "cold", "score", "gen_tok_s", "prompt_tok_s", "ttft_s",
              "load_s", "wall_s", "gen_tok", "vram_mb", "gpu_share", "loaded_gb", "note"]
    with open(os.path.join(here, "results.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)

    lines = ["| Model | Accuracy | Gen tok/s | Warm TTFT s | Cold load s | Avg wall s | VRAM MB | On GPU |",
             "|---|---|---|---|---|---|---|---|"]
    ranking = []
    for model in dict.fromkeys(r["model"] for r in rows):
        rs = [r for r in rows if r["model"] == model]
        ok = [r for r in rs if r.get("wall_s") is not None]
        warm = [r for r in ok if not r["cold"]]
        acc = statistics.mean(r["score"] for r in rs)
        tps = statistics.median(r["gen_tok_s"] for r in ok) if ok else 0
        ttft = statistics.median(r["ttft_s"] for r in warm) if warm else 0
        load = next((r["load_s"] for r in ok if r["cold"]), 0)
        wall = statistics.mean(r["wall_s"] for r in ok) if ok else 0
        ranking.append((acc, -wall, model))
        lines.append(f"| {model} | {acc:.0%} | {tps} | {ttft} | {load} | {wall:.2f} | {rs[0].get('vram_mb')} | {rs[0].get('gpu_share')} |")
    ranking.sort(reverse=True)
    lines += ["", f"Best accuracy (ties broken by speed): **{ranking[0][2]}**",
              "", "Per task accuracy:", ""]
    tasks = [t["name"] for t in TASKS]
    lines.append("| Model | " + " | ".join(tasks) + " |")
    lines.append("|---" * (len(tasks) + 1) + "|")
    for model in dict.fromkeys(r["model"] for r in rows):
        cells = []
        for t in tasks:
            s = [r["score"] for r in rows if r["model"] == model and r["task"] == t]
            cells.append(f"{statistics.mean(s):.0%}" if s else "-")
        lines.append(f"| {model} | " + " | ".join(cells) + " |")
    with open(os.path.join(here, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    print(f"\nWrote {here}\\results.csv and summary.md")


if __name__ == "__main__":
    main()
