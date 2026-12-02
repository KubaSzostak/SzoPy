"""Ready-made PostgreSQL connection config for psycopg (v3) applications.
"""

from typing import Annotated, Literal, TypeAlias

from szo.config.annotations import Secret
from szo.config.base_config import BaseConfig

SslMode: TypeAlias = Literal["disable", "allow", "prefer", "require", "verify-ca", "verify-full"]


def _quote_conninfo_value(value: str) -> str:
    # libpq quoting: empty values and values containing spaces, quotes, or
    # backslashes go in single quotes; ``'`` and ``\`` are backslash-escaped.
    if value and not any(char in value for char in " '\\"):
        return value
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


class PostgresConfig(BaseConfig):
    """PostgreSQL connection settings.

    Without a password, libpq looks it up itself: in the ``PGPASSWORD``
    variable, then in the pgpass file (``PGPASSFILE``, by default ``~/.pgpass``).
    """

    host: Annotated[str, "PostgreSQL server host"] = "localhost"
    port: Annotated[int, "PostgreSQL server port"] = 5432
    dbname: Annotated[str, "PostgreSQL database name"] = "postgres"
    user: Annotated[str, "PostgreSQL database user"] = "postgres"
    password: Annotated[Secret[str] | None, "PostgreSQL database password; without it libpq uses its pgpass file"] = None

    def connect_kwargs(
        self,
        connect_timeout: int | None = None,
        sslmode: SslMode | None = None,
        application_name: str | None = None,
    ) -> dict[str, str | int]:
        """Keyword arguments for ``psycopg.connect(**config.connect_kwargs())``.

        The password and the optional parameters are included only when provided.
        """
        kwargs: dict[str, str | int] = {
            "host": self.host,
            "port": self.port,
            "dbname": self.dbname,
            "user": self.user,
        }
        if self.password is not None:
            kwargs["password"] = self.password
        if connect_timeout is not None:
            kwargs["connect_timeout"] = connect_timeout
        if sslmode is not None:
            kwargs["sslmode"] = sslmode
        if application_name is not None:
            kwargs["application_name"] = application_name
        return kwargs

    def conninfo(
        self,
        connect_timeout: int | None = None,
        sslmode: SslMode | None = None,
        application_name: str | None = None,
    ) -> str:
        """libpq connection string: ``host=... port=... dbname=... user=... password=...``.

        The password and the optional parameters are appended only when
        provided. The result contains the password in clear text — do not log it.
        """
        parts = {
            "host": self.host,
            "port": str(self.port),
            "dbname": self.dbname,
            "user": self.user,
        }
        if self.password is not None:
            parts["password"] = self.password
        if connect_timeout is not None:
            parts["connect_timeout"] = str(connect_timeout)
        if sslmode is not None:
            parts["sslmode"] = sslmode
        if application_name is not None:
            parts["application_name"] = application_name
        return " ".join(f"{key}={_quote_conninfo_value(value)}" for key, value in parts.items())
