"""
Notifications' dishka providers, one per entrypoint that runs its handlers
(docs/plans/16-modular-monolith.md, Decision 13: a unit brings its own
providers per entrypoint). Each is named after the entrypoint it serves, like
base's CliProvider and WorkerProvider, and binds only the handlers that
entrypoint needs.

None of them binds EmailSender, which every handler here needs: shared binds
it (src/app/shared/main/ioc/providers.py), at each entrypoint that sends email.
"""

from dishka import Provider, Scope, provide

from app.modules.notifications.core.common.events.handlers.send_account_deleted_email import (
    SendAccountDeletedEmail,
)
from app.modules.notifications.core.common.events.handlers.send_organization_invitation_email import (
    SendOrganizationInvitationEmail,
)
from app.modules.notifications.core.common.events.handlers.send_password_changed_email import (
    SendPasswordChangedEmail,
)
from app.modules.notifications.core.common.events.handlers.send_password_reset_email import SendPasswordResetEmail
from app.modules.notifications.core.common.events.handlers.send_welcome_email import SendWelcomeEmail


class NotificationsWebProvider(Provider):
    """The web app's: it dispatches every event below, so it builds every handler."""

    scope = Scope.REQUEST

    send_welcome_email = provide(SendWelcomeEmail)
    send_organization_invitation_email = provide(SendOrganizationInvitationEmail)
    # The password reset (docs/plans/17-security.md, Step 4b).
    send_password_reset_email = provide(SendPasswordResetEmail)
    # "Your password was changed" (Step 4h; Decision 71).
    send_password_changed_email = provide(SendPasswordChangedEmail)
    # "Your account was deleted" (Step 5d; Decision 80): only the web app deletes accounts.
    send_account_deleted_email = provide(SendAccountDeletedEmail)


class NotificationsCliProvider(Provider):
    """
    The CLI's: it creates users and sets their passwords, but has no organization commands, so the
    welcome email and "your password was changed" (docs/plans/17-security.md, Step 4h).
    """

    scope = Scope.REQUEST

    send_welcome_email = provide(SendWelcomeEmail)
    send_password_changed_email = provide(SendPasswordChangedEmail)


class NotificationsWorkerProvider(Provider):
    """
    The worker's: it runs every background handler relayed from the outbox,
    so it builds every one. Kept separate from the web app's, like base's
    WorkerProvider, so either entrypoint's list can change on its own.
    """

    scope = Scope.REQUEST

    send_welcome_email = provide(SendWelcomeEmail)
    send_organization_invitation_email = provide(SendOrganizationInvitationEmail)
    send_password_reset_email = provide(SendPasswordResetEmail)
    send_password_changed_email = provide(SendPasswordChangedEmail)
    send_account_deleted_email = provide(SendAccountDeletedEmail)
