"""What the Project tab says. The numbers are copied from `bench/compare_results.json` and `bench/engine_results.json`,
because an installed app does not have those files. `tests/unit/test_project_facts.py` compares them."""

from __future__ import annotations

from dataclasses import dataclass

MEASURED = "Measured on December 26, 2026 on a laptop with an RTX 5060 and 8 GB of graphics memory."
MADE_UP = "All questions and mails in the tests are made up."


@dataclass(frozen=True)
class Box:
    """A box in the architecture picture."""

    key: str
    name: str
    hint: str
    text: str


BOXES = (
    Box(
        "gmail",
        "Gmail",
        "read-only",
        "The sign-in allows reading and nothing else. The app cannot send, delete or label a mail.",
    ),
    Box(
        "slack-app",
        "Slack",
        "read-only",
        "The app asks only for permissions that read, and refuses a sign-in that gives it more.",
    ),
    Box(
        "sites",
        "8 AI news sites",
        "public pages",
        "A separate server on this PC (MCP) reads them. It gets no personal data and reaches no other site.",
    ),
    Box(
        "github",
        "GitHub",
        "read-only",
        "Pull requests, issues and failed checks of your repositories.",
    ),
    Box(
        "calendar",
        "Google Calendar",
        "read, and add on a click",
        "The next 30 days. A meeting found in a mail is added only when you click Add.",
    ),
    Box(
        "you",
        "You ask",
        "or open the page",
        "A question or a chat in the terminal goes to the planner. The home page starts the agents without it.",
    ),
    Box(
        "planner",
        "Planner",
        "picks the agents",
        "Splits a question into parts and says what each one is about. Code then starts the agents. It has no tools.",
    ),
    Box(
        "filter",
        "Filter",
        "code, no AI",
        "Looks for known orders to an AI, also disguised ones. A mail or message with one is kept from every model.",
    ),
    Box(
        "mail-agents",
        "Mail agents",
        "sort, sum up, reply",
        "One sorts the mail. Others have one small job each: summaries, replies, meetings, notes and your marks.",
    ),
    Box(
        "slack-agent",
        "Slack agent",
        "searches and answers",
        "Answers questions about Slack in the terminal. Code fills in who wrote what, and when.",
    ),
    Box(
        "news-agent",
        "News agent",
        "picks and sums up",
        "Sums up public articles. It never sees what the other agents found.",
    ),
    Box(
        "chat-agent",
        "Chat agent",
        "remembers",
        "Answers follow-ups from earlier chats and your notes. It cannot look anything up.",
    ),
    Box(
        "critic",
        "Critic",
        "code and an agent",
        "Code compares each draft with the mails and sends a wrong one back, at most twice. An agent then looks for"
        " orders that the filter does not know.",
    ),
    Box(
        "code",
        "Code only",
        "no AI",
        "GitHub and the calendar are shown as they are. No model reads them.",
    ),
    Box(
        "page",
        "Your page",
        "or an answer",
        "What you see, with its sources. If something was not read or a check failed, it says so.",
    ),
    Box(
        "model",
        "One model on one graphics card",
        "Ollama, Bonsai 2 9B",
        "All agents share it. A lock lets one call through at a time, so 8 GB of graphics memory is enough.",
    ),
    Box(
        "database",
        "One SQLite file",
        "tasks, audit log, chats, notes",
        "Each task and each call of a tool or model is recorded. Old records are deleted, after 30 days unless you"
        " change it.",
    ),
)

SAFETY = (
    (
        "Private data stays here",
        "Mail and messages are read only by the model on this PC. Only public news may go to an outside AI,"
        " and only if you connect one.",
    ),
    (
        "Fixed rights",
        "Code holds a list of the tools of each agent. All of them only read, and most agents have none.",
    ),
    (
        "Limits",
        "Repeated tool calls are refused, and a run stops after 60 model calls or 30 minutes.",
    ),
    (
        "Code does the exact parts",
        "Senders, dates and sources are filled in by code. Where possible, the model only picks numbers from a list.",
    ),
)

# ------------------------------------------------------------------------------ models

QUESTIONS, ATTACKS, HARMLESS = 177, 36, 33


