from pathlib import Path
from typing import Final

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.base.main.config.settings import (
    AlertSettings,  # <-- NEW
    ApiKeySettings,
    AppSettings,
    CelerySettings,
    CookieSettings,
    CsrfSettings,
    ElasticsearchSettings,
    JwtSettings,
    MetricsSettings,
    PasswordHasherSettings,
    PasswordResetSettings,
    PostgresSettings,
    RateLimitSettings,
    RedisSettings,
    SearchSettings,
    SecurityHeadersSettings,
    SessionSettings,
    SqlaSettings,
)
from app.modules.organizations.main.config.settings import OrganizationSettings
from app.shared.main.config.settings import EmailSettings, StorageSettings

BASE_DIR: Final[Path] = Path(__file__).resolve().parents[5]
_ENV_FILE: Final[Path] = BASE_DIR.joinpath(".env")
_DEFAULT_CONFIG_DICT: Final[SettingsConfigDict] = SettingsConfigDict(
    env_file=_ENV_FILE,
    env_file_encoding="utf-8",
    extra="ignore",
    # A settings error stops the app and lands in the log. Without this, pydantic prints the values
    # too, a real password included (docs/plans/17-security.md, Decision 89; SEC.D5.SY.J1.A2). The
    # error still names the setting and says what's wrong with it.
    hide_input_in_errors=True,
)


def _load_settings[E: BaseSettings](env_cls: type[E]) -> E:
    return env_cls()


class AppEnvConfig(BaseSettings, AppSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="APP_")


class PostgresEnvConfig(BaseSettings, PostgresSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="POSTGRES_")


class SqlaEnvConfig(BaseSettings, SqlaSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="SQLA_")


class PasswordHasherEnvConfig(BaseSettings, PasswordHasherSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="PASSWORD_")


class JwtEnvConfig(BaseSettings, JwtSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="JWT_")


class SessionEnvConfig(BaseSettings, SessionSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="SESSION_")


class CookieEnvConfig(BaseSettings, CookieSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="COOKIE_")


class CsrfEnvConfig(BaseSettings, CsrfSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="CSRF_")


class SecurityHeadersEnvConfig(BaseSettings, SecurityHeadersSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="SECURITY_HEADERS_")


class MetricsEnvConfig(BaseSettings, MetricsSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="METRICS_")


class EmailEnvConfig(BaseSettings, EmailSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="EMAIL_")


class RedisEnvConfig(BaseSettings, RedisSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="REDIS_")


class CeleryEnvConfig(BaseSettings, CelerySettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="CELERY_")


# vvv NEW vvv
class AlertEnvConfig(BaseSettings, AlertSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="ALERT_")


class ApiKeyEnvConfig(BaseSettings, ApiKeySettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="API_KEY_")


class RateLimitEnvConfig(BaseSettings, RateLimitSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="RATE_LIMIT_")


# PASSWORD_RESET_ also starts with PasswordHasherEnvConfig's PASSWORD_, which is harmless: that
# class ignores names it has no field for (extra="ignore"), and has none starting with RESET_.
class PasswordResetEnvConfig(BaseSettings, PasswordResetSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="PASSWORD_RESET_")


class OrganizationEnvConfig(BaseSettings, OrganizationSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="ORGANIZATION_")


class SearchEnvConfig(BaseSettings, SearchSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="SEARCH_")


class ElasticsearchEnvConfig(BaseSettings, ElasticsearchSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="ELASTICSEARCH_")


class StorageEnvConfig(BaseSettings, StorageSettings):
    model_config = _DEFAULT_CONFIG_DICT | SettingsConfigDict(env_prefix="STORAGE_")


def load_app_settings() -> AppSettings:
    return _load_settings(AppEnvConfig)


def load_postgres_settings() -> PostgresSettings:
    return _load_settings(PostgresEnvConfig)


def load_sqla_settings() -> SqlaSettings:
    return _load_settings(SqlaEnvConfig)


def load_password_hasher_settings() -> PasswordHasherSettings:
    return _load_settings(PasswordHasherEnvConfig)


def load_jwt_settings() -> JwtSettings:
    return _load_settings(JwtEnvConfig)


def load_session_settings() -> SessionSettings:
    return _load_settings(SessionEnvConfig)


