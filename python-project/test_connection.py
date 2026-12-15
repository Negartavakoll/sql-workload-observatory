"""Read-only SQL Server connection diagnostic for the configured RNDB target.

This script uses the same configuration and connection builder as the experiment
runner. It does not prompt for credentials and never prints a password.
"""
from __future__ import annotations

import config


def main() -> int:
    settings = config.load_settings()
    pyodbc = config.require_pyodbc()
    connection = pyodbc.connect(
        settings.connection_string(), timeout=settings.connect_timeout_seconds
    )
    try:
        connection.timeout = settings.query_timeout_seconds
        cursor = connection.cursor()
        try:
            cursor.execute(
                "SELECT @@SERVERNAME AS ServerName, DB_NAME() AS DatabaseName, "
                "CONVERT(nvarchar(256), SERVERPROPERTY('ProductVersion')) AS ProductVersion"
            )
            print(cursor.fetchone())
        finally:
            cursor.close()
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
