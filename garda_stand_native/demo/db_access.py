"""Theme-scoped, read-only database connections backed by generator dialects."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from garda_stand import dialects
from garda_stand_native.demo.theme_registry import list_themes

CONNECT_TIMEOUT_SECONDS = 5
QUERY_TIMEOUT_MS = 15_000
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class ConnectionConfig:
    dialect: str
    host: str
    port: int
    user: str
    database: str
    schema: str
    password_env: str


@dataclass(frozen=True)
class ThemeConnections:
    theme_key: str
    label: str
    original: ConnectionConfig
    masked: ConnectionConfig


def _connection_config(theme_key: str, side: str, raw: object) -> ConnectionConfig:
    if not isinstance(raw, dict):
        raise ValueError(f"missing {side} connection for theme {theme_key}")
    if "password" in raw or "passwd" in raw:
        raise ValueError(f"plain-text password is not allowed in connection config: {theme_key}.{side}")

    dialect = raw.get("dialect")
    if dialect not in dialects.DIALECTS:
        raise ValueError(f"unknown database dialect for {theme_key}.{side}: {dialect}")
    database = raw.get("database")
    password_env = raw.get("password_env")
    if not isinstance(database, str) or not database.strip():
        raise ValueError(f"database is required for {theme_key}.{side}")
    if not isinstance(password_env, str) or not _ENV_NAME.fullmatch(password_env):
        raise ValueError(f"password_env must name an environment variable for {theme_key}.{side}")

    port = raw.get("port") or dialects.DIALECTS[dialect]["port"]
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise ValueError(f"invalid database port for {theme_key}.{side}") from None
    if not 1 <= port <= 65535:
        raise ValueError(f"invalid database port for {theme_key}.{side}")

    host = raw.get("host", "localhost")
    user = raw.get("user", "")
    schema = raw.get("schema", "")
    if not all(isinstance(value, str) for value in (host, user, schema)):
        raise ValueError(f"host, user, and schema must be strings for {theme_key}.{side}")
    if not host.strip():
        raise ValueError(f"host is required for {theme_key}.{side}")

    return ConnectionConfig(
        dialect=dialect,
        host=host.strip(),
        port=port,
        user=user.strip(),
        database=database.strip(),
        schema=schema.strip(),
        password_env=password_env,
    )


def load_theme_connections(source: str | Path | Mapping[str, object]) -> dict[str, ThemeConnections]:
    """Load and validate one original/masked pair for each generator theme."""
    if isinstance(source, (str, Path)):
        with Path(source).open(encoding="utf-8") as file:
            payload = json.load(file)
    else:
        payload = source

    if not isinstance(payload, Mapping):
        raise ValueError("connection config must be a JSON object")
    raw_themes = payload.get("themes")
    if not isinstance(raw_themes, Mapping):
        raise ValueError("connection config must contain a themes object")

    expected = {theme.key for theme in list_themes()}
    actual = set(raw_themes)
    missing = expected - actual
    unknown = actual - expected
    if missing:
        raise ValueError("missing theme connection pairs: " + ", ".join(sorted(missing)))
    if unknown:
        raise ValueError("unknown themes in connection config: " + ", ".join(sorted(unknown)))

    result: dict[str, ThemeConnections] = {}
    for theme in list_themes():
        raw_pair = raw_themes[theme.key]
        if not isinstance(raw_pair, Mapping):
            raise ValueError(f"invalid connection pair for theme {theme.key}")
        original = _connection_config(theme.key, "original", raw_pair.get("original"))
        masked = _connection_config(theme.key, "masked", raw_pair.get("masked"))
        if original.dialect != masked.dialect:
            raise ValueError(f"original and masked connections must use the same dialect for {theme.key}")
        result[theme.key] = ThemeConnections(
            theme_key=theme.key,
            label=str(raw_pair.get("label", theme.label)),
            original=original,
            masked=masked,
        )
    return result


_THEME_CONNECTIONS: dict[str, ThemeConnections] = {}


def configure_theme_connections(connections: Mapping[str, ThemeConnections]) -> None:
    global _THEME_CONNECTIONS
    expected = {theme.key for theme in list_themes()}
    if set(connections) != expected:
        raise ValueError("configured connection pairs must cover exactly the four themes")
    _THEME_CONNECTIONS = dict(connections)


def get_theme_connections(theme_key: str) -> ThemeConnections:
    try:
        return _THEME_CONNECTIONS[theme_key]
    except KeyError:
        raise KeyError(f"unknown theme: {theme_key}") from None


class ReadOnlyDb:
    """Restricted read surface around the shared DB adapter; raw connections stay private."""

    def __init__(self, adapter):
        self.__adapter = adapter
        self.kind = adapter.kind
        self.schema = adapter.schema
        self.database = adapter.database
        self.label = adapter.label

    def q(self, sql, params=None):
        statement = " ".join(str(sql).strip().upper().split())
        if statement != "SELECT 1":
            raise PermissionError("read-only database adapter only permits SELECT 1 probes")
        return self.__adapter.q(sql, params)

    def execute(self, sql):
        raise PermissionError("write statements are disabled for the viewer")

    def norm(self, name):
        return self.__adapter.norm(name)

    def qi(self, name):
        return self.__adapter.qi(name)

    def qt(self, table):
        return self.__adapter.qt(table)

    def tables(self):
        return self.__adapter.tables()

    def primary_key(self, table):
        return self.__adapter.primary_key(table)

    def columns(self, table):
        return self.__adapter.columns(table)

    def page(self, table, columns, key_columns, after, limit):
        return self.__adapter.page(table, columns, key_columns, after, limit)

    def filtered_page(self, table, columns, key_columns, **kwargs):
        return self.__adapter.filtered_page(table, columns, key_columns, **kwargs)

    def by_keys(self, table, columns, key_columns, keys):
        return self.__adapter.by_keys(table, columns, key_columns, keys)

    def pii_catalog(self):
        return self.__adapter.pii_catalog()

    def close(self):
        self.__adapter.close()


def open_connection(theme_key: str, side: str):
    """Open one configured theme side with read-purpose and bounded timeouts."""
    try:
        pair = _THEME_CONNECTIONS[theme_key]
    except KeyError:
        raise KeyError(f"unknown theme: {theme_key}") from None
    if side not in ("original", "masked"):
        raise ValueError("side must be 'original' or 'masked'")

    config = getattr(pair, side)
    password = os.environ.get(config.password_env)
    if not password:
        raise ValueError(f"missing secret environment variable: {config.password_env}")

    parameters = {
        "dialect": config.dialect,
        "host": config.host,
        "port": config.port,
        "user": config.user,
        "password": password,
        "database": config.database,
        "schema": config.schema,
    }
    adapter = dialects.connect(
        parameters,
        purpose="read",
        timeout_ms=QUERY_TIMEOUT_MS,
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
    )
    return ReadOnlyDb(adapter)
