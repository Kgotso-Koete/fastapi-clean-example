import logging
from dataclasses import dataclass

from app.base.core.commands.ports.password_reset_token_store import PasswordResetTokenStore
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.ports.access_revoker import AccessRevoker
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHasher
from app.base.core.common.services.rate_limiter import LoginRateLimits, RateLimiter, login_count_key
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.raw_password import RawPassword

logger = logging.getLogger(__name__)

# The one answer for every token that doesn't work: never stored, already used, expired, cut
# short, or for an account deactivated since. The same words OneTimeToken uses for a wrong shape,
# so the answer never says which of these it was, or whether a token ever existed.
INVALID_LINK_MESSAGE = "This link is invalid or has expired."


@dataclass(frozen=True, slots=True, kw_only=True)
class ResetPasswordRequest:
    token: str
    new_password: str


class ResetPassword:
    """
    The second half of a password reset (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

    - Open to everyone who holds a working link: the token is the proof of who they are.
    - The new password is checked first, so a weak one doesn't use the link up.
    - The token is used up, the password set, and the account's login counts cleared, so the owner
      isn't still locked out by an attacker's guesses (SEC.D1.AT.J1.A1).
    - Once committed, every session ends, so whoever had got in is logged out. API keys stay, as is
      the convention (Decision 11).

    In plain terms: the link is a single-use key card. It opens the door once, the locks are
    changed behind it, and everyone inside is walked out.
    """

    def __init__(
        self,
        token_hasher: OneTimeTokenHasher,
        token_store: PasswordResetTokenStore,
        user_tx_storage: UserTxStorage,
        user_service: UserService,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        access_revoker: AccessRevoker,
        rate_limiter: RateLimiter,
        login_limits: LoginRateLimits,
        # Takes the "your password was changed" email to the owner (Step 4h; Decision 71).
        event_dispatcher: EventDispatcher,
    ) -> None:
        self._token_hasher = token_hasher
        self._token_store = token_store
        self._user_tx_storage = user_tx_storage
        self._user_service = user_service
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._access_revoker = access_revoker
        self._rate_limiter = rate_limiter
        self._login_limits = login_limits
        self._event_dispatcher = event_dispatcher

    async def execute(self, request: ResetPasswordRequest) -> None:
        logger.info("Reset password: started.")

        # Both checked before anything is looked up or used: a token of the wrong shape (400, the
        # same message as below), and a new password that breaks the password rules (400), so the
        # user can try again with the same link.
        token = OneTimeToken(request.token)
        new_password = RawPassword(request.new_password)

        user_id = await self._token_store.consume(
            token_hash=self._token_hasher.hash(token),
            now=self._utc_timer.now,
        )
        if user_id is None:
            raise BusinessTypeError(INVALID_LINK_MESSAGE)

        user = await self._user_tx_storage.get_by_id(user_id, for_update=True)
        # Deleted or deactivated since the email went out: the link mustn't bring the account back.
        # The transaction isn't committed, so nothing changes, the used token included.
        if user is None or not user.is_active:
            raise BusinessTypeError(INVALID_LINK_MESSAGE)

        now = self._utc_timer.now
        await self._user_service.change_password(user, new_password, now=now)

        # The login count is kept under what was typed (Decision 32), so both ways this account
        # could have been typed are cleared. Before the commit: if the counts' store is down, the
        # reset fails as a whole and the link still works for another try.
        for identifier in (user.username.value, user.email.value):
            await self._rate_limiter.clear(self._login_limits.per_username, login_count_key(identifier))

        # "Your password was changed" goes to the owner (Step 4h; Decision 71). Staged before the
        # commit, so its outbox row commits together with the new password.
        events: list[DomainEvent] = [
            PasswordChangedEvent(
                occurred_at=now.value,
                user_id=user.id_,
                username=user.username.value,
                email=user.email.value,
            ),
        ]
        await self._event_dispatcher.stage(events)

        await self._transaction_manager.commit()
        # Only once the new password is committed, as SetUserPassword does (Step 4f).
        await self._access_revoker.remove_all_user_access(user.id_)
        await self._event_dispatcher.dispatch(events)

        logger.info("Reset password: done.")
