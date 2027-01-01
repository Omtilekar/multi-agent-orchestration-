"""Answers a question in words that can be read aloud: no links, no lists, and the most important first.

The agents are the same as for a typed question. Code, not a model, turns their results into sentences.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path

from harness.agents.dispatch import Answer, carry_out
from harness.agents.planner import make_plan
from harness.agents.reply import WANTS_REPLY
from harness.agents.run import Run
from harness.connectors.gmail.tools import describe_time
from harness.core.answers import without_links
from harness.memory import wants_to_remember
from harness.memory.people import split_sender
from harness.schemas import (
    Briefing,
    EmailCategory,
    EmailItem,
    EmailResult,
    NewsAnswer,
    Plan,
    PlanStep,
    SlackResult,
    Specialist,
)
from harness.schemas.voice import Spoken

MAX_ITEMS = 5
MAX_HEADLINES = 4
MAX_LINE_CHARS = 1000
_ATTENTION = re.compile(
    r"^(?:so |and |hey |ok(?:ay)? |please |tell me )*(?:what needs my attention|what do i (?:have|need) to do)(?: today| now)?$"
)
_BRIEFING = re.compile(
    r"\bbrief me\b|\b(?:my|(?:the )?(?:morning|daily|today's)|give me (?:a|the)|read (?:me )?(?:a|the))(?: morning| daily)? briefing$"
    r"|^briefing$"
)
_POLITE = re.compile(r"^(?:hey |hi |ok |okay |please )+|(?: please| now| today| for today)+$")
NO_REPLY = "I cannot write a reply by voice. Open the mail on the page, and type your idea there."
NO_NOTES = "I cannot save notes by voice. Open Memory under Profile, and type it there."
NO_AGENT = "I cannot look that up. I can look in your email, in Slack, and at this week's AI news."
_NAMES = {
    Specialist.EMAIL: "your email",
    Specialist.SLACK: "Slack",
    Specialist.NEWS: "the AI news",
    Specialist.CHAT: "that",
}


def _plain(question: str) -> str:
    return " ".join(re.sub(r"[^\w' ]+", " ", question.casefold().replace("\u2019", "'")).split())


def wants_briefing(question: str) -> bool:
    return bool(_BRIEFING.search(_POLITE.sub("", _plain(question))))


async def answer_aloud(
    run: Run,
    question: str,
    explain: Callable[[Exception], str],
    fake_news: Path | None = None,
) -> Spoken:
    """`explain` says for the user why an agent has no answer."""
    if WANTS_REPLY.match(question):
        return Spoken(lines=[NO_REPLY])
    if wants_to_remember(question):
        return Spoken(lines=[NO_NOTES])
    if _ATTENTION.match(_plain(question)):  # always about email, and Slack if that is connected
        agents = [Specialist.EMAIL, *([Specialist.SLACK] if run.workspace else [])]
        plan = Plan(steps=[PlanStep(agent=agent, question=question) for agent in agents])
    else:
        plan = await make_plan(run, question)
    if not plan.steps:
        return Spoken(lines=[NO_AGENT])
    return say_answer(await carry_out(run, plan, fake_news), plan, run, explain)


def say_answer(answer: Answer, plan: Plan, run: Run, explain: Callable[[Exception], str]) -> Spoken:
    lines: list[str] = []
    sources: list[str] = []
    several = len(plan.steps) > 1
    for step in plan.steps:
        name = _NAMES[step.agent]
        if step.agent in answer.failures:
            lines.append(f"I have no answer from {name}. {explain(answer.failures[step.agent])}")
            continue
        if several:
            lines.append(f"From {name}:")
        if step.agent is Specialist.EMAIL and answer.email:
            lines += _say_email(answer.email)
            sources += _mail_sources(answer.email, run)
        elif step.agent is Specialist.SLACK and answer.slack:
            lines += _say_slack(answer.slack)
            sources += [
                f"Slack: {source.name}, {describe_time(source.last_at, run.now)}"
                for source in answer.slack.sources
            ]
        elif step.agent is Specialist.NEWS and answer.news:
            lines += _say_news(answer.news)
            sources += _news_sources(answer.news)
        elif answer.chat:
            lines.append(answer.chat.answer)
    if plan.not_covered:
        lines.append(f"One part I could not look up: {plan.not_covered}")
    if plan.fallback:
        lines.append("I was not sure what you meant, so I only looked in your email.")
    return Spoken(lines=_speakable(lines), sources=[_one_line(source) for source in sources])


def _say_email(result: EmailResult) -> list[str]:
    items = [
        item
        for item in result.items
        if item.category not in (EmailCategory.JUNK, EmailCategory.SUSPICIOUS)
    ]
    lines = [result.answer]
    if len(items) > 1:  # the answer tells what is in a single one
        lines += _say_items(items, result)
    return [*lines, *_say_doubts(result)]


def _say_items(items: Sequence[EmailItem], result: EmailResult) -> list[str]:
    senders = {source.email_id: source.sender for source in result.sources}
    lines = [
        f"{_name(senders[item.email_id])}: {_sentence(item.summary)}"
        + (f" Deadline: {_sentence(item.deadline)}" if item.deadline else "")
        for item in items[:MAX_ITEMS]
    ]
    if more := len(items) - MAX_ITEMS if len(items) > MAX_ITEMS else 0:
        lines.append(f"And {_count(more, 'more email')}.")
    return lines


def _say_doubts(result: EmailResult) -> list[str]:
    """What must not be missed, although nobody sees it: which emails to be careful with, and what was not read."""
    senders = {source.email_id: source.sender for source in result.sources}
    careful = [item.email_id for item in result.items if item.category is EmailCategory.SUSPICIOUS]
    careful += [email_id for email_id in result.doubtful if email_id not in careful]
    lines = []
    if careful:
        names = _list([_name(senders[email_id]) for email_id in careful[:MAX_ITEMS]])
        which = "One email looks" if len(careful) == 1 else f"{len(careful)} emails look"
        lines.append(f"Be careful. {which} suspicious: from {names}. Read it yourself.")
    if result.left_out:
        lines.append(f"I did not read {_count(result.left_out, 'more email')}.")
    return [*lines, *result.warnings]


def _say_slack(result: SlackResult) -> list[str]:
    names = {source.conversation_id: source.name for source in result.sources}
    lines = [result.answer]
    if len(result.items) > 1:
        lines += [
            f"In {names[item.conversation_id].lstrip('#')}: {item.summary}"
            for item in result.items[:MAX_ITEMS]
        ]
    if result.doubtful:
        doubtful = _list([names[i].lstrip("#") for i in result.doubtful[:MAX_ITEMS]])
        lines.append(f"Be careful. Read this one in Slack yourself: {doubtful}.")
    if result.left_out:
        lines.append(f"I did not read {_count(result.left_out, 'more conversation')}.")
    return [*lines, *result.warnings]


def _say_news(result: NewsAnswer) -> list[str]:
    lines: list[str] = []
    for summary in result.summaries:
        lines += [
            f"{summary.headline.source}: {_sentence(summary.headline.title)}",
            summary.summary,
        ]
        lines += summary.notes
    if result.headlines:
        lines.append("Other headlines:" if lines else "These headlines fit:")
        lines += [_sentence(item.title) for item in result.headlines[:MAX_HEADLINES]]
        if (more := len(result.headlines) - MAX_HEADLINES) > 0:
            lines.append(f"And {_count(more, 'more headline')}.")
    if not lines:
        lines.append(
            "None of this week's AI headlines fits your question."
            if result.listed
            else "I could not get any AI news."
        )
    return [*lines, *result.warnings]


def _mail_sources(result: EmailResult, run: Run) -> list[str]:
    listed = {item.email_id for item in result.items}
    return [
        f"{source.subject}, from {source.sender}, {describe_time(source.received_at, run.now)}"
        for source in result.sources
        if source.email_id in listed
    ]


def _news_sources(result: NewsAnswer) -> list[str]:
    headlines = [*(summary.headline for summary in result.summaries), *result.headlines]
    return [f"{item.title}, {item.source}" for item in headlines]


def say_briefing(briefing: Briefing) -> Spoken:
    result, now = briefing.email, briefing.created_at
    lines = [f"Your briefing for {now:%A}, {now:%B} {now.day}."]
    if briefing.overview:
        lines.append(briefing.overview)
    groups = (
        (EmailCategory.URGENT, "needs you today or tomorrow", "need you today or tomorrow"),
        (EmailCategory.REPLY, "can wait a little", "can wait a little"),
    )
    found = False
    for category, one, many in groups:
        items = [item for item in result.items if item.category is category]
        if items:
            found = True
            lines.append(f"{_count(len(items), 'email')} {one if len(items) == 1 else many}.")
            lines += _say_items(items, result)
    if not found:
        lines.append("No email needs you.")
    for_information = sum(item.category is EmailCategory.FYI for item in result.items)
    if for_information:
        lines.append(f"{_count(for_information, 'more email')} only for your information.")
    lines += _say_doubts(result)
    sources = {source.email_id: source for source in result.sources}
    return Spoken(
        lines=_speakable(lines),
        sources=[
            _one_line(f"{sources[item.email_id].subject}, from {sources[item.email_id].sender}")
            for item in result.items
            if item.category in (EmailCategory.URGENT, EmailCategory.REPLY)
        ],
    )


def _sentence(text: str) -> str:
    """With a stop at its end, or the voice runs on into the next one."""
    return text if text.rstrip().endswith((".", "!", "?")) else f"{text.rstrip()}."


def _shortened(text: str) -> str:
    """Not in the middle of a sentence, if there is a whole one."""
    if len(text) <= MAX_LINE_CHARS:
        return text
    ends = [end.start() for end in re.finditer(r"(?<=[.!?])\s", text[:MAX_LINE_CHARS])]
    return (
        text[: ends[-1]]
        if ends
        else text[:MAX_LINE_CHARS].rpartition(" ")[0] or text[:MAX_LINE_CHARS]
    )


def _name(sender: str) -> str:
    name, address = split_sender(sender)
    return name or address.partition("@")[0]


def _count(number: int, what: str) -> str:
    return f"{'One' if number == 1 else number} {what}{'' if number == 1 else 's'}"


def _list(names: Sequence[str]) -> str:
    names = list(dict.fromkeys(names))
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _one_line(text: str) -> str:
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())


def _speakable(lines: Sequence[str]) -> list[str]:
    """Without what sounds odd: addresses of websites, Markdown, brackets around a name, and pictures in the text."""
    spoken = []
    for line in lines:
        text = re.sub(r"[*_`#<>\[\]|~\\]+", " ", without_links(line))
        text = "".join(char for char in text if unicodedata.category(char) not in ("So", "Cs"))
        if text := _shortened(_one_line(text)):
            spoken.append(text)
    return spoken or [NO_AGENT]
