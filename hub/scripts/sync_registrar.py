"""Synchronize the Registrar masterlist through its REST API.

Usage (from hub/):
    python -m scripts.sync_registrar
"""
import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB))

from app.db import init_db  # noqa: E402
from app.registrar_sync import RegistrarSyncError, sync_registrar_students  # noqa: E402
from app.registrar_client import RegistrarError  # noqa: E402


def main():
    try:
        init_db()
        result = sync_registrar_students()
    except (RegistrarError, RegistrarSyncError, OSError, RuntimeError, ValueError) as exc:
        print(f"Registrar synchronization failed: {exc}")
        return 1
    print("Registrar synchronization completed")
    for key, value in result.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
