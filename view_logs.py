from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from .models.models_common import *

@login_required
def common_get_logs(request):
    logs = Log_user.objects.filter(user=request.user,showed_bool=False).order_by('-logdate_date')[:50]
    Log_user.objects.filter(user=request.user,showed_bool=False).update(showed_bool=True,)
    data = [{'level': log.level, 'message': log.message, 'date': str(log.logdate_date)} for log in logs]
    return JsonResponse({'logs': data})

def common_get_logs(request):

    session_key = request.GET.get('session_key')
    task_id = request.GET.get('task_id')

    if session_key:
        logs = Log.objects.filter(session_key=session_key).order_by('-timestamp')[:50]
    elif task_id:
        logs = Log.objects.filter(task_id=task_id).order_by('-timestamp')[:50]
    else:
        return JsonResponse({'error': '需要提供 session_key 或 task_id'}, status=400)

    logs = Log_user.objects.filter(user=request.user, showed_bool=False).order_by('-logdate_date')[:50]
    Log_user.objects.filter(user=request.user, showed_bool=False).update(showed_bool=True, )
    data = [{'level': log.level, 'message': log.message, 'date': str(log.logdate_date)} for log in logs]
    return JsonResponse({'logs': data})

