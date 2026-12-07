"""Database backup and restoration.

Backups are JSON fixtures written to a protected directory outside
STATIC_ROOT and MEDIA_ROOT, so they can never be downloaded as public files.
Only administrators can trigger them through authenticated views.
"""
import os
from pathlib import Path

from django.conf import settings
from django.core import management
from django.utils import timezone

from .models import BackupRecord

BACKUP_DIR = Path(settings.BASE_DIR) / "backups"

SENSITIVE_APPS_EXCLUDED = {"sessions", "admin"}


def ensure_directory():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    return BACKUP_DIR


def create_backup(user=None, notes=""):
    directory = ensure_directory()
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    filename = f"csap-librix-backup-{stamp}.json"
    path = directory / filename
    excluded = list(SENSITIVE_APPS_EXCLUDED)
    management.call_command(
        "dumpdata",
        exclude=excluded,
        indent=2,
        output=str(path),
    )
    record = BackupRecord.objects.create(
        filename=filename,
        size_bytes=path.stat().st_size,
        created_by=user,
        notes=notes[:255],
    )
    return record


def backup_path(filename):
    """Resolve a backup file, refusing any path traversal."""
    safe = os.path.basename(filename)
    path = BACKUP_DIR / safe
    if not path.exists() or path.parent != BACKUP_DIR:
        return None
    return path


def restore_backup(record):
    path = backup_path(record.filename)
    if path is None:
        raise FileNotFoundError("Backup file not found.")
    # Keep a safety snapshot before destructive restore.
    create_backup(user=record.created_by, notes=f"Pre-restore snapshot for {record.filename}")
    management.call_command("loaddata", str(path))
    return record


def list_backups():
    return BackupRecord.objects.select_related("created_by")
