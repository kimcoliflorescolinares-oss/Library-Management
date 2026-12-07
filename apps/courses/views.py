from django.contrib import messages
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import admin_required, staff_required
from apps.audit.services import log_action

from .forms import CourseForm
from .models import Course


@staff_required
def course_list(request):
    courses = Course.objects.annotate(student_count=Count("students"))
    can_manage = request.user.is_administrator
    return render(request, "courses/course_list.html", {
        "courses": courses, "can_manage": can_manage,
    })


@admin_required
def course_create(request):
    if request.method == "POST":
        form = CourseForm(request.POST)
        if form.is_valid():
            course = form.save()
            log_action(request, "course.create", f"Created course {course.name}", target=course)
            messages.success(request, f"Course '{course.name}' was created.")
            return redirect("courses:course_list")
    else:
        form = CourseForm()
    return render(request, "courses/course_form.html", {"form": form, "title": "Add course"})


@admin_required
def course_edit(request, pk):
    course = get_object_or_404(Course, pk=pk)
    if request.method == "POST":
        form = CourseForm(request.POST, instance=course)
        if form.is_valid():
            form.save()
            log_action(request, "course.update", f"Updated course {course.name}", target=course)
            messages.success(request, "Course updated.")
            return redirect("courses:course_list")
    else:
        form = CourseForm(instance=course)
    return render(request, "courses/course_form.html", {"form": form, "title": "Edit course"})


@admin_required
def course_toggle(request, pk):
    course = get_object_or_404(Course, pk=pk)
    if request.method == "POST":
        course.is_active = not course.is_active
        course.save(update_fields=["is_active"])
        log_action(request, "course.toggle",
                   f"{course.name} {'activated' if course.is_active else 'deactivated'}",
                   target=course)
        messages.success(request, f"{course.name} was "
                         f"{'activated' if course.is_active else 'deactivated'}.")
    return redirect("courses:course_list")
