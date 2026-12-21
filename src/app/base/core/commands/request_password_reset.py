import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import NewType

from app.base.core.commands.ports.password_reset_token_store import PasswordResetTokenStore
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_reset_requested import PasswordResetRequestedEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHasher
from app.base.core.common.ports.user_finder import UserFinder
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

logger = logging.getLogger(__name__)

# How long a reset link works: the reset token lifetime setting (30 minutes by default, never more
# than 24 hours). A type of its own, so the container can tell it apart from any other timedelta.
PasswordResetTokenLifetime = NewType("PasswordResetTokenLifetime", timedelta)

# The frontend page a reset link opens: the PASSWORD_RESET_LINK_URL setting, never the request's own
# address, so a forged Host header can't point the email at another site. The token goes after
# "#token=", a part of an address browsers never send to any server.
PasswordResetLinkUrl = NewType("PasswordResetLinkUrl", str)


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestPasswordResetRequest:
    email: str


class RequestPasswordReset:
    """
    The first half of a password reset (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

    - Open to everyone: the user has forgotten their password, so they can't log in.
    - If an active account has the email, a fresh token is made, its hash is stored with an expiry
      (replacing any older one), and an event takes the token to the email handler.
    - Otherwise nothing happens and nothing is raised, so the route answers the same whether or not
      the email has an account (SEC.D4.T2). A deactivated account gets no email either: it can't log
      in, and answering differently would say it exists.

    In plain terms: like a hotel front desk that says "if you're a guest, we've slipped a new key
    under your door" to anyone who asks, so nobody learns who's staying there.
    """

    def __init__(
        self,
        user_finder: UserFinder,
        token_hasher: OneTimeTokenHasher,
        token_store: PasswordResetTokenStore,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        event_dispatcher: EventDispatcher,
        token_lifetime: PasswordResetTokenLifetime,
        link_url: PasswordResetLinkUrl,
    ) -> None:
        self._user_finder = user_finder
        self._token_hasher = token_hasher
        self._token_store = token_store
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._event_dispatcher = event_dispatcher
        self._token_lifetime = token_lifetime
        self._link_url = link_url

    async def execute(self, request: RequestPasswordResetRequest) -> None:
        logger.info("Request password reset: started.")

        # Text that isn't an email address is refused here (400). That says nothing about which
        # accounts exist; it only says the text was mistyped.
        email = Email(request.email)
        user = await self._user_finder.find_by_email(email)
        if user is None or not user.is_active:
            # Nothing to send. Logged without the email address, so the log can't be used to list
            # which addresses were tried.
            logger.info("Request password reset: done, no active account.")
            return

        now = self._utc_timer.now
        token = OneTimeToken.generate()
        # Only the hash is stored; the token itself goes out in the email and nowhere else in the
        # database, except the event's outbox copy (Decision 70).
        await self._token_store.replace(
            user_id=user.id_,
            token_hash=self._token_hasher.hash(token),
            expires_at=UtcDatetime(now.value + self._token_lifetime),
        )

        # The event is built here rather than recorded on the user, so it can't pick up an event
        # the user already holds. It carries the whole link, so the email handler needs no settings
        # of its own, in the web app or in the worker.
        events: list[DomainEvent] = [
            PasswordResetRequestedEvent(
                occurred_at=now.value,
                user_id=user.id_,
                username=user.username.value,
                email=user.email.value,
                reset_link=f"{self._link_url}#token={token.value}",
            ),
        ]
        # The order HybridEventDispatcher asks for: stage before the commit, so the outbox row and
        # the stored hash commit together; dispatch after it.
        await self._event_dispatcher.stage(events)
        await self._transaction_manager.commit()
        await self._event_dispatcher.dispatch(events)

        logger.info("Request password reset: done.")
