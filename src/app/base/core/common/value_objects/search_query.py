from dataclasses import dataclass
from typing import ClassVar

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.base import ValueObject


@dataclass(frozen=True, slots=True, repr=False)
class SearchQuery(ValueObject):
    """
    What a person types into a search box, turned into the words a search
    adapter matches as prefixes (docs/plans/11-search.md, SCH.D1.US.J1.A1).

    The raw text is never kept: adapters only ever get `words`. That is the
    injection defense (Decision 6). Every character that isn't a letter or a
    digit separates words, so Postgres's to_tsquery() operators (& | ! : * ( ))
    and anything SQL-like can't survive into a query. This is an allow-list:
    it can't miss a character the way a list of bad characters can.

    The stored text goes through the same rule on the database side, so
    `charles.xavier@xmen.org` is searchable as the words charles, xavier, xmen
    and org, and `tony-stark` as tony and stark.

    Words are lowercased, because both backends compare lowercase words.
    One-letter words are dropped: a one-letter prefix matches almost
    everything, so it narrows nothing. At least one word must remain.
    """

    # Counted after trimming, on the text as typed.
    MIN_LEN: ClassVar[int] = 2
    MAX_LEN: ClassVar[int] = 100
    # Counted after one-letter words are dropped ("at most 5 words ... one-letter
    # words are skipped", SCH.D1.US.J1.A1).
    MAX_WORDS: ClassVar[int] = 5
    MIN_WORD_LEN: ClassVar[int] = 2

    words: tuple[str, ...]

    def __init__(self, text: str) -> None:
        # Same trim-then-validate shape as Description: padding never counts
        # toward the length.
        trimmed = text.strip()
        self._validate_length(trimmed)
        words = self._split_into_words(trimmed)
        self._validate_words(words)
        object.__setattr__(self, "words", words)

    @classmethod
    def _validate_length(cls, text: str) -> None:
        # The messages never repeat what was typed.
        if len(text) < cls.MIN_LEN or len(text) > cls.MAX_LEN:
            raise BusinessTypeError(f"{cls.__name__} must be between {cls.MIN_LEN} and {cls.MAX_LEN} characters.")

    @classmethod
    def _split_into_words(cls, text: str) -> tuple[str, ...]:
        # str.isalnum() is Unicode-aware, so accented letters (Zoë) are kept.
        spaced = "".join(char if char.isalnum() else " " for char in text)
        return tuple(word for word in spaced.lower().split() if len(word) >= cls.MIN_WORD_LEN)

    @classmethod
    def _validate_words(cls, words: tuple[str, ...]) -> None:
        if not words:
            raise BusinessTypeError(
                f"{cls.__name__} must contain at least one word of {cls.MIN_WORD_LEN} letters or digits."
            )
        if len(words) > cls.MAX_WORDS:
            raise BusinessTypeError(f"{cls.__name__} can contain at most {cls.MAX_WORDS} words.")
