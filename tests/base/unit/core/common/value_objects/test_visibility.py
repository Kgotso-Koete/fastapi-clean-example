import pytest

from app.base.core.common.value_objects.visibility import Visibility

# Who may see a public profile (docs/plans/18-public-profiles.md, Decision 3): the choice an
# organization's Owner or Admin, or a person, makes. Counted for the stories that set it.
pytestmark = [pytest.mark.story("PUB.D1.OM.J1.A1"), pytest.mark.story("PUB.D2.US.J1.A1")]


def test_visibility_has_exactly_two_values_spelled_as_the_api_shows_them() -> None:
    # The JSON spelling is the value itself ("public", "private"), so a client sends and reads
    # exactly these words; a third value would be a deliberate change that fails this test.
    assert [visibility.value for visibility in Visibility] == ["private", "public"]
    assert Visibility("public") is Visibility.PUBLIC
