#!/usr/bin/env python3
"""Entry point used by the installed GNOME launcher and D-Bus service."""

from dictation_desk.history_app import main


if __name__ == "__main__":
    raise SystemExit(main())
