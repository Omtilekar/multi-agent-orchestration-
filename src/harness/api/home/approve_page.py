"""Asks the user before a reply is sent: who gets it, and every word of it."""

from __future__ import annotations

from harness.agents.critic import DOUBTFUL_NOTE
from harness.agents.reply import LINK_NOTE, has_link
from harness.api.dashboard.html import Child, element, multiline
from harness.api.home.desk import Desk, Reply
from harness.api.home.parts import clock
from harness.core.approval import Proposal
from harness.memory.people import split_sender
from harness.schemas import Email, NewReply

OTHER_ADDRESS_NOTE = (
    "The answer goes to another address than the one that the mail came from. That is common for shared mailboxes,"
    " and also a known trick. Send it only if you expect that address."
)


def may_send(desk: Desk, email: Email) -> bool | None:
    """None if no answer to this mail can be sent from here, and False if sending is not connected."""
    return desk.sending_is_connected() if desk.can_send_to(email) else None


def warnings(desk: Desk, email: Email, reply: Reply, action: NewReply) -> list[str]:
    """What the user should look at before they say yes, in our own words."""
    draft = reply.slot.value
    found = [note for note in (draft.warnings if draft else []) if note != LINK_NOTE]
    if action.to.casefold() != split_sender(email.sender)[1].casefold():
        found.insert(0, OTHER_ADDRESS_NOTE)
    if desk.sorting.value and email.id in desk.sorting.value.doubtful:
        found.append(DOUBTFUL_NOTE)
    if has_link(action.text):
        found.append(LINK_NOTE)
    return list(dict.fromkeys(found))


def review_part(
    desk: Desk,
    email: Email,
    reply: Reply,
    proposal: Proposal[NewReply],
    address: str,
    query: str,
) -> list[Child]:
    """Shows the prepared reply itself, not the draft, so that what is sent is what is seen here."""
    action = proposal.action
    return [
        element("h2", "Send this reply?"),
        element(
            "div",
            element(
                "dl",
                element("dt", "To"),
                element("dd", action.to),
                element("dt", "Subject"),
                element("dd", action.subject),
            ),
            element("p", multiline(action.text), class_="letter"),
            class_="outgoing",
        ),
        *(element("p", note, class_="problem") for note in warnings(desk, email, reply, action)),
        element(
            "div",
            element(
                "form",
                element("input", type="hidden", name="proposal", value=proposal.id),
                element("button", "Yes, send it", type="submit", class_="primary"),
                method="post",
                action=f"{address}/send{query}",
            ),
            element(
                "form",
                element("button", "No, change it", type="submit"),
                method="post",
                action=f"{address}/back{query}",
            ),
            class_="end",
        ),
        element(
            "p",
            "Nothing is sent before you click Yes. After that it cannot be taken back.",
            class_="quiet",
        ),
    ]


def sent_part(reply: Reply, *, made_up: bool) -> list[Child]:
    """On its way, or sent."""
    sent, at = reply.sending.value, reply.sending.updated_at
    if sent is None:
        return [element("h2", "Your reply"), element("p", "Sending...", class_="working")]
    after = "You find it in Gmail under Sent. To write again, go on there."
    if made_up:
        after = "Only pretended: this is made-up data, so nothing has left this PC."
    when = f" at {clock(at)}" if at else ""
    return [
        element("h2", "Your reply"),
        element("p", f"Sent to {sent.to}{when}.", class_="note", role="status"),
        element("p", multiline(sent.text), class_="letter"),
        element("p", after, class_="quiet"),
    ]
