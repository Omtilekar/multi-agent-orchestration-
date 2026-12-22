"""Manual check of real Gmail, after `harness --login`: `uv run pytest -m integration`.

Prints counts only. pytest shows the values in a failed `assert` and the arguments of a function that
raised, so never let either hold email text or a token.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from harness.connectors.gmail import AccessToken, GmailInbox, InboxError, WindowsSignInStore


@pytest.mark.integration
def test_reads_the_last_week() -> None:
    now = datetime.now().astimezone()
    problem = ""
    try:
        inbox = GmailInbox(AccessToken(WindowsSignInStore()))
        found = inbox.search([], now - timedelta(days=7), False)
    except InboxError as error:
        problem = str(error)
    if problem:
        pytest.fail(problem, pytrace=False)

    count = len(found.emails)
    empty = sum(not email.body for email in found.emails)
    unnamed = sum(not email.sender for email in found.emails)
    times = [email.received_at for email in found.emails]
    print(f"{count} emails read, {len(found.not_loaded)} more, {empty} without text")
    assert unnamed == 0
    assert times == sorted(times, reverse=True)
