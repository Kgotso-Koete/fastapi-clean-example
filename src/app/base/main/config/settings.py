from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, Field, PostgresDsn

from app.base.main.config.logging_ import LoggingLevel
from app.base.outbound.auth_ctx.jwt_types import JwtAlgorithm


class AppSettings(BaseModel):
    SERVICE_NAME: str = "clean-example"
    VERSION: str = "development"
    ROOT_PATH: str = "/"
    DEBUG_MODE: bool = False
    LOGGING_LEVEL: LoggingLevel = LoggingLevel.INFO
    LOG_FORMAT: Literal["human", "json"] = "human"  # <-- NEW LINE
    # The guest list of reverse proxies (our own nginx, a cloud load balancer)
    # whose X-Forwarded-For header the app may believe about a client's real IP
    # address (docs/plans/17-security.md, Step 0a).
    #
    # Behind a proxy, every connection the app sees comes from the proxy, so
    # proxies write the real client's address into X-Forwarded-For, like a
    # forwarded email naming the original sender in its body. But that header
    # is just text anyone can send: a client reaching the app directly could
    # claim a fresh address on every request and dodge the per-IP rate limits
    # (threat SEC.D1.T5). So it's believed only when the connection comes
    # straight from an address listed here.
    #
    # List only the last stop before the app (for example nginx's Docker
    # network range, "172.18.0.0/16"), never every proxy on the internet: in a
    # Cloudflare -> nginx -> app chain, only nginx goes here, and nginx is the
    # one told to trust Cloudflare.
    #
    # Kept as uvicorn's own comma-separated text (its --forwarded-allow-ips
    # format), because uvicorn's ProxyHeadersMiddleware takes it as is. Empty,
    # the default, means "no proxy in front: believe nobody's header", the safe
    # choice on a laptop or wherever clients reach the app directly.
    TRUSTED_PROXIES: str = ""
    # Bare ENVIRONMENT (no APP_ prefix, unlike every other field here) --
    # the same variable docker-compose.yml/Makefile/Dockerfile already
    # read, via validation_alias rather than AppEnvConfig's env_prefix.
    # "development" reachable Swagger UI (/docs, /redoc); "production"
    # disables both (/openapi.json stays reachable either way -- see
    # setup_docs_url() in run.py).
    ENVIRONMENT: Literal["development", "production"] = Field(default="development", validation_alias="ENVIRONMENT")


class PostgresSettings(BaseModel):
    DB: str
    HOST: str
    PORT: int
    USER: str
    PASSWORD: str

    @property
    def dsn(self) -> str:
        return str(
            PostgresDsn.build(
                scheme="postgresql+psycopg",
                username=self.USER,
                password=self.PASSWORD,
                host=self.HOST,
                port=self.PORT,
                path=self.DB,
            ),
        )


class SqlaSettings(BaseModel):
    ECHO: bool = False
    ECHO_POOL: bool = False
    POOL_SIZE: int = 15
    MAX_OVERFLOW: int = 0
    # How long, in whole seconds, opening a new database connection may take
    # before the request gives up with a 503, instead of hanging while
    # Postgres is unreachable (docs/plans/15-upstream-autumn-2026.md, Step 4).
    # 5 is the value main/ioc/outbound.py used to hard-code. ge=1 because
    # Postgres reads 0 as "wait forever", the very hang this exists to stop.
    CONNECT_TIMEOUT_S: int = Field(ge=1, default=5)


class PasswordHasherSettings(BaseModel):
    # https://www.ietf.org/archive/id/draft-ietf-kitten-password-storage-04.html#section-4.2
    PEPPER: str = Field(min_length=32)

    # https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#introduction
    WORK_FACTOR: int = 11
    # CPU-bound & GIL released: per-worker ≈ max(1, floor(effective vCPUs / workers))
    MAX_THREADS: int = 8
    # Fail-fast cap: max semaphore wait before timeout (start ~1 second, tune to peak)
    SEMAPHORE_WAIT_TIMEOUT_S: float = 1.0


class JwtSettings(BaseModel):
    # Min length 32 for 256-bit: https://www.rfc-editor.org/rfc/rfc7518#section-3.2
    SECRET: str = Field(min_length=32)

    ALGORITHM: JwtAlgorithm = "HS256"


