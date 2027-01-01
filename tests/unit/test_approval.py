"""A yes counts once, and only for what was shown."""

from __future__ import annotations

from harness.core.approval import Approvals


def test_a_yes_counts_once() -> None:
    approvals = Approvals[str]()
    proposal = approvals.propose("mail", "send A")
    assert approvals.waiting("mail") == proposal
    assert approvals.approve("mail", proposal.id) == "send A"
    assert approvals.approve("mail", proposal.id) is None
    assert approvals.waiting("mail") is None


def test_a_yes_to_an_older_version_does_nothing() -> None:
    approvals = Approvals[str]()
    old = approvals.propose("mail", "send A")
    new = approvals.propose("mail", "send B")
    assert old.id != new.id
    assert approvals.approve("mail", old.id) is None
    assert approvals.waiting("mail") == new, "the user can still say yes to the new one"


def test_a_yes_does_not_count_for_something_else() -> None:
    approvals = Approvals[str]()
    one, other = approvals.propose("one", "send A"), approvals.propose("other", "send B")
    assert approvals.approve("other", one.id) is None
    for wrong in ("", "ä", "x" * 5000):
        assert approvals.approve("other", wrong) is None
    approvals.withdraw("one")
    assert approvals.approve("one", one.id) is None
    approvals.withdraw_all()
    assert approvals.approve("other", other.id) is None
