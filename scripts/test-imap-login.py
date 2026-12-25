#!/usr/bin/env python3
"""IMAP-Login testen (auf dem HA-Host). Nutzung:
  python3 scripts/test-imap-login.py imap.web.de lennart.wollatz@web.de
Passwort interaktiv oder via IMAP_PASSWORD=..."""
from __future__ import annotations

import getpass
import imaplib
import os
import ssl
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: test-imap-login.py <host> <username>", file=sys.stderr)
        return 2
    host = sys.argv[1]
    user = sys.argv[2]
    password = os.environ.get("IMAP_PASSWORD") or getpass.getpass("App-Passwort: ")
    port = 993
    ctx = ssl.create_default_context()
    try:
        client = imaplib.IMAP4_SSL(host, port, timeout=30, ssl_context=ctx)
        client.login(user, password)
        status, folders = client.list()
        client.logout()
    except imaplib.IMAP4.error as err:
        print(f"LOGIN fehlgeschlagen (Auth): {err}")
        return 1
    except OSError as err:
        print(f"Verbindung fehlgeschlagen: {err}")
        return 1
    if status != "OK":
        print(f"LIST Status: {status}")
        return 1
    count = len(folders or [])
    print(f"OK – Login erfolgreich, {count} Mailbox-Zeilen vom Server.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())