"""
The password reset's bindings for the web app (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

A provider of its own, like RateLimitProvider, rather than lines added to the original author's
CoreProvider: deleting this file and its one line in provider_registry.py removes the whole
feature's wiring. The pieces it reuses (UserFinder, UserTxStorage, AccessRevoker, RateLimiter,
LoginRateLimits, the event dispatcher) are already bound by CoreProvider and RateLimitProvider.
"""

from dishka import Provider, Scope, provide

from app.base.core.commands.ports.password_reset_token_store import PasswordResetTokenStore
from app.base.core.commands.request_password_reset import (
    PasswordResetLinkUrl,
    PasswordResetTokenLifetime,
    RequestPasswordReset,
)
from app.base.core.commands.reset_password import ResetPassword
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHasher
from app.base.main.config.settings import PasswordHasherSettings, PasswordResetSettings
from app.base.outbound.adapters.hmac_sha256_one_time_token_hasher import HmacSha256OneTimeTokenHasher
from app.base.outbound.adapters.sqla_password_reset_token_store import SqlaPasswordResetTokenStore


class PasswordResetProvider(Provider):
    scope = Scope.REQUEST

    @provide(scope=Scope.APP)
    def provide_one_time_token_hasher(self, settings: PasswordHasherSettings) -> OneTimeTokenHasher:
        # Keyed with the pepper, under its own sub-key (Step 4a), so a copy of the database alone
        # can't turn a stored hash back into a working link.
        return HmacSha256OneTimeTokenHasher(pepper=settings.PEPPER.encode())

    @provide(scope=Scope.APP)
    def provide_token_lifetime(self, settings: PasswordResetSettings) -> PasswordResetTokenLifetime:
        return PasswordResetTokenLifetime(settings.token_lifetime)

    @provide(scope=Scope.APP)
    def provide_link_url(self, settings: PasswordResetSettings) -> PasswordResetLinkUrl:
        return PasswordResetLinkUrl(settings.LINK_URL)

    # In the request's own transaction, like every other store a command commits.
    token_store = provide(SqlaPasswordResetTokenStore, provides=PasswordResetTokenStore)

    request_password_reset = provide(RequestPasswordReset)
    reset_password = provide(ResetPassword)
