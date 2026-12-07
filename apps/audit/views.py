from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from apps.accounts.permissions import admin_required

from .models import AuditLog


@admin_required
def audit_list(request):
    qs = AuditLog.objects.select_related("actor")
    query = (request.GET.get("q") or "").strip()
    action = request.GET.get("action") or ""
    if query:
        qs = qs.filter(
            Q(action__icontains=query) | Q(description__icontains=query)
            | Q(actor__username__icontains=query)
            | Q(actor__first_name__icontains=query)
            | Q(actor__last_name__icontains=query)
        )
    if action:
        qs = qs.filter(action__startswith=action)
    paginator = Paginator(qs, 50)
    page = paginator.get_page(request.GET.get("page"))
    actions = (AuditLog.objects.order_by("action")
               .values_list("action", flat=True).distinct())
    return render(request, "audit/audit_list.html", {
        "page_obj": page, "logs": page.object_list, "query": query,
        "action": action, "actions": actions,
    })
