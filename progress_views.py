# progress_views.py

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.http import JsonResponse

from .models import TaskProgress,TaskLog

def task_monitor_log(request, task_id):

    logs = TaskLog.objects.filter(
        task_id=task_id
    ).values(
        "created_at",
        "level",
        "message"
    ).order_by("-created_at")

    return JsonResponse(
        list(logs),
        safe=False
    )

@staff_member_required
def task_monitor(request):
    return render(request, "admin/task_monitor.html")


@staff_member_required
def task_monitor_data(request):

    qs = (
        TaskProgress.objects.select_related("user")
    )

    if not request.user.is_superuser:
        qs = qs.filter(user=request.user)

    qs = qs.order_by("-started_at")[:10]

    data = []

    for t in qs:

        data.append({
            "id": t.id,
            "task": t.task,
            "module": t.module,
            "user": t.user.username if t.user else "",
            "status": t.status,
            "current": t.current,
            "total": t.total,
            "percent": float(t.percent),
            "message": t.message,
            "started_at": t.started_at.strftime("%Y-%m-%d %H:%M:%S"),
            "finished_at": (
                ""
                if t.finished_at is None
                else t.finished_at.strftime("%Y-%m-%d %H:%M:%S")
            ),
        })

    return JsonResponse(data, safe=False)