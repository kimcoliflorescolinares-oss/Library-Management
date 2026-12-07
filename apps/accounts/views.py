from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import client_ip, log_action
from apps.courses.models import Course
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .forms import (CSAPLoginForm, ProfileForm, StaffCreateForm, StudentEditForm,
                    StudentRegistrationForm)
from .models import ApprovalStatus, LoginAttempt, Role, StudentQRCode, User
from .permissions import admin_required, any_role_required, staff_required


class CSAPLoginView(LoginView):
    template_name = "accounts/login.html"
    form_class = CSAPLoginForm
    redirect_authenticated_user = True

    def _is_locked(self, username):
        since = timezone.now() - timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        failures = LoginAttempt.objects.filter(
            username__iexact=username, successful=False, created_at__gte=since,
        ).count()
        return failures >= settings.LOGIN_MAX_ATTEMPTS

    def post(self, request, *args, **kwargs):
        username = (request.POST.get("username") or "").strip()
        if username and self._is_locked(username):
            messages.error(
                request,
                "Too many failed sign-in attempts. Please wait "
                f"{settings.LOGIN_LOCKOUT_MINUTES} minutes and try again.",
            )
            return self.render_to_response(self.get_context_data())
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        user = form.get_user()
        if user.is_student and user.approval_status == ApprovalStatus.PENDING:
            messages.warning(request, "Your account is still awaiting administrator approval.")
            return self.render_to_response(self.get_context_data(form=form))
        if user.is_student and user.approval_status == ApprovalStatus.REJECTED:
            messages.error(request, "Your registration was not approved. Please contact the library.")
            return self.render_to_response(self.get_context_data(form=form))
        response = super().form_valid(form)
        LoginAttempt.objects.create(
            username=user.username, ip_address=client_ip(self.request), successful=True,
        )
        user.last_login_ip = client_ip(self.request)
        user.save(update_fields=["last_login_ip"])
        log_action(self.request, "login", f"{user.username} signed in", target=user)
        messages.success(
            self.request,
            f"Welcome back, {user.display_name}! You are signed in as "
            f"{user.get_role_display()}.",
        )
        return response

    def form_invalid(self, form):
        username = (self.request.POST.get("username") or "").strip()
        if username:
            LoginAttempt.objects.create(
                username=username, ip_address=client_ip(self.request), successful=False,
            )
        messages.error(self.request, "Invalid credentials. Please try again.")
        return super().form_invalid(form)


def logout_view(request):
    if request.user.is_authenticated:
        log_action(request, "logout", f"{request.user.username} signed out")
        messages.success(request, "You have been signed out securely.")
    logout(request)
    return redirect("accounts:login")


def register(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    if request.method == "POST":
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            student = form.save()
            StudentQRCode.objects.get_or_create(student=student)
            notify(
                student,
                "Registration received",
                "Your CSAP LIBRIX registration was submitted. A librarian or administrator "
                "will review it shortly. You will be notified once it is approved.",
                kind=Notification.Kind.ACCOUNT,
            )
            # Staff are notified by the accounts.new_student_notification signal.
            log_action(request, "student.register",
                       f"Registration submitted for {student.student_id}", target=student,
                       actor=None)
            messages.success(
                request,
                "Registration submitted. Please wait for administrator approval before signing in.",
            )
            return redirect("accounts:login")
    else:
        form = StudentRegistrationForm()
    return render(request, "accounts/register.html", {
        "form": form,
        "courses": Course.objects.filter(is_active=True),
    })


@login_required
def profile(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile was updated.")
            return redirect("accounts:profile")
    else:
        form = ProfileForm(instance=request.user)
    return render(request, "accounts/profile.html", {
        "form": form,
        "attendance_count": request.user.attendance_records.count()
        if request.user.is_student else None,
    })


@staff_required
def student_list(request):
    qs = User.objects.filter(role=Role.STUDENT).select_related("course")
    query = (request.GET.get("q") or "").strip()
    status = request.GET.get("status") or ""
    course_id = request.GET.get("course") or ""
    if query:
        qs = qs.filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query)
            | Q(student_id__icontains=query) | Q(email__icontains=query)
        )
    if status in dict(ApprovalStatus.choices):
        qs = qs.filter(approval_status=status)
    if course_id:
        qs = qs.filter(course_id=course_id)
    return render(request, "accounts/student_list.html", {
        "students": qs,
        "courses": Course.objects.all(),
        "query": query,
        "status": status,
        "course_id": course_id,
        "pending_count": User.objects.filter(
            role=Role.STUDENT, approval_status=ApprovalStatus.PENDING
        ).count(),
        "can_manage": request.user.is_administrator,
    })


