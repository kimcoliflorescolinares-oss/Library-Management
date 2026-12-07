from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from apps.courses.models import Course

from .models import ApprovalStatus, Role, User, YearLevel


class CSAPLoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Username or student ID", max_length=150,
        widget=forms.TextInput(attrs={
            "class": "form-control form-control-lg", "autofocus": True,
            "placeholder": "Username or student ID", "autocomplete": "username",
        }),
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={
            "class": "form-control form-control-lg", "placeholder": "Password",
            "autocomplete": "current-password",
        }),
    )

    def clean_username(self):
        value = (self.cleaned_data.get("username") or "").strip()
        if value and not User.objects.filter(username__iexact=value).exists():
            # Allow sign-in with the institutional student ID.
            match = User.objects.filter(student_id__iexact=value).first()
            if match:
                return match.username
        return value


class StudentRegistrationForm(UserCreationForm):
    first_name = forms.CharField(max_length=60, widget=forms.TextInput(
        attrs={"class": "form-control", "placeholder": "First name"}))
    middle_name = forms.CharField(max_length=60, required=False, widget=forms.TextInput(
        attrs={"class": "form-control", "placeholder": "Middle name (optional)"}))
    last_name = forms.CharField(max_length=60, widget=forms.TextInput(
        attrs={"class": "form-control", "placeholder": "Last name"}))
    email = forms.EmailField(widget=forms.EmailInput(
        attrs={"class": "form-control", "placeholder": "you@csap.edu.ph"}))
    contact_number = forms.CharField(max_length=20, widget=forms.TextInput(
        attrs={"class": "form-control", "placeholder": "09XXXXXXXXX"}))
    student_id = forms.CharField(max_length=30, widget=forms.TextInput(
        attrs={"class": "form-control", "placeholder": "e.g. 2024-00123"}))
    year_level = forms.ChoiceField(choices=YearLevel.choices, widget=forms.Select(
        attrs={"class": "form-select"}))
    course = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_active=True), required=True,
        empty_label="Select your course",
        widget=forms.Select(attrs={"class": "form-select"}),
        error_messages={"required": "Please select your course."},
    )

    class Meta:
        model = User
        fields = ("student_id", "first_name", "middle_name", "last_name",
                  "email", "contact_number", "year_level", "course")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.update({
            "class": "form-control", "placeholder": "Password",
            "autocomplete": "new-password",
        })
        self.fields["password2"].widget.attrs.update({
            "class": "form-control", "placeholder": "Confirm password",
            "autocomplete": "new-password",
        })

    def clean_student_id(self):
        value = (self.cleaned_data["student_id"] or "").strip()
        if User.objects.filter(student_id__iexact=value).exists():
            raise ValidationError("That student ID is already registered.")
        return value

    def clean_email(self):
        value = (self.cleaned_data["email"] or "").strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise ValidationError("That email address is already registered.")
        return value

    def clean_contact_number(self):
        value = (self.cleaned_data.get("contact_number") or "").strip()
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) < 10:
            raise ValidationError("Enter a valid contact number (at least 10 digits).")
        return value

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = Role.STUDENT
        user.approval_status = ApprovalStatus.PENDING
        user.email = self.cleaned_data["email"].lower()
        user.first_name = self.cleaned_data["first_name"].strip()
        user.middle_name = self.cleaned_data.get("middle_name", "").strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.contact_number = self.cleaned_data["contact_number"].strip()
        user.year_level = self.cleaned_data["year_level"]
        user.course = self.cleaned_data["course"]
        user.student_id = self.cleaned_data["student_id"].strip()
        user.username = user.student_id.lower().replace(" ", "")
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "middle_name", "last_name", "email", "contact_number")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "middle_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_number": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_email(self):
        email = (self.cleaned_data["email"] or "").strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("That email address is already in use.")
        return email


class StaffCreateForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "username")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "username": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("password1", "password2"):
            self.fields[name].widget.attrs.update({"class": "form-control"})

    def clean_email(self):
        email = (self.cleaned_data["email"] or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("That email address is already in use.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = Role.LIBRARIAN
        user.approval_status = ApprovalStatus.APPROVED
        if commit:
            user.save()
        return user


class StudentEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "middle_name", "last_name", "email",
                  "contact_number", "student_id", "year_level", "course", "is_active")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "middle_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_number": forms.TextInput(attrs={"class": "form-control"}),
            "student_id": forms.TextInput(attrs={"class": "form-control"}),
            "year_level": forms.Select(attrs={"class": "form-select"}),
            "course": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].queryset = Course.objects.all()
