"""Whether a mail or a message is from somebody that the user named."""

from __future__ import annotations

import re
from collections.abc import Sequence


def is_one_of(sender: str, people: Sequence[str]) -> bool:
    """Whether the name or the address is one of `people`. All words of a name must be there, so that "Ada" fits
    "Ada Lovelace" but not "Adam"."""
    name, address = split_sender(sender)
    address = address.casefold()
    words = set(re.findall(r"\w+", name.casefold()))
    for person in people:
        wanted = person.casefold()
        if "@" in wanted:
            if address == wanted or (wanted.startswith("@") and address.endswith(wanted)):
                return True
        elif (parts := set(re.findall(r"\w+", wanted))) and parts <= words:
            return True
    return False


def split_sender(header: str) -> tuple[str, str]:
    """Name and address, either of them maybe empty. Not `parseaddr`: it gives up on a name with a comma, which has
    lost its quotes by now, and an address inside the name must not count as one."""
    if found := re.fullmatch(r"(.*)<([^<>\s]+@[^<>\s]+)>\s*", header, re.DOTALL):
        return re.sub(r"\S*@\S*", "", found[1]).strip(' "'), found[2]
    if re.fullmatch(r"\s*[^<>\s]+@[^<>\s]+\s*", header):
        return "", header.strip()
    return header.strip(), ""
