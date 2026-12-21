"""每日異常總表。沿用各報表原有查詢，讓數字和原頁面一致。"""
import json
from datetime import date, timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import AnonymousUser
from django.db.models import Max, Sum
from django.http import QueryDict
from django.shortcuts import redirect, render
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from . import views, views_lean
from .models import DialyFob, Layout, Plan_erp, TaskProgress
from .services.task.service import TaskService

CMD = 'EXCEPTION_BOARD'
FACS = ['A', 'B', 'C']
PLAN_CMD = 'EXCEPTION_BOARD'
FACS = ['A', 'B', 'C', 'LNN_A']


def _call(view, request, params):
    """在伺服器內呼叫現有的 JSON 介面"""
    inner = RequestFactory().get('/', params)
    inner.user = request.user if request else AnonymousUser()
    return json.loads(view(inner).content)


def missing_bal(request):
    last = DialyFob.objects.get_lastday()
    qs = (DialyFob.objects
          .filter(hour_int__gt=0, prod_date=last, fty_text__in=FACS)
          .values('fty_text', 'group_text')
          .annotate(style=Max('style_text'))
          .order_by('fty_text', 'group_text'))
    rows = []
    for r in qs:
        layouts = Layout.objects.filter(
            status__iexact='Released',
            version=str(r['group_text']).strip(),
            style_no=str(r['style']).strip())
        if not any(views_lean.calc_layout_list_summary(x)['balance_rate'] for x in layouts):
            rows.append([r['fty_text'], r['group_text'], r['style'], last])
    return rows


def low_efficiency(request):
    """最新生產日正在 D4–D9 且效率未達標的款號"""
    from ai_production.production_analysis import build_active_learning_matrix
    last = str(DialyFob.objects.get_lastday())[:10]
    params = QueryDict(mutable=True)
    params.update({'start_date': last, 'end_date': last})
    rows = []
    for r in build_active_learning_matrix(params)['rows']:
        day = r['LEARNING_DAY']
        if not 4 <= day <= 9:
            continue
        target = 30 if day <= 6 else 40
        eff = r['DAYS'].get(f'D{day:02d}', {}).get('EFFICIENCY')
        if eff is not None and eff < target:
            rows.append([r['FACTORY'], r['GROUP'], r['FACTORY_STYLE'], f'D{day}', f'{eff}%', f'{target}%'])
    return rows


def late_work_orders(request):
    limit = str(date.today() + timedelta(days=7))
    since = str(date.today() - timedelta(days=365))
    data = _call(views.get_work_order_data, request,
                 {'create_start': since, 'planstart_date': ''})  # 介面已排除生產結案
    return [[r['ftyname_text'], r['group_text'], r['work_order_no'], r['style_text'], r['max_planend']]
            for r in data if r['max_planend'] > limit]


def plan_delay(request):
    last = DialyFob.objects.get_lastday()
    mon = last.strftime('%Y%m')
    rows = []
    for fac in PLAN_FACS:
        plan, today_plan, done = {}, {}, {}
        for r in (Plan_erp.objects
                  .filter(ftyarea_text='PKI', planmon_text=mon, ftytext_text=fac, plandate_date__lte=last)
                  .values('group_text', 'style_text', 'plandate_date')
                  .annotate(q=Sum('planqty_int'))):
            key = (r['group_text'], views.style2cstyle(r['style_text']))
            plan[key] = plan.get(key, 0) + (r['q'] or 0)
            if r['plandate_date'] == last:
                today_plan[key] = today_plan.get(key, 0) + (r['q'] or 0)
        for r in (DialyFob.objects
                  .filter(pmon_str=mon, fty_text=fac, prod_date__lte=last)
                  .values('group_text', 'style_text')
                  .annotate(q=Sum('qty_int'))):
            key = (r['group_text'], views.style2cstyle(r['style_text']))
            done[key] = done.get(key, 0) + (r['q'] or 0)
        for key, mt in today_plan.items():
            delay = plan[key] - done.get(key, 0)  # 正數 = 落後
            if mt > 0 and delay / mt > 3:
                rows.append([fac, key[0], key[1], delay, mt, round(delay / mt, 1)])
    return sorted(rows, key=lambda x: -x[5])


def ogac_open(request):
    data = _call(views.get_backto_ogac_data, request, {})  # 預設只回傳未結案
    return [[r['ftyname_text'], r['pono_text'], r['poitem_text'], r['style_text'], r['cpocrd_date'], r['QC']]
            for r in data if r['QC'] > 0 and r['closed_status'] != 'CLOSED']


def no_chuyen_ie(request):
    mon = date.today().strftime('%Y%m')
    data = _call(views_lean.get_planie_data, request, {'planmon_text': mon})
    return [[r['ftyname_text'], r['GROUPS'], r['season_text'], r['ftystyle_text'], r['QTY']]
            for r in data if not r['IE']]


def _section(title, func, headers, url):
    try:
        rows = [[c if isinstance(c, (int, float)) else str(c) for c in r] for r in func(None)]
        return {'title': title, 'headers': headers, 'rows': rows, 'url': url, 'error': ''}
    except Exception as e:  # 單一來源失敗不影響其他項目
        return {'title': title, 'headers': headers, 'rows': [], 'url': url, 'error': f'{type(e).__name__}: {e}'}


def build_sections(progress=None):
    """逐項計算（由 worker 執行）"""
    specs = [
        ('欠 BAL%（無 Released Layout）', missing_bal,
                 ['廠', '生產線', '款號', '生產日'], reverse('pkiapp:cmt', args=['A', 10])),
        ('D4–D6 < 30%、D7–D9 < 40%', low_efficiency,
                 ['廠', '生產線', '款號', '第幾天', '效率', '標準'],
                 reverse('ai_production:production_analysis')),
        ('工單 END 超過今天 + 7 天且未結案', late_work_orders,
                 ['廠', '生產線', '工單', '款號', 'END'], reverse('pkiapp:work_order_list')),
        ('小排程 DELAY / MT > 3', plan_delay,
                 ['廠', '生產線', '款號', '落後數量', 'MT', '倍數'],
                 reverse('pkiapp:check_planprog', args=['A', 'A'])),
        ('BT OGAC：QC QTY > 0 且未結案', ogac_open,
                 ['廠', 'PO', 'Item', '款號', 'CRD', 'QC QTY'], reverse('pkiapp:backto_ogac_view')),
        ('當月款號沒有 Chuyen IE', no_chuyen_ie,
                 ['廠', '生產線', '季節', '款號', 'QTY'], reverse('pkiapp:planie_list')),
    ]
    sections = []
    for i, spec in enumerate(specs, 1):
        if progress:
            progress.set_message(f'{i}/{len(specs)} {spec[0]}')
        sections.append(_section(*spec))
    return sections


@staff_member_required
def exception_board(request):
    tasks = TaskProgress.objects.filter(cmd=CMD)
    recent = timezone.now() - timedelta(hours=1)
    running = tasks.filter(status__in=['PENDING', 'RUNNING'], started_at__gte=recent).first()

    if request.method == 'POST':
        if not running:  # 避免重複派任務
            TaskService.create(cmd=CMD, task='每日異常總表', module='EXCEPTION', user=request.user)
        return redirect(request.path)

    latest = tasks.filter(status='SUCCESS').order_by('-finished_at').first()
    failed = tasks.filter(status='FAILED').order_by('-finished_at').first()
    if failed and latest and failed.finished_at < latest.finished_at:
        failed = None
    return render(request, 'exception_board.html', {
        'sections': latest.data.get('sections', []) if latest else [],
        'latest': latest, 'running': running, 'failed': failed,
    })
