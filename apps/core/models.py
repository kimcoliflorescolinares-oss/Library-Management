from django.conf import settings
from django.db import models


class SystemSetting(models.Model):
    """Key/value configuration editable by administrators only."""

    key = models.CharField(max_length=80, unique=True)
    value = models.CharField(max_length=500, blank=True)
    label = models.CharField(max_length=150, blank=True)
    help_text = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key

    @classmethod
    def get(cls, key, default=None):
        row = cls.objects.filter(key=key).first()
        return row.value if row else default

    @classmethod
    def get_int(cls, key, default=0):
        try:
            return int(cls.get(key, default))
        except (TypeError, ValueError):
            return default

    @classmethod
    def get_bool(cls, key, default=False):
        value = cls.get(key)
        if value is None:
            return default
        return str(value).lower() in {"1", "true", "yes", "on"}

    @classmethod
    def set(cls, key, value, label="", help_text=""):
        obj, _ = cls.objects.update_or_create(
            key=key,
            defaults={
                "value": str(value),
                "label": label or key.replace("_", " ").title(),
                "help_text": help_text,
            },
        )
        return obj


class BackupRecord(models.Model):
    class Kind(models.TextChoices):
        MANUAL = "manual", "Manual"
        RESTORE = "restore", "Restore point"

    filename = models.CharField(max_length=255, unique=True)
    size_bytes = models.BigIntegerField(default=0)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.MANUAL)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="backups",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def size_display(self):
        size = float(self.size_bytes)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024 or unit == "GB":
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{self.size_bytes} B"

    def __str__(self):
        return self.filename
