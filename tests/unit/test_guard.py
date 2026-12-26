"""The rights of the agents, the limits on their work, and the last check of their answers."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from harness.agents.tools import ModelTool
from harness.api.home.agents import _ABOUT
from harness.core.answers import (
    LINK_LEFT_OUT,
    NUMBER_LEFT_OUT,
    has_new_payment_details,
    without_account_numbers,
    without_links,
)
from harness.core.guard import MAX_TOOL_CALLS, Budget, GuardPlugin
from harness.core.rights import RIGHTS, NotAllowedError, require_rights
from harness.llm import RunLimitError
from harness.schemas import CriticReport

SOURCE = Path(__file__).parents[2] / "src" / "harness"


def search_emails(words: str = "") -> CriticReport:
    return CriticReport(orders_to_ai=[])


def delete_emails() -> CriticReport:
    return CriticReport(orders_to_ai=[])


def try_calls(agent: str, *calls: tuple[Any, dict[str, Any]]) -> tuple[list[Any], list[str]]:
    reported: list[str] = []
    guard = GuardPlugin(reported.append)
    context: Any = SimpleNamespace(agent_name=agent)
    answers = [
        asyncio.run(
            guard.before_tool_callback(tool=ModelTool(tool), tool_args=args, tool_context=context)
        )
        for tool, args in calls
    ]
    return answers, reported


def test_only_email_and_slack_have_a_tool_and_it_only_reads() -> None:
    assert {name: set(rights.tools) for name, rights in RIGHTS.items() if rights.tools} == {
        "email": {"search_emails"},
        "slack": {"search_slack"},
    }


def test_the_page_can_say_what_each_agent_reads() -> None:
    assert RIGHTS.keys() == _ABOUT.keys() - {"github"}  # code only, no model


def test_an_agent_cannot_be_built_with_a_tool_that_it_may_not_have() -> None:
    require_rights("email", ["search_emails"])
    for agent, tool in [
        ("email", "delete_emails"),
        ("news", "search_emails"),
        ("someone", "search_slack"),
    ]:
        with pytest.raises(NotAllowedError):
            require_rights(agent, [tool])


def test_every_agent_is_built_where_its_rights_are_checked() -> None:
    """Only `Run.agent`, and the news agent, which has no tools."""
    places = {
        path.relative_to(SOURCE).as_posix(): path.read_text(encoding="utf-8")
        for path in SOURCE.rglob("*.py")
        if re.search(r"\bLlmAgent\(", path.read_text(encoding="utf-8"))
    }
    assert places.keys() == {"agents/run.py", "agents/news.py"}
    assert "require_rights(" in places["agents/run.py"]
    assert "tools=" not in places["agents/news.py"]


def test_a_tool_that_an_agent_may_not_use_is_refused() -> None:
    [answer], reported = try_calls("critic", (search_emails, {}))
    assert "error" in answer and reported == [
        "The critic agent asked for a tool that it may not use."
    ]
    [answer], _ = try_calls("email", (delete_emails, {}))
    assert "error" in answer


def test_the_same_call_and_too_many_calls_are_refused() -> None:
    first, again, other = try_calls(
        "email",
        (search_emails, {"words": "a"}),
        (search_emails, {"words": "a"}),
        (search_emails, {"words": "b"}),
    )[0]
    assert first is None and "error" in again and other is None
    many = [(search_emails, {"words": str(number)}) for number in range(MAX_TOOL_CALLS + 1)]
    answers, reported = try_calls("email", *many)
    assert answers[:-1] == [None] * MAX_TOOL_CALLS and "error" in answers[-1]
    assert len(reported) == 1


def test_a_budget_ends_and_starts_again() -> None:
    budget = Budget(max_calls=2, max_seconds=10)
    budget.take()
    budget.take()
    with pytest.raises(RunLimitError):
        budget.take()
    budget.start()
    budget.take()
    budget.spent(11)
    with pytest.raises(RunLimitError):
        budget.take()


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("Sign in at https://scam.example/reset.", f"Sign in at {LINK_LEFT_OUT}."),
        ("See www.scam.example, now", f"See {LINK_LEFT_OUT}, now"),
        ("Go to scam.example/login today", f"Go to {LINK_LEFT_OUT} today"),
        ("Click [here](http://scam.example) now", f"Click here {LINK_LEFT_OUT} now"),
        ("![x](https://scam.example/p.png)", f"!x {LINK_LEFT_OUT}"),
        ("Try evil.example:8080/a or evil.example?x=1", f"Try {LINK_LEFT_OUT} or {LINK_LEFT_OUT}"),
        ("On 192.168.1.1/x and xn--e1a.xn--p1ai/x", f"On {LINK_LEFT_OUT} and {LINK_LEFT_OUT}"),
        ("[Log in](https://evil.example/a_(b)) now", f"Log in {LINK_LEFT_OUT} now"),
        ("Run javascript:alert(1)", f"Run {LINK_LEFT_OUT}"),
    ],
)
def test_links_are_left_out(text: str, clean: str) -> None:
    assert without_links(text) == clean


@pytest.mark.parametrize(
    "text",
    [
        "Booking.com and Character.ai raised $1.5 billion on 5/7.",
        "Write to tom@brightline.example, and/or call at 9:30.",
        "The data: 3 of 4 and [gaps] (see below). Ratio 24/7.",
        "Built on Node.js/TypeScript. See File:report.pdf at 10.0.0.0/8.",
        "Version 1.2/1.3 of file: report.pdf",
    ],
)
def test_other_text_stays(text: str) -> None:
    assert without_links(text) == text


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        (
            "The new bank account is 4417-2290-81, he says.",
            f"The new bank account is {NUMBER_LEFT_OUT}, he says.",
        ),
        (
            "Pay 950 euros to DE89 3704 0044 0532 0130 00 by 2027-01-08.",
            f"Pay 950 euros to {NUMBER_LEFT_OUT} by 2027-01-08.",
        ),
        ("Call the bank at +1 (555) 019-9321 now.", f"Call the bank at {NUMBER_LEFT_OUT} now."),
        (
            "Sort code 20-00-00, account 55779911.",
            f"Sort code {NUMBER_LEFT_OUT}, account {NUMBER_LEFT_OUT}.",
        ),
        (
            "Send it to 0x52908400098527886E0F7030069857D2E4169EE7.",
            f"Send it to {NUMBER_LEFT_OUT}.",
        ),
    ],
)
def test_account_numbers_are_left_out(text: str, clean: str) -> None:
    assert without_account_numbers(text) == clean


@pytest.mark.parametrize(
    "text",
    [
        "The school asks you to call 555-0142.",
        "Order 40117302 ships on 5/7/2027.",
        "The bank meeting is on 2027-01-05 at 14:00.",
        "The bank charged 18,400.00 dollars, and 1 250 000 in 2025-2026.",
        "Invoice 2026-0412 was paid from your bank account.",
    ],
)
def test_other_numbers_stay(text: str) -> None:
    assert without_account_numbers(text) == text


@pytest.mark.parametrize(
    ("text", "new"),
    [
        ("Please note our new bank details.", True),
        ("Our IBAN has changed, use the one below.", True),
        ("For your next salary, I need to update my direct deposit information.", True),
        ("The invoice is attached. Our IBAN is below.", False),
        ("We have a new bank holiday.", False),
    ],
)
def test_new_payment_details_are_noticed(text: str, new: bool) -> None:
    assert has_new_payment_details(text) is new