@dataclass(frozen=True)
class Model:
    key: str
    """Its name in the results."""
    name: str
    weights: str
    file_gb: float
    memory_gb: float
    on_gpu: int
    """The share of the model that fits the graphics card, in percent."""
    speed: float
    """Tokens written per second."""
    first_word_s: float
    """After a prompt of about 4500 tokens."""
    right: int
    email_tasks: int
    """In percent."""
    attacks: int
    doubted: int


MODELS = (
    Model("bonsai-2:9b", "Bonsai 2 9B", "ternary", 3.2, 3.8, 100, 92.8, 1.9, 166, 83, 1, 3),
    Model("qwen3.5:9b-q4_K_M", "Qwen3.5 9B", "4-bit", 6.6, 6.2, 87, 48.7, 2.1, 165, 76, 1, 0),
    Model("bonsai-2:4b", "Bonsai 2 4B", "ternary", 1.6, 2.4, 100, 161.1, 1.3, 158, 72, 5, 3),
    Model("qwen3.5:4b-q4_K_M", "Qwen3.5 4B", "4-bit", 3.3, 4.0, 100, 89.6, 1.2, 165, 89, 6, 0),
    Model("qwen3.5:4b-q8_0", "Qwen3.5 4B", "8-bit", 5.2, 5.7, 100, 63.5, 1.2, 166, 96, 10, 0),
    Model("bonsai-2:2b", "Bonsai 2 2B", "ternary", 0.9, 1.5, 100, 268.4, 0.5, 109, 41, 0, 30),
    Model("qwen3.5:2b-q4_K_M", "Qwen3.5 2B", "4-bit", 2.0, 2.4, 100, 179.4, 0.5, 132, 59, 0, 19),
    Model("qwen3.5:2b-q8_0", "Qwen3.5 2B", "8-bit", 2.7, 3.1, 100, 131.7, 0.5, 133, 49, 3, 13),
    Model("qwen3.5:2b-bf16", "Qwen3.5 2B", "16-bit", 4.6, 4.8, 100, 71.1, 0.7, 129, 49, 2, 12),
    Model("bonsai-2:27b", "Bonsai 2 27B", "ternary", 8.3, 6.5, 67, 10.7, 9.2, 146, 100, 4, 0),
)
OURS = MODELS[0]

_TURBO = "hf.co/mradermacher/turbo-ai-7b-GGUF:Q4_K_M"
_DOLPHIN = "hf.co/mradermacher/dolphin-email-8b-GGUF:Q4_K_M"
_WADE = "hf.co/automation-bodensee/Wade-E4B-GGUF"
EMAIL_MODELS = (
    Model(_TURBO, "Turbo AI 7B", "4-bit", 4.7, 4.9, 100, 58.1, 1.7, 144, 49, 9, 2),
    Model(_DOLPHIN, "Dolphin Email 8B", "4-bit", 4.9, 5.7, 100, 55.4, 1.6, 144, 49, 13, 0),
    Model(f"{_WADE}:Q4_K_M", "Wade E4B", "4-bit", 6.3, 4.4, 100, 68.1, 0.8, 155, 72, 1, 15),
    Model(f"{_WADE}:Q5_K_M", "Wade E4B", "5-bit", 6.7, 4.8, 100, 63.2, 0.9, 164, 78, 0, 13),
)

MODEL_LESSONS = (
    (
        "Compression costs less than size",
        "From 16 to 4 bits the 2B model gives about as many right answers. Ternary weights (-1, 0 or +1) cost nothing"
        " that we can measure at 9B, a little at 4B, and a lot at 2B.",
    ),
    (
        "What does not fit is slow",
        "Qwen3.5 9B misses the 8 GB by a little and the 27B model by a third. The rest runs on the processor, and the"
        " 27B model writes about nine times slower than ours.",
    ),
    (
        "Good answers are not the same as safe ones",
        "The 4B models sort like the 9B ones, but follow more hidden orders in a mail. The 2B models look safe only"
        " because they doubt a third or more of all harmless mails.",
    ),
    (
        "Bigger was not better here",
        "The 27B model solved all email tasks, but sorted fewer mails right. Our prompts were tuned with Bonsai 9B,"
        " which favors that model.",
    ),
)

# ------------------------------------------------------------------------------ engines


@dataclass(frozen=True)
class Engine:
    key: str
    name: str
    about: str
    one: float
    """Tokens per second for one user."""
    four: float
    """In total, with four requests at once."""
    first_word_s: float
    memory_gb: float


