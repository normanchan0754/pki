"""每日異常總表。沿用各報表原有查詢，讓數字和原頁面一致。"""
import json
from datetime import date, timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import AnonymousUser
from django.db.models import Max, Sum
from django.http import QueryDict
from django.shortcuts import redirect, render
from django.test import RequestFactory
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from . import views, views_lean
from .models import DialyFob, Factory, Layout, Plan_erp, TaskProgress
from .services.task.service import TaskService

CMD = 'EXCEPTION_BOARD'


def pki_factories():
    """大廠 PKI 的分廠，定義同工單頁面"""
    names = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))
    if not names:  # 不要讓空清單顯示成「0 異常」
        raise ValueError("Factory 沒有 belong_text='PKI' 的資料")
    return names


def _call(view, request, params):
    """在伺服器內呼叫現有的 JSON 介面"""
    inner = RequestFactory().get('/', params)
    inner.user = request.user if request else AnonymousUser()
    return json.loads(view(inner).content)


def missing_bal(request):
    last = DialyFob.objects.get_lastday()
    qs = (DialyFob.objects
          .filter(hour_int__gt=0, prod_date=last, fty_text__in=pki_factories())
          .values('fty_text', 'group_text')
          .annotate(style=Max('style_text'), hrs=Max('hour_int'), qty=Sum('qty_int'))
          .order_by('fty_text', 'group_text'))
    rows = []
    for r in qs:
        layouts = Layout.objects.filter(
            status__iexact='Released',
            version=str(r['group_text']).strip(),
            style_no=str(r['style']).strip())
        if not any(views_lean.calc_layout_list_summary(x)['balance_rate'] for x in layouts):
            rows.append([r['fty_text'], r['group_text'], r['style'], r['hrs'], r['qty'], None, last])
    return rows


def low_efficiency(request):
    """最新生產日正在 D4–D9 且效率未達標的款號"""
    from ai_production.production_analysis import build_active_learning_matrix
    pki = {x.upper() for x in pki_factories()}
    last = str(DialyFob.objects.get_lastday())[:10]
    params = QueryDict(mutable=True)
    params.update({'start_date': last, 'end_date': last})
    rows = []
    for r in build_active_learning_matrix(params)['rows']:
        day = r['LEARNING_DAY']
        if r['FACTORY'] not in pki or not 4 <= day <= 9:
            continue
        days = [r['DAYS'].get(f'D{n:02d}', {}).get('EFFICIENCY') for n in range(1, 10)]
        target = 30 if day <= 6 else 40
        if days[day - 1] is not None and days[day - 1] < target:
            rows.append([r['FACTORY'], r['GROUP'], r['FACTORY_STYLE'], f'D{day}', r['QTY'],
                         r['STYLE_IE'], r['LABOR_HOURS'], r['EFFICIENCY'], *days])
    return rows


def late_work_orders(request):
    pki = set(pki_factories())
    limit = str(date.today() - timedelta(days=7))
    since = str(date.today() - timedelta(days=30))
    data = _call(views.get_work_order_data, request,
                 {'create_start': since, 'planstart_date': ''})  # 介面已排除生產結案
    keys = ['ftyname_text', 'work_order_no', 'group_text', 'style_text', 'material_date',
            'Fstatus', 'Astatus', 'min_planstart', 'max_planend', 'sum_orderqty',
            'sum_qcqty', 'sum_goodqty', 'current_status']
    return [[r[k] for k in keys] for r in data
            if r['ftyname_text'] in pki and r['max_planend'] and r['max_planend'] < limit]


def plan_delay(request):
    last = DialyFob.objects.get_lastday()
    mon = last.strftime('%Y%m')
    rows = []
    for fac in pki_factories():
        plan, today_plan, done, today_done = {}, {}, {}, {}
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
                  .values('group_text', 'style_text', 'prod_date')
                  .annotate(q=Sum('qty_int'))):
            key = (r['group_text'], views.style2cstyle(r['style_text']))
            done[key] = done.get(key, 0) + (r['q'] or 0)
            if str(r['prod_date'])[:10] == str(last)[:10]:
                today_done[key] = today_done.get(key, 0) + (r['q'] or 0)
        for key, mt in today_plan.items():
            diff = done.get(key, 0) - plan[key]  # 同原報表：負數 = 落後
            if mt > 0 and -diff / mt > 3:
                rows.append([fac, key[0], key[1], today_done.get(key, 0), plan[key],
                             done.get(key, 0), diff, mt, round(-diff / mt, 1)])
    return sorted(rows, key=lambda x: -x[-1])


