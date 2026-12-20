import pytest

from app.base.core.common.authorization.authorize import authorize
from app.base.core.common.authorization.exceptions import AuthorizationError
from tests.base.unit.core.common.authorization.permission_stubs import AlwaysAllow, AlwaysDeny, DummyContext

# The check every admin action runs (docs/plans/user-stories/admin-user-stories.md).
pytestmark = pytest.mark.story("ADM.D2.AD.J3.A3")


def test_authorize_allows_when_permission_is_satisfied() -> None:
    context = DummyContext()
    permission = AlwaysAllow()

    authorize(permission, context=context)


def test_authorize_raises_when_permission_not_satisfied() -> None:
    context = DummyContext()
    permission = AlwaysDeny()

    with pytest.raises(AuthorizationError):
        authorize(permission, context=context)