class SessionSettings(BaseModel):
    TTL_MIN: int = Field(ge=1, default=5)
    REFRESH_THRESHOLD_RATIO: float = Field(gt=0, lt=1, default=0.2)
    # The absolute session lifetime (docs/plans/17-security.md, Step 2b; SEC.D2.AT.J1.A6): however
    # often it's used, a session ends this many minutes after its login, 8 hours by default (OWASP
    # Session Management: a working day). TTL_MIN above is the idle limit, which every use near its
    # end pushes forward; without this one, a stolen cookie kept busy would never stop working.
    ABSOLUTE_TTL_MIN: int = Field(ge=1, default=480)
    # Its switch (docs/plans/17-security.md, Decision 55): on by default; off only to compare the
    # app with and without the absolute lifetime on a laptop. Production refuses to start with it
    # off (production_safety.py).
    ABSOLUTE_TTL_ENABLED: bool = True

    @property
    def ttl(self) -> timedelta:
        return timedelta(minutes=self.TTL_MIN)

    @property
    def absolute_ttl(self) -> timedelta | None:
        """The absolute lifetime, or None when it's switched off: then only the idle limit applies."""
        if not self.ABSOLUTE_TTL_ENABLED:
            return None
        return timedelta(minutes=self.ABSOLUTE_TTL_MIN)


class CookieSettings(BaseModel):
    NAME: str = "auth_token"
    PATH: str = "/"
    HTTPONLY: bool = True
    SECURE: bool = False
    SAMESITE: Literal["lax", "strict", "none"] = "lax"


class SecurityHeadersSettings(BaseModel):
    """
    The security headers (docs/plans/17-security.md, Step 2d; SEC.D2.AT.J1.A3). ENABLED is their
    switch (Decision 55): on by default; off only to compare a browser's behaviour with and
    without them on a laptop, and production refuses to start with it off.
    """

    ENABLED: bool = True


class MetricsSettings(BaseModel):
    """
    Who may read /metrics (docs/plans/17-security.md, Step 3f; Decision 65; SEC.D3.AT.J1.A5).

    TOKEN is a secret the monitoring system sends as `Authorization: Bearer <token>`, which
    Prometheus supports in its scrape config. When it's set, /metrics answers anyone else exactly as
    a route that doesn't exist would. Empty, the default, leaves /metrics open, so the local
    Prometheus reads it as before; production refuses to start without a token of at least 32
    characters, like JWT_SECRET and PASSWORD_PEPPER.
    """

    TOKEN: str = ""


class CsrfSettings(BaseModel):
    """
    The CSRF check (docs/plans/17-security.md, Step 2c; SEC.D2.AT.J1.A2). ENABLED is its switch
    (Decision 55): on by default; off only to compare the app's behaviour with and without the
    check on a laptop, and production refuses to start with it off.
    """

    ENABLED: bool = True


class RedisSettings(BaseModel):
    """
    Connection details for the Redis instance used as Celery's message
    broker. DB and RESULT_DB are two different logical databases on the
    *same* Redis instance (Redis supports several, numbered from 0) --
    keeping the broker's queue data and the result backend's task-outcome
    data in separate databases avoids their keys colliding with each other.

    The same server also holds the abuse-limit counts when RATE_LIMIT_STORE=redis
    (docs/plans/17-security.md, Step 1k; Decisions 45 and 46), in a box of their
    own, RATE_LIMIT_DB. The server and these settings are shared; each user of
    Redis opens its own client on its own box.
    """

    HOST: str = "redis"
    PORT: int = 6379
    DB: int = 0
    RESULT_DB: int = 1
    # The abuse-limit counts' own box, after Celery's two, so a FLUSHDB on one
    # never wipes the other and Redis Commander shows them apart (Decision 46).
    RATE_LIMIT_DB: int = Field(ge=0, default=2)
    PASSWORD: str = ""

    @property
    def url(self) -> str:
        """The broker URL Celery connects to for sending/receiving tasks."""
        return self._build_url(self.DB)

    @property
    def result_url(self) -> str:
        """The result backend URL Celery uses to store/query task outcomes."""
        return self._build_url(self.RESULT_DB)

    def _build_url(self, db: int) -> str:
        # Only include a ":password@" segment when a password is actually
        # set -- otherwise the URL would have a dangling ":@" in it, which
        # is invalid.
        auth = f":{self.PASSWORD}@" if self.PASSWORD else ""
        return f"redis://{auth}{self.HOST}:{self.PORT}/{db}"


