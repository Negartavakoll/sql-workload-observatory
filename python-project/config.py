"""Centralized configuration for the DB Workload Analyzer Python engine.

Secrets are read only from the process environment, optionally seeded from an
untracked ``.env`` file next to this module. Nothing secret is stored in source
code, logs, CSV files, manifests or live snapshots.

Environment keys (see ``.env.example``):

    BPC_SQL_SERVER                     SQL Server host or instance name
    BPC_SQL_DATABASE                   database under test
    BPC_SQL_USERNAME                   SQL login (least privilege, test only)
    BPC_SQL_PASSWORD                   SQL login password
    BPC_SQL_DRIVER                     ODBC driver name
    BPC_SQL_AUTH_MODE                  sql | windows
    BPC_SQL_ENCRYPT                    true/false
    BPC_SQL_TRUST_SERVER_CERTIFICATE   true/false
    BPC_SQL_CONNECT_TIMEOUT_SECONDS    positive integer
    BPC_SQL_QUERY_TIMEOUT_SECONDS      positive integer
    BPC_LIVE_PUBLISHER                 jsonl | none
    BPC_LIVE_INTERVAL_SECONDS          positive number (default 5)

This module is the single place that builds a SQL Server connection string.
Every other module must call ``build_connection_string``; duplicate builders
are not allowed because they drift and leak credentials into new places.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

PROJECT_DIR = Path(__file__).resolve().parent
ENV_FILE = PROJECT_DIR / ".env"

DEFAULT_SERVER = "localhost"
DEFAULT_DATABASE = "RNDB"
DEFAULT_DRIVER = "ODBC Driver 17 for SQL Server"
DEFAULT_AUTH_MODE = "sql"
DEFAULT_ENCRYPT = False
DEFAULT_CONNECT_TIMEOUT_SECONDS = 10
DEFAULT_QUERY_TIMEOUT_SECONDS = 60
DEFAULT_LIVE_PUBLISHER = "jsonl"
DEFAULT_LIVE_INTERVAL_SECONDS = 5.0

LIVE_PUBLISHERS = ("jsonl", "none")
AUTH_MODES = ("sql", "windows")

ENV_KEYS = {
    "server": "BPC_SQL_SERVER",
    "database": "BPC_SQL_DATABASE",
    "username": "BPC_SQL_USERNAME",
    "password": "BPC_SQL_PASSWORD",
    "driver": "BPC_SQL_DRIVER",
    "auth_mode": "BPC_SQL_AUTH_MODE",
    "encrypt": "BPC_SQL_ENCRYPT",
    "trust_certificate": "BPC_SQL_TRUST_SERVER_CERTIFICATE",
    "connect_timeout": "BPC_SQL_CONNECT_TIMEOUT_SECONDS",
    "query_timeout": "BPC_SQL_QUERY_TIMEOUT_SECONDS",
    "live_publisher": "BPC_LIVE_PUBLISHER",
    "live_interval": "BPC_LIVE_INTERVAL_SECONDS",
}


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid.

    Messages never contain secret values, only the names of the keys involved.
    """


@dataclass(frozen=True)
class Settings:
    """Immutable, validated engine configuration."""

    server: str
    database: str
    username: str = ""
    password: str = field(default="", repr=False)
    driver: str = DEFAULT_DRIVER
    trust_certificate: bool = True
    connect_timeout_seconds: int = DEFAULT_CONNECT_TIMEOUT_SECONDS
    query_timeout_seconds: int = DEFAULT_QUERY_TIMEOUT_SECONDS
    live_publisher: str = DEFAULT_LIVE_PUBLISHER
    live_interval_seconds: float = DEFAULT_LIVE_INTERVAL_SECONDS
    auth_mode: str = DEFAULT_AUTH_MODE
    encrypt: bool = DEFAULT_ENCRYPT

    def has_credentials(self) -> bool:
        if self.auth_mode == "windows":
            return True
        return bool(self.username.strip()) and bool(self.password)

    def connection_string(self, require_credentials: bool = True) -> str:
        """Build an ODBC connection string.

        ``require_credentials=False`` is only for legacy modules that build a
        string at import time; runtime connection paths must keep the default
        so a misconfigured environment fails fast and loudly.
        """
        if require_credentials and self.auth_mode == "sql" and not self.has_credentials():
            raise ConfigError(
                "SQL credentials are not configured. Set "
                f"{ENV_KEYS['username']} and {ENV_KEYS['password']} "
                "(copy .env.example to .env and fill in the test account)."
            )
        parts = [
            f"DRIVER={{{self.driver}}}",
            f"SERVER={_odbc_value(self.server)}",
            f"DATABASE={_odbc_value(self.database)}",
        ]
        if self.auth_mode == "windows":
            parts.append("Trusted_Connection=yes")
        else:
            parts.append(f"UID={_odbc_value(self.username)}")
            parts.append(f"PWD={_odbc_value(self.password)}")
        parts.append("Encrypt=" + ("yes" if self.encrypt else "no"))
        parts.append("TrustServerCertificate=" + ("yes" if self.trust_certificate else "no"))
        return ";".join(parts) + ";"

    def describe(self) -> Dict[str, object]:
        """Public, log-safe description used by the experiment manifest."""
        return {
            "server": self.server,
            "database": self.database,
            "driver": self.driver,
            "auth_mode": self.auth_mode,
            "encrypt": self.encrypt,
            "trust_server_certificate": self.trust_certificate,
            "connect_timeout_seconds": self.connect_timeout_seconds,
            "query_timeout_seconds": self.query_timeout_seconds,
            "live_publisher": self.live_publisher,
            "live_interval_seconds": self.live_interval_seconds,
            "credentials_configured": self.has_credentials(),
        }


