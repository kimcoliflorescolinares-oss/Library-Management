"""Server-authoritative library status calculation (Asia/Manila)."""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import LibraryHoliday, LibrarySchedule

OPEN = "open"
LUNCH = "lunch"
CLOSED = "closed"

STATUS_LABELS = {
    OPEN: "OPEN",
    LUNCH: "LUNCH BREAK",
    CLOSED: "CLOSED",
}


@dataclass
class LibraryStatus:
    status: str
    label: str
    message: str
    local_now: datetime
    schedule: LibrarySchedule | None
    holiday: LibraryHoliday | None = None
    next_change: datetime | None = None
    next_change_label: str = ""
    next_opening: datetime | None = None
    is_holiday: bool = False

    @property
    def is_open(self):
        return self.status == OPEN

    @property
    def is_lunch(self):
        return self.status == LUNCH

    @property
    def is_closed(self):
        return self.status == CLOSED

    @property
    def seconds_to_change(self):
        if not self.next_change:
            return 0
        return max(int((self.next_change - self.local_now).total_seconds()), 0)

    @property
    def morning_range(self):
        if self.schedule:
            return _fmt(self.schedule.morning_start), _fmt(self.schedule.morning_end)
        return "08:00 AM", "12:00 NN"

    @property
    def afternoon_range(self):
        if self.schedule:
            return _fmt(self.schedule.afternoon_start), _fmt(self.schedule.afternoon_end)
        return "01:00 PM", "05:00 PM"

    @property
    def lunch_range(self):
        if self.schedule:
            return _fmt(self.schedule.morning_end), _fmt(self.schedule.afternoon_start)
        return "12:00 NN", "01:00 PM"

    def to_dict(self):
        return {
            "status": self.status,
            "label": self.label,
            "message": self.message,
            "server_time": self.local_now.isoformat(),
            "server_date": self.local_now.strftime("%A, %B %d, %Y"),
            "server_clock": self.local_now.strftime("%I:%M:%S %p"),
            "next_change": self.next_change.isoformat() if self.next_change else None,
            "next_change_label": self.next_change_label,
            "next_opening": self.next_opening.isoformat() if self.next_opening else None,
            "seconds_to_change": self.seconds_to_change,
            "is_holiday": self.is_holiday,
            "holiday_name": self.holiday.name if self.holiday else "",
            "morning": self.morning_range,
            "lunch": self.lunch_range,
            "afternoon": self.afternoon_range,
            "schedule_open": bool(self.schedule and self.schedule.is_open),
        }


def _fmt(value: time) -> str:
    return value.strftime("%I:%M %p").replace(" 0", " ").replace("AM", "AM").replace("PM", "PM")


def _combine(day, naive_time: time) -> datetime:
    return timezone.make_aware(datetime.combine(day, naive_time), timezone.get_current_timezone())


def _sessions(schedule: LibrarySchedule | None, holiday: LibraryHoliday | None, day):
    """Return (morning_start, morning_end, afternoon_start, afternoon_end) or None."""
    if holiday is not None:
        if holiday.is_closed:
            return None
        if None not in (holiday.morning_start, holiday.morning_end,
                        holiday.afternoon_start, holiday.afternoon_end):
            return (holiday.morning_start, holiday.morning_end,
                    holiday.afternoon_start, holiday.afternoon_end)
        return None
    if schedule is None or not schedule.is_open:
        return None
    return (schedule.morning_start, schedule.morning_end,
            schedule.afternoon_start, schedule.afternoon_end)


def get_schedule_for(day):
    return LibrarySchedule.objects.filter(day_of_week=day.weekday()).first()


