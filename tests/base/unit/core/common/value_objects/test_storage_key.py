import re

import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility

# A storage key is the address of one stored file (docs/plans/12-file-storage.md, Decisions 12
# and 27): its visibility (`public` or `private`), its owner's folder, then a random name with the
# type's extension, such as `private/users/<user_id>/documents/<random>.pdf`. Where a file goes
# never comes from the name a person sent, so a name can't steer a file outside its folder or
# over someone else's file.
pytestmark = pytest.mark.story("FIL.D5.AT.J1.A2")

TONY_IMAGES = "users/e0000000-0000-4000-8000-000000000012/images"
NATASHA_DOCUMENTS = "users/e0000000-0000-4000-8000-000000000013/documents"

# What secrets.token_urlsafe(18) makes: 24 URL-safe characters (18 random bytes in base64).
RANDOM_NAME = re.compile(r"^[A-Za-z0-9_-]{24}$")


# --- Making a new key: StorageKey.new(visibility, owner_folder, extension) ---


def test_a_new_public_key_is_the_visibility_the_owner_folder_and_a_random_name() -> None:
    key = StorageKey.new(StorageVisibility.PUBLIC, TONY_IMAGES, ".jpg")

    prefix = f"public/{TONY_IMAGES}/"
    assert key.value.startswith(prefix)
    random_part, extension = key.value.removeprefix(prefix).rsplit(".", 1)
    assert RANDOM_NAME.fullmatch(random_part)
    assert extension == "jpg"


def test_a_new_private_key_starts_with_private() -> None:
    key = StorageKey.new(StorageVisibility.PRIVATE, NATASHA_DOCUMENTS, ".pdf")

    assert key.value.startswith(f"private/{NATASHA_DOCUMENTS}/")
    assert key.value.endswith(".pdf")


def test_two_new_keys_for_the_same_owner_differ() -> None:
    # A key is never reused, so one upload can never overwrite another.
    first = StorageKey.new(StorageVisibility.PRIVATE, NATASHA_DOCUMENTS, ".pdf")
    second = StorageKey.new(StorageVisibility.PRIVATE, NATASHA_DOCUMENTS, ".pdf")

    assert first != second


def test_a_new_key_refuses_an_owner_folder_that_climbs_out() -> None:
    with pytest.raises(BusinessTypeError):
        StorageKey.new(StorageVisibility.PRIVATE, "users/../../etc", ".pdf")


# --- Checking a key: StorageKey(value), as when one is loaded from the database ---


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(f"public/{TONY_IMAGES}/kq3V8sXw0bTzRm1aPj2LfY9c.jpg", id="public"),
        pytest.param(f"private/{NATASHA_DOCUMENTS}/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf", id="private"),
    ],
)
def test_accepts_a_well_formed_key(value: str) -> None:
    assert StorageKey(value).value == value


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("", id="empty"),
        # An absolute path would ignore the storage folder it is joined to.
        pytest.param("/public/x.jpg", id="leading_slash"),
        pytest.param("public//x.jpg", id="empty_part"),
        pytest.param("public/x/", id="trailing_slash"),
        # ".." climbs out of a folder; "." is a no-op that hides what a path really is.
        pytest.param("public/../x.jpg", id="dot_dot"),
        pytest.param("public/./x.jpg", id="dot"),
        # The first part is always the visibility, so the right folder or bucket is never guessed.
        pytest.param("secret/x.jpg", id="unknown_visibility"),
        pytest.param("x.jpg", id="no_visibility"),
        pytest.param("public", id="visibility_only"),
        # Only letters, digits, dots, hyphens and underscores in each part: no backslash, no space.
        pytest.param("public/a\\b.jpg", id="backslash"),
        pytest.param("public/a b.jpg", id="space"),
    ],
)
def test_rejects_a_malformed_key(value: str) -> None:
    with pytest.raises(BusinessTypeError):
        StorageKey(value)