def _odbc_value(value: str) -> str:
    """Quote an ODBC value so separators inside a secret cannot break parsing."""
    if value == "":
        return "{}"
    if any(ch in value for ch in ";{}=\n\r") or value != value.strip():
        return "{" + value.replace("}", "}}") + "}"
    return value


def _apply_dotenv(path: Path) -> None:
    """Seed ``os.environ`` from a simple KEY=VALUE file without overriding it."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def _read_text(key: str, default: str) -> str:
    return os.environ.get(ENV_KEYS[key], default)


def _parse_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(ENV_KEYS[key])
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in ("1", "true", "yes", "on"):
        return True
    if normalized in ("0", "false", "no", "off"):
        return False
    raise ConfigError(
        f"{ENV_KEYS[key]} must be a boolean (true/false), got an invalid value."
    )


def _parse_positive_int(key: str, default: int) -> int:
    raw = os.environ.get(ENV_KEYS[key])
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{ENV_KEYS[key]} must be an integer.") from exc
    if value <= 0:
        raise ConfigError(f"{ENV_KEYS[key]} must be greater than zero.")
    return value


def _parse_positive_float(key: str, default: float) -> float:
    raw = os.environ.get(ENV_KEYS[key])
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{ENV_KEYS[key]} must be a number.") from exc
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{ENV_KEYS[key]} must be a finite number greater than zero.")
    return value


def load_settings(env_file: Optional[Path] = None) -> Settings:
    """Load and validate settings. Raises ConfigError on bad input."""
    _apply_dotenv(ENV_FILE if env_file is None else env_file)

    server = _read_text("server", DEFAULT_SERVER).strip()
    database = _read_text("database", DEFAULT_DATABASE).strip()
    driver = _read_text("driver", DEFAULT_DRIVER).strip()
    auth_mode = _read_text("auth_mode", DEFAULT_AUTH_MODE).strip().lower()
    if not server:
        raise ConfigError(f"{ENV_KEYS['server']} must not be empty.")
    if not database:
        raise ConfigError(f"{ENV_KEYS['database']} must not be empty.")
    if not driver:
        raise ConfigError(f"{ENV_KEYS['driver']} must not be empty.")
    if auth_mode not in AUTH_MODES:
        raise ConfigError(
            f"{ENV_KEYS['auth_mode']} must be one of: " + ", ".join(AUTH_MODES)
        )

    live_publisher = _read_text("live_publisher", DEFAULT_LIVE_PUBLISHER).strip().lower()
    if live_publisher not in LIVE_PUBLISHERS:
        raise ConfigError(
            f"{ENV_KEYS['live_publisher']} must be one of: "
            + ", ".join(LIVE_PUBLISHERS)
        )

    return Settings(
        server=server,
        database=database,
        username=_read_text("username", "").strip(),
        password=_read_text("password", ""),
        driver=driver,
        auth_mode=auth_mode,
        encrypt=_parse_bool("encrypt", DEFAULT_ENCRYPT),
        trust_certificate=_parse_bool("trust_certificate", True),
        connect_timeout_seconds=_parse_positive_int(
            "connect_timeout", DEFAULT_CONNECT_TIMEOUT_SECONDS
        ),
        query_timeout_seconds=_parse_positive_int(
            "query_timeout", DEFAULT_QUERY_TIMEOUT_SECONDS
        ),
        live_publisher=live_publisher,
        live_interval_seconds=_parse_positive_float(
            "live_interval", DEFAULT_LIVE_INTERVAL_SECONDS
        ),
    )


def build_connection_string(
    require_credentials: bool = True, settings: Optional[Settings] = None
) -> str:
    """Single entry point for connection-string construction."""
    return (settings or load_settings()).connection_string(require_credentials)


def require_pyodbc():
    """Import pyodbc lazily so tests and tooling do not need the driver."""
    try:
        import pyodbc
    except ImportError as exc:
        raise ConfigError(
            "pyodbc is not installed for this interpreter. Install the runtime "
            "requirements first: python -m pip install -r requirements.txt"
        ) from exc
    return pyodbc


_REDACTION_PATTERNS = (
    (re.compile(r"(?i)\b(pwd|password)\s*=\s*[^;\s]*"), r"\1=***"),
    (re.compile(r"(?i)\b(uid|user\s*id)\s*=\s*[^;\s]*"), r"\1=***"),
    (re.compile(r"(?i)(\b(?:https?|tcp)://)[^/\s@]+:[^/\s@]+@"), r"\1***:***@"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]+"), r"\1 ***"),
)


def sanitize_error(value: object, limit: int = 500) -> str:
    """Return a single-line, truncated, credential-free error description.

    Used for every CSV, manifest and log field that carries an error message so
    a driver or OS message can never leak a connection string or password.
    """
    text = "" if value is None else str(value)

    settings: Optional[Settings]
    try:
        settings = load_settings()
    except ConfigError:
        settings = None
    if settings is not None and settings.password and len(settings.password) >= 4:
        text = text.replace(settings.password, "***")

    for pattern, replacement in _REDACTION_PATTERNS:
        text = pattern.sub(replacement, text)

    text = re.sub(r"\s+", " ", text).strip()
    if limit > 3 and len(text) > limit:
        text = text[: limit - 3] + "..."
    return text


_LEGACY_ATTRIBUTES = {
    "SERVER": "server",
    "DATABASE": "database",
    "USERNAME": "username",
    "PASSWORD": "password",
    "DRIVER": "driver",
}


def __getattr__(name: str):
    """Backward compatibility for legacy modules that import bare constants.

    They used to be module-level constants in this file. Legacy scripts may keep
    importing them; the values now come from the environment, never from source.
    """
    if name in _LEGACY_ATTRIBUTES:
        return getattr(load_settings(), _LEGACY_ATTRIBUTES[name])
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