def ogac_open(request):
    data = _call(views.get_backto_ogac_data, request, {})  # 預設只回傳未結案
    keys = ['ftyname_text', 'style_text', 'cpo_text', 'pono_text', 'poitem_text', 'poqty_int',
            'PLANQTY', 'QC', 'pocrd_date', 'cpocrd_date', 'max_planend', 'group_text',
            'proctype_text', 'closed_status']
    return [[r[k] for k in keys] for r in data
            if r['QC'] > 0 and r['closed_status'] != 'CLOSED']


def no_chuyen_ie(request):
    mon = date.today().strftime('%Y%m')
    data = _call(views_lean.get_planie_data, request, {'planmon_text': mon})
    keys = ['GROUPS', 'season_text', 'ftystyle_text', 'QTY', 'IE', 'ALL',
            'MDB', 'MH', 'MT', 'BD', 'TR', 'BL']
    return [[r.get(k) for k in keys] for r in data if not r['IE']]


# 新增異常：寫一個 func(request) 回傳 list，再在這裡加一筆
# (分類, 標題, 函式, 欄位名稱, (網址名稱, 參數))
REPORTS = [
    ('生產效率', 'D4–D6 < 30%、D7–D9 < 40%', low_efficiency,
     ['FACTORY', 'GROUP', 'STYLE', '今天第幾天', 'QTY', 'IE', 'LABOR HRS', 'EFF%']
     + [f'D{n:02d}%' for n in range(1, 10)], ('ai_production:production_analysis', [])),
    ('進度交期', '小排程 DELAY / MT > 3', plan_delay,
     ['FAC', 'GROUP', 'STYLE', '當日產量', 'PLANQTY', 'QTY', 'DELAY', 'MT', 'DELAY/MT'],
     ('pkiapp:check_planprog', ['A', 'A'])),
    ('進度交期', '工單 END < 今天 - 7 且未結案', late_work_orders,
     ['FAC', 'WD', 'GROUP', 'STYLE', 'Material', 'F', 'A', 'START', 'END', 'PC', 'QC', 'KHO', 'STATUS'],
     ('pkiapp:work_order_list', [])),
    ('進度交期', 'BT OGAC：QC QTY > 0 且未結案', ogac_open,
     ['FAC', 'STYLE', 'CPO', 'PO', 'ITEM', 'QTY', 'PLAN QTY', 'QC QTY', 'CRD', 'OGAC',
      'PLAN DATE', 'GROUP', 'PROC', 'STATUS'], ('pkiapp:backto_ogac_view', [])),
    ('資料缺漏', '欠 BAL%（無 Released Layout）', missing_bal,
     ['FAC', 'GROUP', 'STY', 'HRS', 'QTY', 'BAL', '生產日'], ('pkiapp:cmt', ['A', 10])),
    ('資料缺漏', '當月款號沒有 Chuyen IE', no_chuyen_ie,
     ['GROUPS', 'SEASON', 'STYLE', 'QTY', 'Chuyen', 'ALL', 'MDB', 'DOSO lon', 'DOSO nho',
      'Bonding', 'KHO', 'BL'], ('pkiapp:planie_list', [])),
]


def _section(category, title, func, headers, url):
    base = {'category': category, 'title': title, 'headers': headers, 'url': url}
    try:
        rows = [['' if c is None else c if isinstance(c, (int, float)) else str(c) for c in r]
                for r in func(None)]
        return {**base, 'rows': rows, 'error': ''}
    except Exception as e:  # 單一來源失敗不影響其他項目
        return {**base, 'rows': [], 'error': f'{type(e).__name__}: {e}'}


def build_sections(progress=None):
    """逐項計算（由 worker 執行）"""
    sections = []
    for i, spec in enumerate(REPORTS, 1):
        if progress:
            progress.set_message(f'{i}/{len(REPORTS)} {spec[1]}')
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
    sections = latest.data.get('sections', []) if latest else []
    for section in sections:  # 在網站端產生連結，worker 不需要網址設定
        try:
            name, args = section['url']
            section['url'] = reverse(name, args=args)
        except (NoReverseMatch, ValueError):
            section['url'] = ''
    return render(request, 'exception_board.html', {
        'sections': sections,
        'latest': latest, 'running': running, 'failed': failed,
    })
