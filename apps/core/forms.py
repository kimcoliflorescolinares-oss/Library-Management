from django import forms

from apps.core.models import SystemSetting


class SystemSettingsForm(forms.Form):
    """Dynamically built from the SystemSetting rows."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for setting in SystemSetting.objects.all():
            self.fields[setting.key] = forms.CharField(
                label=setting.label or setting.key.replace("_", " ").title(),
                initial=setting.value,
                required=False,
                help_text=setting.help_text,
                widget=forms.TextInput(attrs={"class": "form-control"}),
            )
