"""The models that the app offers, and which one suits a PC.

All are sizes of one family, because the prompts were written and tested with its 9b model (ADR 0005). Sizes
are from https://ollama.com/library/bonsai-2/tags on 2026-12-25.
"""

from __future__ import annotations

from dataclasses import dataclass

from harness.core.hardware import Pc


@dataclass(frozen=True)
class ModelChoice:
    name: str
    """In Ollama."""
    title: str
    download_gb: float
    about: str


SMALL = ModelChoice(
    "bonsai-2:2b",
    "Small",
    0.9,
    "For a PC with little memory. Quick, but it gets a lot wrong and doubts harmless mail: check what it says.",
)
LIGHT = ModelChoice(
    "bonsai-2:4b",
    "Light",
    1.6,
    "For a laptop without a strong graphics card. It gets more wrong than Standard.",
)
STANDARD = ModelChoice(
    "bonsai-2:9b",
    "Standard",
    3.2,
    "For a graphics card with 6 GB or more. My day was built and tested with this one.",
)
LARGE = ModelChoice(
    "bonsai-2:27b",
    "Large",
    8.3,
    "For a graphics card with 12 GB or more. Slower, and it sorted mail worse than Standard in our tests.",
)
CHOICES = (SMALL, LIGHT, STANDARD, LARGE)

# With the text that it reads, the 9b model took 3.7 GB (ADR 0005), and Windows needs some as well.
_CARD_FOR_STANDARD_GB = 6
_CARD_FOR_LIGHT_GB = 4
_RAM_FOR_LIGHT_GB = 16


def suggest(pc: Pc) -> ModelChoice:
    """Never the large one: it sorted mail worse (docs/local-inference.md), and is slower. If nothing is known, the one that was tested."""
    if pc.graphics_gb is None and pc.ram_gb is None:
        return STANDARD
    card, ram = pc.graphics_gb or 0, pc.ram_gb or 0
    if card >= _CARD_FOR_STANDARD_GB:
        return STANDARD
    if card >= _CARD_FOR_LIGHT_GB or ram >= _RAM_FOR_LIGHT_GB:
        return LIGHT
    return SMALL
