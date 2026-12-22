import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.search_query import SearchQuery

# The search box's rules, shared by account search and organization search
# (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = pytest.mark.story("SCH.D1.US.J1.A1")

# What a person types into a search box. Surrounding whitespace is trimmed and
# the result must be MIN_LEN..MAX_LEN characters. Only letters and digits are
# kept: every other character separates words, so search operators and SQL can
# never reach a database (docs/plans/11-search.md, Decision 6). Words are
# lowercased, one-letter words are dropped, and at most MAX_WORDS words are
# allowed. The raw text is never exposed: adapters only ever get `.words`.


def test_min_length_is_2() -> None:
    assert SearchQuery.MIN_LEN == 2


def test_max_length_is_100() -> None:
    assert SearchQuery.MAX_LEN == 100


def test_max_words_is_5() -> None:
    assert SearchQuery.MAX_WORDS == 5


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("a" * SearchQuery.MIN_LEN, id="min_len"),
        pytest.param("a" * SearchQuery.MAX_LEN, id="max_len"),
    ],
)
def test_accepts_boundary_length(text: str) -> None:
    SearchQuery(text)


def test_rejects_above_max_length() -> None:
    # A huge search would only make the database work harder for nothing.
    with pytest.raises(BusinessTypeError):
        SearchQuery("a" * (SearchQuery.MAX_LEN + 1))


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("   ", id="spaces_only"),
        pytest.param("a", id="one_letter"),
        pytest.param(" t ", id="one_letter_padded"),
    ],
)
def test_rejects_blank_or_too_short(text: str) -> None:
    # Trimming comes first, so " t " is one character, not three.
    with pytest.raises(BusinessTypeError):
        SearchQuery(text)


def test_length_is_checked_after_trimming() -> None:
    padded = f"  {'a' * SearchQuery.MAX_LEN}  "

    assert SearchQuery(padded).words == ("a" * SearchQuery.MAX_LEN,)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("tony-stark", ("tony", "stark"), id="hyphen"),
        pytest.param("charles.xavier@xmen.org", ("charles", "xavier", "xmen", "org"), id="email"),
        pytest.param("peter_parker", ("peter", "parker"), id="underscore"),
        pytest.param("mid sun", ("mid", "sun"), id="space"),
    ],
)
def test_every_character_that_is_not_a_letter_or_digit_splits_words(text: str, expected: tuple[str, ...]) -> None:
    # The same rule the stored text goes through, so a username or an email
    # address is searchable word by word (Decision 6).
    assert SearchQuery(text).words == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("'); DROP TABLE users;--", ("drop", "table", "users"), id="sql"),
        pytest.param("mid:* & sun | !x", ("mid", "sun"), id="tsquery_operators"),
    ],
)
def test_search_operators_and_sql_become_plain_words(text: str, expected: tuple[str, ...]) -> None:
    # An allow-list, not a deny-list: nothing but letters and digits survives,
    # so Postgres's to_tsquery() never sees one of its own operators.
    assert SearchQuery(text).words == expected


def test_lowercases_words() -> None:
    # Postgres's "simple" configuration and Elasticsearch's lowercase filter
    # both compare lowercase words, so the query is lowercased once, here.
    assert SearchQuery("Mid Sun").words == ("mid", "sun")


def test_keeps_accented_letters_and_digits() -> None:
    assert SearchQuery("Zoë 42nd").words == ("zoë", "42nd")


def test_drops_one_letter_words() -> None:
    # A one-letter prefix matches almost everything, so it narrows nothing.
    assert SearchQuery("a tony").words == ("tony",)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("a b c", id="only_one_letter_words"),
        pytest.param("!!!", id="no_letters_or_digits"),
    ],
)
def test_rejects_text_with_no_word_of_two_letters_or_more(text: str) -> None:
    with pytest.raises(BusinessTypeError):
        SearchQuery(text)


def test_accepts_max_words() -> None:
    assert SearchQuery("aa bb cc dd ee").words == ("aa", "bb", "cc", "dd", "ee")


def test_rejects_above_max_words() -> None:
    with pytest.raises(BusinessTypeError):
        SearchQuery("aa bb cc dd ee ff")


def test_counts_words_after_dropping_one_letter_words() -> None:
    # "at most 5 words ... (one-letter words are skipped)": the one-letter
    # words don't count, so this is one word.
    assert SearchQuery("a b c d e f tony").words == ("tony",)