class CelerySettings(BaseModel):
    # When False, HybridEventDispatcher runs every handler inline
    # regardless of its own DISPATCH_MODE, instead of publishing
    # "background" handlers to Celery -- lets a deployment skip standing
    # up Redis/a worker entirely (e.g. to save cost) and still reliably
    # run every handler, just without the "don't block the response"
    # benefit for the ones declared "background".
    ENABLED: bool = True
    TASK_DEFAULT_QUEUE: str = "events"
    # acks_late=True: a task is only removed from the queue after it
    # finishes, not the moment a worker picks it up -- so a worker crash
    # mid-task leaves the task to be retried, instead of silently lost.
    TASK_ACKS_LATE: bool = True
    WORKER_PREFETCH_MULTIPLIER: int = 1
    # Celery's own default is one process per CPU core, which competes
    # directly with everything else on the host (Postgres, Redis, the app
    # itself) for the same cores. 2 is a deliberately modest default for
    # this template's expected scale -- raise it if your workload and host
    # actually justify more.
    WORKER_CONCURRENCY: int = 2
    # Defaults to retain (not delete) a relayed row -- see
    # docs/plans/4-transactional-outbox.md, Confirmed Decision #2. Deleting
    # the instant a row is relayed would make the outbox invisible again,
    # defeating the point of making it queryable via Adminer in the first
    # place. drain_outbox always marks a relayed row processed regardless
    # of this setting; it only additionally deletes when this is False.
    OUTBOX_RETAIN_AFTER_RELAY: bool = True
    # How often the worker process's own outbox drain loop ticks -- see
    # app.base.main.worker.outbox_drain_loop. 3 seconds is a deliberately short
    # default so a background handler's effect (e.g. the welcome email)
    # shows up quickly in local dev; raise it for a deployment where that
    # latency doesn't matter and re-scanning the table that often is
    # wasted work.
    DRAIN_OUTBOX_INTERVAL_SECONDS: float = 3.0


def _split_emails(value: str) -> list[str]:
    """Comma-separated env var -> a clean list, matching this project's flat
    KEY=value env var style (no JSON-in-env-var needed for a list field)."""
    return [email.strip() for email in value.split(",") if email.strip()]


# vvv ENTIRE CLASS BELOW IS NEW vvv
class AlertSettings(BaseModel):
    """Controls email alerts fired for unhandled (5xx-class) server errors.

    Deliberately separate from EmailSettings: alerts go to operators/devs about
    the *system*, not to end users about their *account*, so they get their own
    toggle, recipients, and rate limit rather than piggybacking on transactional
    email config.
    """

    ENABLED: bool = False
    # Comma-separated; use the to_emails/cc_emails/bcc_emails properties below
    # rather than these raw fields directly.
    TO_EMAILS: str = ""
    CC_EMAILS: str = ""
    BCC_EMAILS: str = ""
    # Minimum seconds between two alert emails for the *same* exception type,
    # so an outage that throws thousands of the same error doesn't also flood
    # the inbox. Different exception types are rate-limited independently.
    COOLDOWN_S: float = 300.0

    @property
    def to_emails(self) -> list[str]:
        return _split_emails(self.TO_EMAILS)

    @property
    def cc_emails(self) -> list[str]:
        return _split_emails(self.CC_EMAILS)

    @property
    def bcc_emails(self) -> list[str]:
        return _split_emails(self.BCC_EMAILS)


