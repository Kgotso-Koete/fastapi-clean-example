"""
The one-time token a password-reset or email-verification link carries (docs/plans/17-security.md,
Step 4a).

SEC.D4.US.J1.A1: a user wants to reset a forgotten password by email, so that they're not locked
out for good. SEC.D4.US.J2.A1: a user wants to confirm their email address, so that nobody else can
claim it. Both send a link holding a random token that only the email's reader knows. The token is
256 bits from the operating system's secure random source, the size the API keys use (Step 4a of
the design: "256-bit random"), so guessing one is hopeless. A token a client sends back is checked
for its shape before anything looks it up, and its value never shows in a log line or a traceback.
"""

import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.one_time_token import OneTimeToken

pytestmark = [pytest.mark.story("SEC.D4.US.J1.A1"), pytest.mark.story("SEC.D4.US.J2.A1")]


def test_a_new_token_is_43_url_safe_characters() -> None:
    # 32 random bytes written in URL-safe base64, with no padding: 43 characters of letters,
    # digits, "-" and "_", which travel in a link without escaping.
    token = OneTimeToken.generate()

    assert len(token.value) == 43
    assert token.value.replace("-", "").replace("_", "").isalnum()


def test_every_new_token_is_different() -> None:
    tokens = {OneTimeToken.generate().value for _ in range(100)}

    assert len(tokens) == 100


def test_a_token_sent_back_with_the_right_shape_is_accepted() -> None:
    sent = OneTimeToken.generate().value

    assert OneTimeToken(sent).value == sent


@pytest.mark.parametrize(
    "sent",
    [
        pytest.param("", id="empty"),
        pytest.param("a" * 42, id="one_character_short"),
        pytest.param("a" * 44, id="one_character_long"),
        pytest.param("a" * 42 + "!", id="a_character_a_link_cant_carry"),
        pytest.param("a" * 42 + "\n", id="a_line_break"),
    ],
)
def test_a_token_sent_back_with_the_wrong_shape_is_refused(sent: str) -> None:
    with pytest.raises(BusinessTypeError):
        OneTimeToken(sent)


def test_the_value_never_shows_when_the_token_is_printed() -> None:
    # A token is a password for one use: a log line or a traceback that printed it would hand it to
    # anyone who can read the logs.
    token = OneTimeToken.generate()

    assert token.value not in repr(token)
    assert repr(token) == "OneTimeToken(<hidden>)"
