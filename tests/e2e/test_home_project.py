"""The Project tab of `harness --home`, over HTTP."""

from __future__ import annotations

import re

import pytest
from test_home import Page, ollama, open_page, page, portal

__all__ = ["ollama", "open_page", "page", "portal"]  # the fixtures

PAGES = {
    "/project": "Kept apart from each other",
    "/project/models": "Bonsai 2 27B",
    "/project/engines": "ExLlamaV3",
    "/project/results": "37 of 40",
    "/project/built": "Google ADK",
}


@pytest.mark.parametrize(("address", "words"), PAGES.items())
def test_the_pages_of_the_project_tab(page: Page, address: str, words: str) -> None:
    text = page.get(address)
    assert words in text
    assert '<a href="/project" aria-current="page">Project</a>' in text
    assert f'<a href="{address}" aria-current="page">' in text.partition("<main>")[2]
    assert "<script" not in text and 'http-equiv="refresh"' not in text


def test_the_tab_is_in_both_modes(page: Page) -> None:
    assert ">Project</a>" in page.get("/")
    page.post("/profile/mode", on="on")
    assert ">Project</a>" in page.get("/")


def test_each_box_of_the_picture_leads_to_its_text(page: Page) -> None:
    text = page.get("/project")
    boxes = re.findall(r'<a href="#([\w-]+)" class="box', text)
    assert len(boxes) > 10
    for box in boxes:
        assert text.count(f'id="{box}"') == 1


def test_an_unknown_page_is_not_found(page: Page) -> None:
    for address in ("/project/other", "/project/models/x"):
        assert page.send("GET", address)[0] == 404


def test_refresh_leads_back_to_the_tab(page: Page) -> None:
    assert page.send("POST", "/refresh", {"back": "/project"})[2] == "/project"
