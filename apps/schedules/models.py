from django.db import models


class LibrarySchedule(models.Model):
    """Weekly operating schedule. Morning and afternoon sessions with a lunch
    break between them, using Asia/Manila local time."""

    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    day_of_week = models.PositiveSmallIntegerField(choices=Weekday.choices, unique=True)
    is_open = models.BooleanField(default=True)
    morning_start = models.TimeField(default="08:00")
    morning_end = models.TimeField(default="12:00")
    afternoon_start = models.TimeField(default="13:00")
    afternoon_end = models.TimeField(default="17:00")
    notes = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["day_of_week"]
        verbose_name = "library schedule"
        verbose_name_plural = "library schedules"

    def __str__(self):
        if not self.is_open:
            return f"{self.get_day_of_week_display()}: Closed"
        return (f"{self.get_day_of_week_display()}: "
                f"{self.morning_start:%H:%M}-{self.morning_end:%H:%M}, "
                f"{self.afternoon_start:%H:%M}-{self.afternoon_end:%H:%M}")


class LibraryHoliday(models.Model):
    class Kind(models.TextChoices):
        HOLIDAY = "holiday", "Holiday"
        SPECIAL_CLOSURE = "special_closure", "Special closure"
        SPECIAL_HOURS = "special_hours", "Special operating hours"

    date = models.DateField(unique=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=Kind.choices,
                            default=Kind.HOLIDAY)
    is_closed = models.BooleanField(default=True)
    morning_start = models.TimeField(null=True, blank=True)
    morning_end = models.TimeField(null=True, blank=True)
    afternoon_start = models.TimeField(null=True, blank=True)
    afternoon_end = models.TimeField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]
        verbose_name = "holiday / closure"
        verbose_name_plural = "holidays and closures"

    def __str__(self):
        return f"{self.date} — {self.name}"