@staff_required
def student_detail(request, pk):
    student = get_object_or_404(User.objects.select_related("course"), pk=pk, role=Role.STUDENT)
    return render(request, "accounts/student_detail.html", {
        "student": student,
        "attendance": student.attendance_records.select_related(
            "scanned_by_in", "scanned_by_out")[:25],
        "borrowings": student.borrow_transactions.select_related("book")[:15],
        "reservations": student.reservations.select_related("book")[:10],
        "qr": getattr(student, "qr_code", None),
    })


@admin_required
def student_edit(request, pk):
    student = get_object_or_404(User, pk=pk, role=Role.STUDENT)
    if request.method == "POST":
        form = StudentEditForm(request.POST, instance=student)
        if form.is_valid():
            form.save()
            log_action(request, "student.update", f"Updated {student.student_id}", target=student)
            messages.success(request, f"{student.display_name}'s record was updated.")
            return redirect("accounts:student_detail", pk=student.pk)
    else:
        form = StudentEditForm(instance=student)
    return render(request, "accounts/student_edit.html", {"form": form, "student": student})


@admin_required
def student_approve(request, pk):
    student = get_object_or_404(User, pk=pk, role=Role.STUDENT)
    if request.method == "POST":
        student.approval_status = ApprovalStatus.APPROVED
        student.approved_at = timezone.now()
        student.approved_by = request.user
        student.rejection_reason = ""
        student.is_active = True
        student.save()
        StudentQRCode.objects.get_or_create(student=student)
        notify(student, "Account approved",
               "Your CSAP LIBRIX account has been approved. You can now sign in, view the "
               "catalog, and use your personal QR code for library attendance.",
               kind=Notification.Kind.ACCOUNT)
        log_action(request, "student.approve", f"Approved {student.student_id}", target=student)
        messages.success(request, f"{student.display_name} is now approved.")
    return redirect(request.POST.get("next") or reverse("accounts:student_detail", args=[student.pk]))


@admin_required
def student_reject(request, pk):
    student = get_object_or_404(User, pk=pk, role=Role.STUDENT)
    if request.method == "POST":
        reason = (request.POST.get("reason") or "").strip()
        student.approval_status = ApprovalStatus.REJECTED
        student.rejection_reason = reason[:255]
        student.save(update_fields=["approval_status", "rejection_reason"])
        notify(student, "Registration not approved",
               reason or "Your registration was not approved. Please visit the library office.",
               kind=Notification.Kind.ACCOUNT)
        log_action(request, "student.reject", f"Rejected {student.student_id}: {reason}",
                   target=student)
        messages.warning(request, f"{student.display_name}'s registration was rejected.")
    return redirect("accounts:student_list")


@admin_required
def student_toggle(request, pk):
    student = get_object_or_404(User, pk=pk, role=Role.STUDENT)
    if request.method == "POST":
        student.is_active = not student.is_active
        student.save(update_fields=["is_active"])
        state = "activated" if student.is_active else "deactivated"
        notify(student, f"Account {state}",
               f"Your CSAP LIBRIX account was {state} by the administrator.",
               kind=Notification.Kind.ACCOUNT)
        log_action(request, f"student.{state}", f"{student.student_id} {state}", target=student)
        messages.success(request, f"{student.display_name} was {state}.")
    return redirect(request.POST.get("next") or reverse("accounts:student_detail", args=[student.pk]))


@admin_required
def staff_list(request):
    staff = User.objects.filter(role__in=[Role.LIBRARIAN, Role.ADMIN])
    return render(request, "accounts/staff_list.html", {"staff": staff})


@admin_required
def staff_create(request):
    if request.method == "POST":
        form = StaffCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            log_action(request, "librarian.create", f"Created librarian {user.username}",
                       target=user)
            notify(user, "Welcome to CSAP LIBRIX",
                   "Your librarian account was created. You can now sign in and manage "
                   "circulation, attendance, and reports.",
                   kind=Notification.Kind.ACCOUNT)
            messages.success(request, f"Librarian account {user.username} created.")
            return redirect("accounts:staff_list")
    else:
        form = StaffCreateForm()
    return render(request, "accounts/staff_form.html", {"form": form, "title": "Create librarian account"})


@admin_required
def staff_toggle(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if user == request.user:
            messages.error(request, "You cannot deactivate your own account.")
        elif user.is_administrator:
            messages.error(request, "Administrator accounts cannot be deactivated here.")
        else:
            user.is_active = not user.is_active
            user.save(update_fields=["is_active"])
            log_action(request, "librarian.toggle",
                       f"{user.username} {'activated' if user.is_active else 'deactivated'}",
                       target=user)
            messages.success(request, f"{user.username} was "
                             f"{'activated' if user.is_active else 'deactivated'}.")
    return redirect("accounts:staff_list")
