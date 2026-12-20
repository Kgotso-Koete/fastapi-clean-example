"""
"Your password was changed" for the web app (docs/plans/17-security.md, Step 4h; Decision 71;
SEC.D4.SY.J1.A1): the two wrappers that email the owner after the original author's ChangePassword
and SetUserPassword succeed. A provider of its own, so CoreProvider and AuthProvider stay as they
were; the CLI binds its one wrapper in CliProvider. Delete this file, its line in
provider_registry.py and the wrappers, and both commands are the originals again.
"""

from dishka import Provider, Scope, provide

from app.base.core.commands.notifying_set_user_password import NotifyingSetUserPassword
from app.base.outbound.auth_ctx.handlers.notifying_change_password import NotifyingChangePassword


class PasswordChangedEmailProvider(Provider):
    scope = Scope.REQUEST

    notifying_change_password = provide(NotifyingChangePassword)
    notifying_set_user_password = provide(NotifyingSetUserPassword)
