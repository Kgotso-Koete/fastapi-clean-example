from collections.abc import Iterable, Sequence

from dishka import Provider

from app.base.main.ioc.account_deletion import AccountDeletionProvider
from app.base.main.ioc.core import CoreProvider
from app.base.main.ioc.outbound import CeleryProvider, outbound_providers
from app.base.main.ioc.password_changed import PasswordChangedEmailProvider
from app.base.main.ioc.password_reset import PasswordResetProvider
from app.base.main.ioc.rate_limits import RateLimitProvider, WebRateLimitProvider
from app.base.main.ioc.search import SearchBackendProvider, SearchProvider
from app.base.main.modules import UNITS, Unit, check_needs, collect_providers


def get_providers(units: Sequence[Unit] = UNITS) -> Iterable[Provider]:
    # The registry's start-up check (docs/plans/16-modular-monolith.md, user
    # story 4): building the container is the first thing the app does, so a
    # unit whose need isn't registered stops it here, before it serves anything.
    check_needs(units)
    return (
        # The same units again: CoreProvider subscribes handlers only from them,
        # so nothing is subscribed that collect_providers below didn't bind.
        CoreProvider(units),
        *outbound_providers(),
        CeleryProvider(),
        # The abuse limits (docs/plans/17-security.md, D1; Decisions 34 and 35).
        RateLimitProvider(),
        WebRateLimitProvider(),
        # The password reset (docs/plans/17-security.md, Step 4b).
        PasswordResetProvider(),
        # "Your password was changed" (Step 4h; Decision 71).
        PasswordChangedEmailProvider(),
        # Deleting my account, asking every unit's participants (Step 5d; Decision 79).
        AccountDeletionProvider(units),
        # Search: the backend choice, the Elasticsearch client and keeping the account index in
        # step (shared with the CLI and the worker), then account search itself
        # (docs/plans/11-search.md, Steps 4, 10 and 11).
        SearchBackendProvider(),
        SearchProvider(),
        # Every registered unit's web providers, in registration order
        # (docs/plans/16-modular-monolith.md, "The registry").
        *collect_providers(unit.WEB_PROVIDERS for unit in units),
    )
