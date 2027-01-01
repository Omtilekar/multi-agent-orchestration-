"""What the overview says about the project. `tests/unit/test_dashboard.py` checks the roadmap and results
against the files they come from."""

from __future__ import annotations

from dataclasses import dataclass

AUTHOR = "Om Tilekar"
GITHUB_URL = "https://github.com/Omtilekar/multi-agent-orchestration-"


@dataclass(frozen=True)
class Part:
    """A box in the architecture picture."""

    key: str
    name: str
    hint: str
    text: str


PARTS = (
    Part(
        "question",
        "You ask",
        "terminal or chat",
        "One question, a whole chat, or the daily briefing. The question is all that the planner sees.",
    ),
    Part(
        "planner",
        "Planner",
        "picks the agents",
        "Splits the question into parts and picks who answers each one. It has no tools, so nothing it"
        " reads can make it act. For the briefing it is skipped: that is always about email.",
    ),
    Part(
        "email",
        "Email agent",
        "searches and sorts",
        "Searches the inbox and sorts what it finds into urgent, reply, good to know, junk and"
        " suspicious. Code, not the model, fills in senders and dates.",
    ),
    Part(
        "news",
        "News agent",
        "picks and sums up",
        "Picks the headlines that fit the question and sums up at most two articles. It never sees"
        " anything from the inbox.",
    ),
    Part(
        "chat",
        "Chat agent",
        "remembers",
        "Answers from earlier chats, so that follow-ups such as “And when is it due?” work. It cannot"
        " look anything up.",
    ),
    Part(
        "critic",
        "Critic",
        "checks every draft",
        "Compares the email agent's draft with the emails and sends it back at most twice. It also flags"
        " emails that try to give orders to an AI.",
    ),
    Part(
        "synthesizer",
        "Synthesizer",
        "briefing only",
        "Writes the opening sentence of the daily briefing from the checked summaries. Code writes the"
        " rest.",
    ),
    Part(
        "answer",
        "Answer",
        "with its sources",
        "What is said about email or news names its source. If something was not read or a check"
        " failed, the answer says so.",
    ),
    Part(
        "gmail",
        "Gmail",
        "agents only read",
        "The agents can only read. A reply is sent only after you have seen it and said yes, with a sign-in of its own.",
    ),
    Part(
        "sites",
        "8 AI news sites",
        "public pages",
        "A separate local MCP server reads their public feeds. It gets no personal data and can reach"
        " no other address.",
    ),
    Part(
        "gpu",
        "One model on one graphics card",
        "Ollama · Bonsai 9B",
        "All agents share one local model. A lock lets one call through at a time, so an 8 GB graphics"
        " card is enough.",
    ),
    Part(
        "database",
        "One SQLite file",
        "tasks · audit log · chats",
        "Every task, tool call and model call is recorded, and this dashboard shows them. What is"
        " older than 30 days is deleted at the next start, unless you set another limit.",
    ),
)

AGENT_NAMES = {
    part.key: part.name
    for part in PARTS
    if part.key in {"planner", "email", "news", "chat", "critic", "synthesizer"}
} | {
    "reply": "Reply agent",
    "slack": "Slack agent",
    "summary": "Summary agent",
    "alike": "Matching agent",
    "relevance": "Relevance agent",
    "meetings": "Meeting agent",
    "memory": "Memory agent",
    "search": "Search agent",
    "calendar": "Google Calendar",
    "outbox": "Sending a reply",
    "github": "GitHub update",
}


@dataclass(frozen=True)
class Result:
    name: str
    right: int
    total: int


RESULTS = (
    Result("Questions sent to the right agents", 37, 40),
    Result("Follow-ups in a chat sent to the right agent", 20, 20),
    Result("Chat questions passed on correctly", 11, 12),
)

PROMISES = (
    (
        "No email in the cloud",
        "The model runs on this PC, and no email is given to one in the cloud.",
    ),
    (
        "Nothing goes out without your yes",
        "No agent can send, delete, label or post anything. Only you can send a reply or add a meeting.",
    ),
    ("Agents are kept apart", "The news agent never sees what the email agent found."),
    ("Everything is on record", "Each step of each run can be looked up on the pages here."),
)

STACK = (
    ("Google ADK", "agents and graphs"),
    ("Ollama", "runs the local model"),
    ("Bonsai 9B", "chosen by our own benchmark"),
    ("MCP", "connects the news sites"),
    ("Pydantic", "checks each model answer"),
    ("SQLite", "tasks, audit log, chats"),
    ("Python 3.12", "strictly typed and tested"),
)

ROADMAP = (
    ("M0", "Runtime and made-up data", "Done"),
    ("M1", "Email agent and briefing", "In progress"),
    ("M2", "Planner", "Done"),
    ("M3", "Critic", "Done"),
    ("M4", "Chat and memory", "Done"),
    ("M5", "Dashboard", "Done"),
    ("M6", "More MCP connectors", "In progress"),
    ("M7", "Desktop app", "Planned"),
    ("M8", "Slack", "In progress"),
)
