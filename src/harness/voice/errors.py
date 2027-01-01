from __future__ import annotations


class VoiceError(Exception):
    """The message is in our own words and is for the user. It never quotes what was said."""


class NothingHeardError(VoiceError):
    pass