class RateLimitSettings(BaseModel):
    """
    The abuse limits (docs/plans/17-security.md, D1; Decision 33), one block in .env under the
    RATE_LIMIT_ prefix. Each field arrives with the step that first uses it.

    The login limits count failed logins only: a successful login clears its username's count and
    gives back its hit on the IP address's count (Decision 30). Each `ge=1` stops a value that
    makes no sense (a limit of 0 would refuse every login) at start-up, naming the setting.
    """

    # Failed logins one username may have within the login window before further attempts get
    # 429 (SEC.D1.AT.J1.A1). The plan's default, judged within OWASP's and NIST's bounds.
    LOGIN_PER_USERNAME: int = Field(ge=1, default=10)
    # Failed logins one IP address may have within the login window (SEC.D1.AT.J1.A2). Three
    # times the per-username limit, so an office or school behind one address isn't limited by
    # a few people mistyping their passwords.
    LOGIN_PER_IP: int = Field(ge=1, default=30)
    # The login window in seconds, 15 minutes by default. Also the Retry-After a refused login is
    # given: the whole window, a fixed value, never a countdown (OWASP Authentication Cheat Sheet).
    LOGIN_WINDOW_S: int = Field(ge=1, default=900)
    # How many leading bits of an IPv6 address count as one caller (Step 1a): an internet
    # provider hands one connection a whole /64, so per address would let one attacker use a
    # fresh address on every request. 56 is stricter against a determined home attacker.
    IPV6_PREFIX_LENGTH: int = Field(ge=1, le=128, default=64)
    # Sign-up attempts one IP address may make within the sign-up window (SEC.D1.AT.J1.A3). Every
    # attempt counts, successful ones too: a script's sign-ups all succeed. OWASP's example is 3;
    # 10 lets an office or school behind one address sign several people up in an hour.
    SIGNUP_PER_IP: int = Field(ge=1, default=10)
    # The sign-up window in seconds, an hour by default, and the Retry-After a refused sign-up gets.
    SIGNUP_WINDOW_S: int = Field(ge=1, default=3600)
    # The request limits (Step 1g; SEC.D1.AT.J2.A1 and J2.A4), for every route but the two health
    # probes (Decision 39), like an nginx `limit_req` on the whole server. Two windows each, a
    # minute for bursts and an hour for a slow, steady flood (Decision 4). Per IP address, and per
    # API key, so one key spread over many addresses is still limited (Decision 38). Generous by
    # design: they stop floods, not normal use, which the login and sign-up limits watch closely.
    REQUESTS_PER_IP_PER_MINUTE: int = Field(ge=1, default=300)
    REQUESTS_PER_IP_PER_HOUR: int = Field(ge=1, default=5000)
    REQUESTS_PER_KEY_PER_MINUTE: int = Field(ge=1, default=300)
    REQUESTS_PER_KEY_PER_HOUR: int = Field(ge=1, default=5000)
    # The largest request body accepted, in bytes (Step 1h; SEC.D1.AT.J2.A2; Decision 40), like
    # nginx's `client_max_body_size`: a bigger body gets 413 before it's read into memory. 1 MiB
    # by default, far above any JSON this API takes; a fork that accepts file uploads raises it.
    MAX_BODY_BYTES: int = Field(ge=1, default=1_048_576)
    # The most requests one server process works on at once (Step 1i; SEC.D1.AT.J2.A3; Decisions
    # 5, 41 to 43), like nginx's `limit_conn`: past it, a new request gets 503 with Retry-After: 1
    # straight away instead of waiting in a queue. Per process, so uvicorn with --workers 4 serves
    # four times as many. 100 is far above what this API needs in normal use.
    MAX_REQUESTS_IN_FLIGHT: int = Field(ge=1, default=100)
    # Where the counts are kept (Step 1k; Decision 50), like choosing where nginx's `limit_req_zone`
    # lives. "postgres", the default, needs nothing beyond the database the app already has; "redis"
    # keeps them on the Redis server (REDIS_HOST, REDIS_PORT, box REDIS_RATE_LIMIT_DB), so a counted
    # request costs no database write. Anything else is refused at start-up, so a typo can't
    # quietly pick a store.
    STORE: Literal["postgres", "redis"] = "postgres"
    # How long the Redis store waits, in seconds, to connect and for each command before it gives
    # up (Step 1k; Decision 51), like nginx's `proxy_connect_timeout` and `proxy_read_timeout`.
    # redis-py would otherwise wait forever, so a hung Redis would hang every login. A healthy Redis
    # answers in well under a millisecond, so 1 second never trips in normal use; raise it for a
    # hosted Redis far away. Only the Redis store reads it.
    REDIS_TIMEOUT_SECONDS: float = Field(gt=0, default=1.0)
    # Each limit's switch (docs/plans/17-security.md, Decision 55): on by default; off only to
    # compare the app with and without that limit on a laptop, such as a frontend's behaviour
    # without the login limits. Production refuses to start with any of them off
    # (production_safety.py). Off means nothing is counted at all, so switching back on starts from
    # clean counts.
    # The login limits (RATE_LIMIT_LOGIN_*), on the HTTP login and the CLI's alike.
    LOGIN_ENABLED: bool = True
    # The sign-up limit (RATE_LIMIT_SIGNUP_*).
    SIGNUP_ENABLED: bool = True
    # The request limits (RATE_LIMIT_REQUESTS_*).
    REQUESTS_ENABLED: bool = True
    # The body size limit (RATE_LIMIT_MAX_BODY_BYTES).
    BODY_SIZE_ENABLED: bool = True
    # The overload guard (RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT).
    OVERLOAD_GUARD_ENABLED: bool = True

    @property
    def login_window(self) -> timedelta:
        """The login window as a duration, which is what a RateLimitRule takes."""
        return timedelta(seconds=self.LOGIN_WINDOW_S)

    @property
    def signup_window(self) -> timedelta:
        """The sign-up window as a duration, which is what a RateLimitRule takes."""
        return timedelta(seconds=self.SIGNUP_WINDOW_S)


