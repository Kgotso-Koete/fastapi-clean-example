"""
The CSRF rules, shared by the CSRF middleware and the token route (docs/plans/17-security.md,
Step 2c; Decisions 6, 54 to 57; SEC.D2.AT.J1.A2).

The contract every client follows (Decision 57: the backend sets it, clients follow it):
1. Get a token: `GET /api/v1/account/csrf-token/` answers `{"csrf_token": "..."}` and sets the
   `csrf_token` cookie (`__Host-csrf_token` when COOKIE_SECURE=true) to the same value.
2. Send it back in the `X-CSRF-Token` header on every POST, PUT, PATCH and DELETE. The server
   checks that the header repeats the cookie exactly, and that the token is one it signed for this
   session.
3. When a response starts or ends a session (login, log-out), it carries a fresh token in its own
   `X-CSRF-Token` header and cookie; from then on, send that one.

The token is tied to the session id inside the session cookie, not to the cookie's text: the
session token is re-signed with a new expiry each time the session is renewed, and the CSRF token
must survive that. The id is read with the signature checked but not the expiry, so a session that
has just idled out still has its id here, and a write with it gets the usual 401 from the route
rather than a confusing 403 from this check.
"""

import hmac
from collections.abc import Callable, Iterable, Mapping
from http.cookies import CookieError, SimpleCookie
from typing import Final, Literal

from app.base.inbound.http.csrf.token_signer import ANONYMOUS, CsrfTokenSigner

# The request header that carries the token back (Decision 57).
CSRF_HEADER: Final[str] = "X-CSRF-Token"

# Methods that only read: browsers and every proxy treat them as safe, so they need no token.
# Everything else (POST, PUT, PATCH, DELETE) changes something and must carry one.
SAFE_METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


class CsrfProtection:
    def __init__(
        self,
        *,
        signer: CsrfTokenSigner,
        session_cookie_name: str,
        session_id_of: Callable[[str], str | None],
        cookie_name: str,
        cookie_secure: bool,
        cookie_samesite: Literal["lax", "strict", "none"],
        cookie_path: str = "/",
    ) -> None:
        self._signer = signer
        self._session_cookie_name = session_cookie_name
        # Reads the session id out of the session cookie's value, or None if it isn't a session.
        self._session_id_of = session_id_of
        self.cookie_name = cookie_name
        self._cookie_secure = cookie_secure
        self._cookie_samesite = cookie_samesite
        self._cookie_path = cookie_path

    def binding(self, cookies: Mapping[str, str]) -> str:
        """What a token for this request must be tied to: its session, or ANONYMOUS."""
        return self._binding_of(cookies.get(self._session_cookie_name))

    def accepts(self, cookies: Mapping[str, str], header_token: str | None) -> bool:
        """
        Whether a request that changes something may go ahead: the header repeats the cookie
        exactly, and the token is one this server signed for the request's session.
        """
        cookie_token = cookies.get(self.cookie_name)
        if not header_token or not cookie_token:
            return False
        # Compared in constant time, like the signature, so timing reveals nothing.
        if not hmac.compare_digest(header_token, cookie_token):
            return False
        return self._signer.is_valid(cookie_token, self.binding(cookies))

    def current_or_new_token(self, cookies: Mapping[str, str]) -> str:
        """The client's token if it's still good for its session, or a fresh one."""
        binding = self.binding(cookies)
        cookie_token = cookies.get(self.cookie_name)
        if cookie_token and self._signer.is_valid(cookie_token, binding):
            return cookie_token
        return self._signer.issue(binding)

    def issue(self, binding: str) -> str:
        return self._signer.issue(binding)

    def set_cookie_header(self, token: str) -> str:
        """
        The Set-Cookie header value for `token`: for the whole site (`Path=/`), `SameSite` and
        `Secure` as the session cookie has them, and `HttpOnly`, since clients get the token from
        a response, never by reading this cookie. No expiry: it goes when the browser closes, like
        the session cookie.
        """
        cookie: SimpleCookie = SimpleCookie()
        cookie[self.cookie_name] = token
        morsel = cookie[self.cookie_name]
        morsel["path"] = self._cookie_path
        morsel["httponly"] = True
        morsel["samesite"] = self._cookie_samesite
        if self._cookie_secure:
            morsel["secure"] = True
        return morsel.OutputString()

    def binding_after(self, set_cookie_headers: Iterable[str], before: str) -> str:
        """
        What the client's token must be tied to once this response arrives: a new session if the
        response starts one, ANONYMOUS if it ends one, or `before` if it leaves the session alone
        (renewing a session re-sends the same id, so it changes nothing here).
        """
        for header in set_cookie_headers:
            parsed: SimpleCookie = SimpleCookie()
            try:
                parsed.load(header)
            except CookieError:
                continue
            if self._session_cookie_name not in parsed:
                continue
            morsel = parsed[self._session_cookie_name]
            if not morsel.value or morsel["max-age"] == "0":
                return ANONYMOUS
            return self._binding_of(morsel.value)
        return before

    def _binding_of(self, session_cookie: str | None) -> str:
        if not session_cookie:
            return ANONYMOUS
        session_id = self._session_id_of(session_cookie)
        if session_id is None:
            return ANONYMOUS
        return f"session:{session_id}"