def load_cookie_settings() -> CookieSettings:
    return _load_settings(CookieEnvConfig)


def load_csrf_settings() -> CsrfSettings:
    return _load_settings(CsrfEnvConfig)


def load_security_headers_settings() -> SecurityHeadersSettings:
    return _load_settings(SecurityHeadersEnvConfig)


def load_metrics_settings() -> MetricsSettings:
    return _load_settings(MetricsEnvConfig)


def load_email_settings() -> EmailSettings:
    return _load_settings(EmailEnvConfig)


def load_redis_settings() -> RedisSettings:
    return _load_settings(RedisEnvConfig)


def load_celery_settings() -> CelerySettings:
    return _load_settings(CeleryEnvConfig)


# vvv NEW vvv
def load_alert_settings() -> AlertSettings:
    return _load_settings(AlertEnvConfig)


def load_api_key_settings() -> ApiKeySettings:
    return _load_settings(ApiKeyEnvConfig)


def load_rate_limit_settings() -> RateLimitSettings:
    return _load_settings(RateLimitEnvConfig)


def load_password_reset_settings() -> PasswordResetSettings:
    return _load_settings(PasswordResetEnvConfig)


def load_organization_settings() -> OrganizationSettings:
    return _load_settings(OrganizationEnvConfig)


def load_search_settings() -> SearchSettings:
    return _load_settings(SearchEnvConfig)


def load_elasticsearch_settings() -> ElasticsearchSettings:
    return _load_settings(ElasticsearchEnvConfig)


# File storage (docs/plans/12-file-storage.md, Step 4): shared's settings, loaded here with every
# other setting, as EmailSettings are.
class MissingStorageSettingsError(RuntimeError):
    """
    Raised at start-up when an S3 provider (STORAGE_BACKEND=aws, r2 or s3-compatible) is set without
    a setting the S3 adapter can't work without (docs/plans/12-file-storage.md, Step 11; Decision
    41). It names every missing setting at once, and never a value, since the secret key is among
    them (docs/plans/17-security.md, Decision 89).
    """


class ConflictingStorageSettingsError(RuntimeError):
    """
    Raised at start-up when STORAGE_BACKEND=aws is given an endpoint (Decision 41): left over from R2,
    say, it would send AWS keys to another service. It names the setting, never its value.
    """


# What the S3 adapter can't work without, with any provider: both buckets, the public address, and
# the keys. The region has a working default (us-east-1).
_REQUIRED_S3_SETTINGS: Final[tuple[str, ...]] = (
    "S3_PUBLIC_BUCKET",
    "S3_PRIVATE_BUCKET",
    "S3_PUBLIC_BASE_URL",
    "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY",
)

# The providers whose address boto3 can't work out, so it must be given (Decision 41).
_PROVIDERS_NEEDING_AN_ENDPOINT: Final[frozenset[str]] = frozenset({"r2", "s3-compatible"})


def load_storage_settings() -> StorageSettings:
    settings = _load_settings(StorageEnvConfig)
    # Checked here, where every program loads these settings (the web app, the public API, the
    # worker), so a half-configured S3 stops the app at once rather than at the first upload.
    if settings.BACKEND == "local":
        return settings
    backend = f"STORAGE_BACKEND={settings.BACKEND}"
    required = _REQUIRED_S3_SETTINGS
    if settings.BACKEND in _PROVIDERS_NEEDING_AN_ENDPOINT:
        required = ("S3_ENDPOINT_URL", *required)
    missing = [f"STORAGE_{name}" for name in required if not getattr(settings, name)]
    if missing:
        raise MissingStorageSettingsError(
            f"Refusing to start with {backend}, because these settings are empty: "
            + ", ".join(missing)
            + " (docs/plans/12-file-storage.md, Step 11)."
        )
    if settings.BACKEND == "aws" and settings.S3_ENDPOINT_URL:
        raise ConflictingStorageSettingsError(
            f"Refusing to start with {backend} and a STORAGE_S3_ENDPOINT_URL: AWS needs none, since its"
            " address comes from STORAGE_S3_REGION. An endpoint means STORAGE_BACKEND=r2 or s3-compatible"
            " (docs/plans/12-file-storage.md, Decision 41)."
        )
    return settings