class PasswordResetSettings(BaseModel):
    """
    The password reset (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

    TOKEN_LIFETIME_MIN is how long a reset link works: 30 minutes by default, as OWASP's Forgot
    Password cheat sheet asks for a short life, and never more than a day, the NIST limit for
    emailed codes (SP 800-63B).

    LINK_URL is the address of the frontend page that asks for the new password. The email's link
    is this address with the token after a `#` (`<LINK_URL>#token=...`): a browser never sends what
    follows `#` to any server, so the token stays out of server logs and Referer headers. It's a
    setting, never worked out from the request, so a forged Host header can't point the email at
    someone else's site. The default suits a frontend running on a laptop (plan 18).
    """

    TOKEN_LIFETIME_MIN: int = Field(ge=1, le=1440, default=30)
    LINK_URL: str = "http://localhost:3000/reset-password"

    @property
    def token_lifetime(self) -> timedelta:
        return timedelta(minutes=self.TOKEN_LIFETIME_MIN)


class ApiKeySettings(BaseModel):
    # Counts only active (non-revoked) keys -- revoking an old key frees up
    # a slot, so this isn't a lifetime cap.
    MAX_PER_USER: int = Field(ge=1, default=10)


class SearchSettings(BaseModel):
    """
    Search (docs/plans/11-search.md, Step 8; SCH.D4.OP.J1.A1), under the SEARCH_ prefix.

    BACKEND chooses what answers account and organization search. "postgres", the default, uses
    Postgres's built-in text search and needs nothing beyond the database the app already has;
    "elasticsearch" sends searches to an Elasticsearch server, an optional upgrade for a deployment
    that outgrows it (AGENTS.md Clause 6.7). Anything else is refused at start-up, so a typo can't
    quietly pick a backend, the same way RATE_LIMIT_STORE refuses one.
    """

    BACKEND: Literal["postgres", "elasticsearch"] = "postgres"


class ElasticsearchSettings(BaseModel):
    """
    How the app reaches Elasticsearch when SEARCH_BACKEND=elasticsearch (docs/plans/11-search.md,
    Step 10; Decision 17), under the ELASTICSEARCH_ prefix. Unread otherwise.

    URL defaults to the bundled `elasticsearch` container, over plain HTTP inside the Docker
    network; an Elasticsearch on another machine is given as https://..., whose certificate the
    client trusts like any public site's. PASSWORD is the same variable the bundled container takes
    its `elastic` password from (docker-compose.yml), so one value in .secrets sets both sides.
    REQUEST_TIMEOUT_S is how long a search waits for an answer before giving up with 503 (Decision
    15), so a hung Elasticsearch can't hang every search.
    """

    URL: str = "http://elasticsearch:9200"
    USERNAME: str = "elastic"
    PASSWORD: str = ""
    REQUEST_TIMEOUT_S: float = Field(gt=0, default=5.0)