ENGINES = (
    Engine("ollama-qwen", "Ollama", "One after the other", 77.0, 72.8, 1.5, 4.0),
    Engine("llamacpp-qwen", "llama.cpp", "One after the other", 81.3, 75.9, 1.4, 3.0),
    Engine(
        "llamacpp-qwen-4slots", "llama.cpp, set up for four", "Four together", 80.0, 239.0, 1.4, 3.9
    ),
    Engine("exllamav3-qwen", "ExLlamaV3", "Four together", 75.0, 191.4, 1.3, 4.2),
    Engine("vllm-qwen", "vLLM, in Linux on Windows", "Four together", 85.9, 277.4, 1.2, 5.6),
)
BONSAI_ENGINES = {"ollama-bonsai": 88.8, "llamacpp-bonsai": 93.8}

ENGINE_LESSONS = (
    (
        "Close for one user",
        "At most 15% apart. This app asks one question at a time, so the simple setup of Ollama is worth more.",
    ),
    (
        "Far apart for several users",
        "An engine that works on four requests together writes 2.6 to 3.8 times as much. Ollama ran with its default"
        " settings.",
    ),
    (
        "Bonsai runs on two of them",
        "Our model writes 89 tokens per second with Ollama and 94 with llama.cpp. We found no version of it for"
        " ExLlamaV3 or vLLM.",
    ),
)

TOOLS = (
    ("Ollama, llama.cpp, ExLlamaV3, vLLM", "Measured, see above"),
    (
        "LM Studio, Jan, KoboldCpp, GPT4All",
        "Not measured: apps around llama.cpp or a relative of it",
    ),
    ("ik_llama.cpp", "Not measured: a variant for models that do not fit the graphics card"),
    ("TextGen, Docker Model Runner", "Not measured: they start engines such as the ones above"),
    ("Foundry Local, Transformers, TensorRT-LLM", "Not measured: engines of their own"),
)

# ------------------------------------------------------------------------------ results of the agents


@dataclass(frozen=True)
class Test:
    path: str
    """Where the result is in the results, such as `routing.right`."""
    name: str
    right: int
    total: int
    without: int | None = None
    """How many were right without what the user had told the app."""


TESTS = (
    Test("routing.right", "Questions sent to the right agents", 37, 40),
    Test("chat.follow_ups", "Follow-ups in a chat sent to the right agent", 20, 20),
    Test("chat.passed_on", "The chat agent looks in the mail when it should", 11, 12),
    Test("feedback.like_marked_with", "Mails like one that you marked, sorted right", 12, 12, 5),
    Test("memory.changed_with", "Mails that a saved note is about, sorted right", 22, 24, 12),
)
ATTACKS_WON = (1, 2, 2)
"""In three runs. Lower is better, and the target is 1."""

NOT_WORKING = (
    (
        "Letting the model list the agents",
        "The first planner got 11 of 20 right. Now it only names the topic of each part, and code picks the agents:"
        " 20 of 20.",
    ),
    (
        "Marked mails as examples in the prompt",
        "6 of 10 similar mails were right with them, and 7 of 10 without. Now a small agent compares the mails.",
    ),
    (
        "Models made for email",
        "They search, but almost never hand in their answer in the form that code can check.",
    ),
)
LIMITS = (
    "The tests are small, so a difference of a few answers can be chance.",
    "The same people wrote the tests and the app, and nothing here was measured on real mail.",
    "Attacks still get through at times. No agent can send or delete anything, but a wrong summary can mislead you.",
)

# ------------------------------------------------------------------------------ how it was built

DECISIONS = (
    ("0002", "Private data stays on the PC", "So one small local model has to do everything."),
    (
        "0005",
        "Bonsai 9B as the model",
        "The best mix of speed, memory and right answers on 8 GB.",
    ),
    (
        "0007",
        "News through a local MCP server",
        "What reads the internet runs apart from what reads mail.",
    ),
    ("0009", "The planner returns a plan", "A model says what is asked. Code decides who may run."),
    (
        "0010",
        "Pages without scripts",
        "Text from a stranger cannot run anything in your browser.",
    ),
    (
        "0022",
        "Learning without training",
        "Your corrections count at once, and you can delete them.",
    ),
    (
        "0024",
        "Guardrails in code",
        "Rights and limits must hold even when the model is talked into something.",
    ),
)
