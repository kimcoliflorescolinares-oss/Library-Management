from django import forms

from .models import LibraryHoliday, LibrarySchedule


class ScheduleForm(forms.ModelForm):
    class Meta:
        model = LibrarySchedule
        fields = ("is_open", "morning_start", "morning_end",
                  "afternoon_start", "afternoon_end", "notes")
        widgets = {
            "is_open": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "morning_start": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "morning_end": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "afternoon_start": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "afternoon_end": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "notes": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean(self):
        data = super().clean()
        morning_start = data.get("morning_start")
        morning_end = data.get("morning_end")
        afternoon_start = data.get("afternoon_start")
        afternoon_end = data.get("afternoon_end")
        if all([morning_start, morning_end, afternoon_start, afternoon_end]):
            if not (morning_start < morning_end <= afternoon_start < afternoon_end):
                raise forms.ValidationError(
                    "Sessions must run in order: morning start, morning end, "
                    "afternoon start, afternoon end."
                )
        return data


class HolidayForm(forms.ModelForm):
    class Meta:
        model = LibraryHoliday
        fields = ("date", "name", "kind", "is_closed",
                  "morning_start", "morning_end", "afternoon_start", "afternoon_end",
                  "notes")
        widgets = {
            "date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "kind": forms.Select(attrs={"class": "form-select"}),
            "is_closed": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "morning_start": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "morning_end": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "afternoon_start": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "afternoon_end": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "notes": forms.TextInput(attrs={"class": "form-control"}),
        }
