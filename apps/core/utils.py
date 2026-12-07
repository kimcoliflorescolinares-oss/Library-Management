"""Date helpers.

MySQL cannot evaluate ``__date`` lookups unless the server timezone tables are
loaded, so CSAP LIBRIX always filters datetime columns with explicit ranges in
the project timezone. This keeps queries portable and index friendly.
"""
from datetime import datetime, time, timedelta

from django.utils import timezone


def day_start(day):
    return timezone.make_aware(
        datetime.combine(day, time.min), timezone.get_current_timezone()
    )


def day_end(day):
    """Exclusive upper bound for a single day."""
    return day_start(day + timedelta(days=1))


def month_bounds(year, month):
    start = day_start(datetime(year, month, 1).date())
    if month == 12:
        end = day_start(datetime(year + 1, 1, 1).date())
    else:
        end = day_start(datetime(year, month + 1, 1).date())
    return start, end


def period_bounds(start_date, end_date):
    """Inclusive date range expressed as an aware datetime range."""
    return day_start(start_date), day_end(end_date)
