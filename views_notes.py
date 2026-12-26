from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import F, Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models.models_base import NOTE_LIST_DAYS, NOTE_SOON_DAYS, Notes_attach, Notes_trace, note_is_manager


NOTE_POPUP_DAYS = 7
NOTE_MAX_FILES = 5
NOTE_MAX_MB = 10


@login_required
def notes_file(request, pk):
    item = get_object_or_404(Notes_attach, pk=pk, note__in=Notes_trace.objects.visible_to(request.user))
    # 只有圖片在瀏覽器顯示，其他一律下載
    response = FileResponse(item.file.open('rb'), as_attachment=not item.is_image, filename=item.name)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
def notes_due_soon(request):
    """自己負責的事項，今天起 7 天內到期，最早的排最前。"""
    today = date.today()
    mine = Q(incharge_user=request.user) | Q(owner=request.user, incharge_user__isnull=True)
    notes = Notes_trace.objects.filter(
        mine, used_bool=False,
        trace_date__range=(today, today + timedelta(days=NOTE_POPUP_DAYS)),
    ).order_by('trace_date', 'pk')
    return JsonResponse({'items': [
        {'subject': n.subject_text or '', 'desc': n.desc_text or '',
         'due': n.trace_date.isoformat(), 'days': n.days_left} for n in notes]})


@login_required
def notes_page(request):
    manager = note_is_manager(request.user)
    users = get_user_model().objects.filter(is_active=True).order_by('username') if manager else []
    if request.method == 'POST':
        text = request.POST.get('subject_text', '').strip()[:60]
        repeat = request.POST.get('repeat_text', '')
        assignee = request.user
        if manager and request.POST.get('incharge_user'):
            assignee = get_object_or_404(users, pk=request.POST['incharge_user'])
        files = request.FILES.getlist('files')
        if len(files) > NOTE_MAX_FILES or any(f.size > NOTE_MAX_MB * 1024 * 1024 for f in files):
            messages.error(request, f'最多 {NOTE_MAX_FILES} 個附件，每個不超過 {NOTE_MAX_MB} MB。')
        elif text and repeat in dict(Notes_trace.REPEAT_CHOICES):
            note = Notes_trace(subject_text=text, repeat_text=repeat, owner=request.user, incharge_user=assignee)
            try:
                if request.POST.get('trace_date'):
                    note.trace_date = date.fromisoformat(request.POST['trace_date'])
                note.save()
                for f in files:
                    Notes_attach.objects.create(note=note, file=f, name=f.name[-200:])
            except ValueError:
                messages.error(request, '日期格式不正確。')
        return redirect('pkiapp:notes_page')
    show_overdue = request.GET.get('overdue') == '1'
    mine = Notes_trace.objects.visible_to(request.user)
    overdue_count = mine.filter(used_bool=False, trace_date__lt=date.today()).count()
    notes = (mine.active(include_overdue=show_overdue)
             .select_related('owner', 'incharge_user').prefetch_related('attachments').order_by(F('trace_date').asc(nulls_first=True)))
    for n in notes:
        left = n.days_left
        n.css = '' if left is None or left > NOTE_SOON_DAYS else ('table-danger' if left < 0 else 'table-warning')
    return render(request, 'notes_page.html', {
        'notes': notes, 'users': users, 'manager': manager, 'repeats': Notes_trace.REPEAT_CHOICES,
        'list_days': NOTE_LIST_DAYS,
        'show_overdue': show_overdue, 'overdue_count': overdue_count})


@login_required
@require_POST
def notes_action(request, pk, action):
    note = get_object_or_404(Notes_trace.objects.visible_to(request.user), pk=pk, used_bool=False)
    if action == 'day':
        note.postpone(1)
    elif action == 'week':
        note.postpone(7)
    elif action == 'close':
        note.close()
    elif action == 'date':
        try:
            note.trace_date = date.fromisoformat(request.POST.get('trace_date', ''))
            note.save(update_fields=['trace_date'])
        except ValueError:
            messages.error(request, '日期格式不正確。')
    if note.days_left is not None and note.days_left > NOTE_LIST_DAYS:
        messages.info(request, f'到期日超過 {NOTE_LIST_DAYS} 天，暫時不在列表顯示。')
    url = reverse('pkiapp:notes_page')
    return redirect(url + '?overdue=1' if request.GET.get('overdue') == '1' else url)