def get_library_status(now: datetime | None = None) -> LibraryStatus:
    local_now = timezone.localtime(now) if now else timezone.localtime()
    today = local_now.date()
    schedule = get_schedule_for(today)
    holiday = LibraryHoliday.objects.filter(date=today).first()
    sessions = _sessions(schedule, holiday, today)

    if sessions is None:
        reason = "Holiday closure" if holiday and holiday.is_closed else "No scheduled service"
        next_opening, next_opening_label = _find_next_opening(local_now)
        message = (
            f"Library is closed today ({holiday.name})." if holiday and holiday.is_closed
            else "Library is closed today."
        )
        if schedule and not schedule.is_open and not holiday:
            message = "Library is closed today (no service scheduled)."
        return LibraryStatus(
            status=CLOSED,
            label=STATUS_LABELS[CLOSED],
            message=message,
            local_now=local_now,
            schedule=schedule,
            holiday=holiday,
            next_change=next_opening,
            next_change_label=f"Opens {next_opening_label}",
            next_opening=next_opening,
            is_holiday=bool(holiday and holiday.is_closed),
        )

    m_start, m_end, a_start, a_end = sessions
    current = local_now.time()
    morning_open = _combine(today, m_start)
    morning_close = _combine(today, m_end)
    afternoon_open = _combine(today, a_start)
    afternoon_close = _combine(today, a_end)

    if m_start <= current < m_end:
        return LibraryStatus(
            status=OPEN, label=STATUS_LABELS[OPEN],
            message="The library is open. Welcome to CSAP LIBRIX.",
            local_now=local_now, schedule=schedule, holiday=holiday,
            next_change=morning_close,
            next_change_label=f"Lunch break at {_fmt(m_end)}",
        )
    if m_end <= current < a_start:
        return LibraryStatus(
            status=LUNCH, label=STATUS_LABELS[LUNCH],
            message="The library is on its lunch break. Service resumes shortly.",
            local_now=local_now, schedule=schedule, holiday=holiday,
            next_change=afternoon_open,
            next_change_label=f"Resumes at {_fmt(a_start)}",
        )
    if a_start <= current < a_end:
        return LibraryStatus(
            status=OPEN, label=STATUS_LABELS[OPEN],
            message="The library is open. Welcome to CSAP LIBRIX.",
            local_now=local_now, schedule=schedule, holiday=holiday,
            next_change=afternoon_close,
            next_change_label=f"Closes at {_fmt(a_end)}",
        )
    if current < m_start:
        # Before the morning session starts today.
        return LibraryStatus(
            status=CLOSED, label=STATUS_LABELS[CLOSED],
            message=f"Library opens at {_fmt(m_start)}.",
            local_now=local_now, schedule=schedule, holiday=holiday,
            next_change=morning_open,
            next_change_label=f"Opens at {_fmt(m_start)}",
            next_opening=morning_open,
        )
    next_opening, next_opening_label = _find_next_opening(local_now)
    return LibraryStatus(
        status=CLOSED, label=STATUS_LABELS[CLOSED],
        message="The library is closed for today.",
        local_now=local_now, schedule=schedule, holiday=holiday,
        next_change=next_opening,
        next_change_label=f"Opens {next_opening_label}",
        next_opening=next_opening,
    )


def _find_next_opening(local_now: datetime):
    """Return (datetime, human label) of the next scheduled opening."""
    for offset in range(0, 8):
        day = local_now.date() + timedelta(days=offset)
        holiday = LibraryHoliday.objects.filter(date=day).first()
        schedule = get_schedule_for(day)
        sessions = _sessions(schedule, holiday, day)
        if sessions is None:
            continue
        m_start, m_end, a_start, _a_end = sessions
        candidates = [_combine(day, m_start), _combine(day, a_start)]
        for candidate in candidates:
            if candidate > local_now:
                if offset == 0:
                    label = "today at " + _fmt(candidate.time())
                elif offset == 1:
                    label = "tomorrow at " + _fmt(candidate.time())
                else:
                    label = candidate.strftime("%A") + " at " + _fmt(candidate.time())
                return candidate, label
    fallback = local_now + timedelta(days=1)
    return fallback, fallback.strftime("%A")


def is_library_open(now: datetime | None = None) -> bool:
    return get_library_status(now).is_open
