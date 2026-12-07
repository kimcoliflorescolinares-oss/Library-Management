from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Role, User
from apps.accounts.permissions import any_role_required, staff_required
from apps.audit.services import log_action

from .forms import AnnouncementForm
from .models import Announcement, Notification


@any_role_required
def notification_list(request):
    qs = Notification.objects.filter(recipient=request.user)
    kind = request.GET.get("kind") or ""
    if kind in dict(Notification.Kind.choices):
        qs = qs.filter(kind=kind)
    return render(request, "notifications/list.html", {
        "notifications": qs[:200],
        "kind": kind,
        "kinds": Notification.Kind.choices,
        "unread": qs.filter(is_read=False).count(),
    })


@any_role_required
@require_POST
def mark_read(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notification.is_read = True
    notification.save(update_fields=["is_read"])
    if notification.link:
        return redirect(notification.link)
    return redirect("notifications:list")


@any_role_required
@require_POST
def mark_all_read(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect("notifications:list")


@staff_required
def announcement_list(request):
    announcements = Announcement.objects.select_related("created_by")
    return render(request, "notifications/announcements.html", {
        "announcements": announcements,
        "form": AnnouncementForm(),
    })


@staff_required
def announcement_create(request):
    if request.method == "POST":
        form = AnnouncementForm(request.POST)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.created_by = request.user
            announcement.save()
            recipients = User.objects.filter(is_active=True)
            if announcement.audience == Announcement.Audience.STUDENTS:
                recipients = recipients.filter(role=Role.STUDENT)
            elif announcement.audience == Announcement.Audience.STAFF:
                recipients = recipients.filter(role__in=[Role.ADMIN, Role.LIBRARIAN])
            Notification.objects.bulk_create([
                Notification(
                    recipient=user, title=announcement.title,
                    message=announcement.message,
                    kind=Notification.Kind.ANNOUNCEMENT,
                    link="/notifications/announcements/",
                )
                for user in recipients
            ])
            log_action(request, "announcement.create",
                       f"Published announcement '{announcement.title}'",
                       target=announcement)
            messages.success(request, "Announcement published and notifications sent.")
            return redirect("notifications:announcement_list")
        messages.error(request, "Please correct the announcement form.")
    return render(request, "notifications/announcements.html", {
        "announcements": Announcement.objects.all(),
        "form": form,
    })


@staff_required
def announcement_toggle(request, pk):
    announcement = get_object_or_404(Announcement, pk=pk)
    if request.method == "POST":
        announcement.is_active = not announcement.is_active
        announcement.save(update_fields=["is_active"])
        log_action(request, "announcement.toggle", announcement.title, target=announcement)
        messages.success(request, "Announcement updated.")
    return redirect("notifications:announcement_list")
