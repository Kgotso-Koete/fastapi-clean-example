"""
The users list accepts only its own sort fields (docs/plans/17-security.md, Step 3e).

SEC.D3.AT.J2.A1, an abuse case: an attacker wants to put SQL into a value they send, such as a sort
field, so that they read or change data they shouldn't. A sort field is the classic place for it,
because a column name can't be sent to Postgres as a bound parameter the way a value can. Here the
field is checked against a fixed list (UserSortingField) before any query runs, so anything else is
refused with 422; and an allowed name is looked up as a column by SqlaUserReader, never pasted into
SQL.

Built before plan 17, so these tests pass on their first run: no RED possible.
"""

import pytest
from pydantic import ValidationError

from app.base.core.queries.list_users import UserSortingField
from app.base.inbound.http.users.list_users import ListUsersRequestSchema

# The sort field comes from a fixed list: SQL injection (SEC.D3.AT.J2.A1), and an
# admin listing every account (docs/plans/user-stories/admin-user-stories.md).
pytestmark = [pytest.mark.story("SEC.D3.AT.J2.A1"), pytest.mark.story("ADM.D1.AD.J1.A2")]


@pytest.mark.parametrize(
    "sorting_field",
    [
        "username; DROP TABLE users",
        "username DESC, (SELECT password_hash FROM users LIMIT 1)",
        # A real column of the table, but not one the list lets anyone sort by.
        "password_hash",
    ],
)
def test_a_sort_field_outside_the_list_is_refused(sorting_field: str) -> None:
    # The raw text, as the query string brings it.
    with pytest.raises(ValidationError):
        ListUsersRequestSchema.model_validate({"sorting_field": sorting_field})


@pytest.mark.parametrize("sorting_field", list(UserSortingField))
def test_every_listed_sort_field_is_accepted(sorting_field: UserSortingField) -> None:
    assert ListUsersRequestSchema(sorting_field=sorting_field).sorting_field == sorting_field
