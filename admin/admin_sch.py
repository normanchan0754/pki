from django.contrib import admin
from django.contrib.admin.widgets import FilteredSelectMultiple
from ..models.models_sch import *
from ..models.models_pki01 import *
from ..models.models_base import Material_set, Style_fty_ERP
from django.forms import widgets
from django.db.models import Subquery
from django.contrib.auth.models import User, Group
from import_export.admin import ImportExportModelAdmin, ExportMixin
from django import forms
from datetime import datetime
from django.forms import TextInput, Textarea
from django.db import models
from django.db.models import Q, Min, Avg, OuterRef, Subquery, Sum, Max
from django.contrib.admin.models import LogEntry
from django.contrib.admin import SimpleListFilter
from django.urls import resolve, path
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
def get_myfields_withcolor(mygroup, typestr, colbool):  # p for plan , c for close 3.both plan,close
    schcodelist = sch_group.objects.filter(schgroup_text=mygroup)
    list = []
    for gr in schcodelist:
        list.append(gr.schfield_text)
    if len(list) > 0:
        list = list[0].split(',')

    f = []
    # print('list', list)
    for col in list:
        for e in typestr:
            if e == 'p':
                f.append(col + '_plan_date')
            elif (e == 'c') & (mygroup != 'SCH0'):
                f.append(col + '_close_date')
        if colbool:
            f.append(col + '_col')  # (col+'_col').short_description = '状态'
    # print(f)
    return tuple(f)
def get_viewfields(mygroup):  # p for plan , c for close 3.both plan,close
    schcodelist = sch_group.objects.filter(schgroup_text=mygroup)
    list = []
    for gr in schcodelist:
        list.append(gr.viewfield_text)
    if len(list) > 0:
        list = list[0].split(',')

    f = []

    for col in list:
        f.append(col + '_plan_date')
    print(f)
    return tuple(f)
class proscheduleAdmin(ExportMixin, admin.ModelAdmin):
    # def get_form(self, request, obj=None, **kwargs):
    #     return formadmin.action(description='Mark selected stories as published')
    # date_hierarchy = 'plandate_date'
    # empty_value_display = '-empty-'
    # save_on_top=True
    # search_fields = ('group_text','style_text')
    # ordering = ('group_text')
    # list_filter = ('end_bool',)
    #
    # exclude = ['plangroupno_text']
    list_per_page = 30
    search_fields = ['plangroupno_text', ]
    actions = ['make_close']
    formfield_overrides = {models.CharField: {'widget': TextInput(attrs={'size': '5'})}, }
    list_filter = ['ftytext_text', 'group_text']
    @admin.action(description='close plan', permissions=['delete'])
    def make_close(modeladmin, request, queryset):
        # 必須選擇至少一筆，才能操作
        queryset.update(end_bool=True)
    @admin.action(description='update qty', permissions=['delete'])
    def update_qty(modeladmin, request, queryset):
        queryset.update(planqty_int=Subquery(
            Plan_erp.objects.filter(plangroupno_text=OuterRef('plangroupno_text')).values(
                'plangroupno_text', ).annotate(QTY=Sum("planqty_int")).values('QTY')[:1]))
    def get_queryset(self, request):
        # print('hhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhget_queryset')
        mygroup = []
        for g in request.user.groups.all():
            mygroup.append(g.name)
        if len(mygroup) > 0:
            myfields = mygroup[0]

        self.fields = (('end_bool', 'group_text', 'style_text', 'plangroupno_text', 'plandate_date',
                        'planqty_int',),) + get_myfields_withcolor(myfields, 'pc', False)
        self.readonly_fields = ('end_bool', 'group_text', 'style_text', 'plangroupno_text', 'plandate_date',
                                'planqty_int',) + get_myfields_withcolor(myfields, 'p', False)
        self.list_display = ('group_text', 'style_text', 'plangroupno_text', 'plandate_date',
                             'planqty_int',) + get_myfields_withcolor(myfields, 'pc', True) + get_viewfields(myfields)
        self.list_editable = get_myfields_withcolor(myfields, 'c', False)

        # qs = super().get_queryset(request)
        qs = super(proscheduleAdmin, self).get_queryset(request)
        self.request = request
        if request.user.is_superuser:
            # self.filter_vertical=True
            self.list_filter = ('end_bool', 'ftytext_text', 'group_text')
            self.readonly_fields = ('STYLE')
            return qs
        return proschedule.objects.filter(f1_close_date__isnull=True, f2_close_date__isnull=True,
                                          end_bool=False)  # def change_view(self, request, object_id, form_url='', extra_context=None):  #     # self.readonly_fields = list(self.readonly_fields)  #     extra_context = extra_context or {}  #     print('changeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee')  #     return super().change_view(  #         request, object_id, form_url, extra_context=extra_context,  #     )
class stylescheduleAdmin(admin.ModelAdmin):
    formfield_overrides = {  # models.IntegerField: {'widget': widgets.NumberInput(attrs={"style": "width:50em;", })},
        # models.CharField: {'widget': widgets.TextInput(attrs={"style": "width:50%;", "placeholder": "请输入内容"})},
        models.DateField: {'widget': widgets.TextInput(attrs={"style": "width:50%;", "placeholder": "请输入内容"})}, }

    # fields = ['__all__']
    # list_display = (
    #     'schcode_text', 'schremark_text', 'f1_int', 'f2_int', 'f3_int', 'f4_int', 'f5_int', 'f6_int', 'f7_int',
    #     'f8_int',
    #     'f9_int', 'f10_int', 'f11_int',)
    # list_editable = (
    #     'f1_int', 'f2_int', 'f3_int', 'f4_int', 'f5_int', 'f6_int', 'f7_int', 'f8_int', 'f9_int', 'f10_int', 'f11_int',)
    list_display = ('schcode_text', 'schremark_text', 'f1_int', 'f2_int', 'f3_int', 'f4_int', 'f5_int',)
    list_editable = ('f1_int', 'f2_int', 'f3_int', 'f4_int', 'f5_int',)
    list_display_links = ('schcode_text', 'schremark_text',)  # ordering = ('group_text')
class sch_groupAdmin(admin.ModelAdmin):
    list_display = ('schgroup_text', 'schfield_text', 'viewfield_text')
class KANBANAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = ('id', 'name')
class buyprojectdetailTabularInline(admin.TabularInline):  # StackInLine
    model = buyprojectdetail  # 要关联的模型
    extra = 3  # 附加编辑的数量

    # readonly_fields = [field.name for field in buyprojectdetail._meta.get_fields()]
    # list_editable = (
    #     'group_text', )
    # list_display_links = ('style_text','group_text' )
    # readonly_fields = ('group_text',)
    # list_display = ('style_text','group_text')
    formfield_overrides = {models.CharField: {'widget': TextInput(attrs={'size': '2'})},
                           # models.DateField: {'widget': TextInput(attrs={'size': '8'})},
                           models.TextField: {'widget': Textarea(attrs={'rows': 4, 'cols': 40})}, }

    fields = ["ftytext_text", 'style_text']
class buyprojectdetailAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    change_list_template = 'admin/pki/buyprojectdetail/change_list.html'
    import_export_change_list_template = None
    fields = ('used_bool', 'buyproject', 'customer_text', 'buy_text', 'season_text', 'ftytext_text', 'group_text',
              'style_text', 'col_text', 'poqty_int', 'crd_date', 'request_date', 'prod_date','CO_text','technician_text')
    list_display = ('used_bool', 'buyproject', 'customer_text', 'buy_text', 'season_text', 'ftytext_text', 'group_text',
                    'style_text', 'col_text', 'poqty_int', 'crd_date', 'request_date', 'prod_date','CO_text','technician_text')
    list_display_links = ('style_text',)
    list_editable = ('used_bool',)
    list_filter = ('used_bool', 'buy_text','prod_date','ftytext_text',  'buyproject')
    date_hierarchy = ('prod_date')
    actions = ['update_data']

    def get_urls(self):
        custom_urls = [
            path(
                'new-buy/',
                self.admin_site.admin_view(self.new_buy_view),
                name=f'{self.model._meta.app_label}_{self.model._meta.model_name}_new_buy',
            ),
        ]
        return custom_urls + super().get_urls()

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['can_new_buy'] = self.has_change_permission(request)
        extra_context['new_buyprojects'] = buyproject.objects.all().order_by(
            'catolog_text', 'proname_text', 'pk'
        )
        route_name = (
            f'{self.admin_site.name}:'
            f'{self.model._meta.app_label}_{self.model._meta.model_name}_new_buy'
        )
        extra_context['new_buy_url'] = reverse(route_name)
        return super().changelist_view(request, extra_context=extra_context)

    def new_buy_view(self, request):
        if not self.has_change_permission(request):
            self.message_user(request, '沒有新增 BUY 的權限。', level='ERROR')
            return redirect(reverse(
                f'{self.admin_site.name}:{self.model._meta.app_label}_'
                f'{self.model._meta.model_name}_changelist'
            ))

        changelist_url = reverse(
            f'{self.admin_site.name}:{self.model._meta.app_label}_'
            f'{self.model._meta.model_name}_changelist'
        )
        if request.method != 'POST':
            return redirect(changelist_url)

        add_method = request.POST.get('add_method', '').strip()
        buyproject_id = request.POST.get('buyproject_id', '').strip()
        try:
            selected_buyproject = buyproject.objects.get(pk=buyproject_id)
        except (buyproject.DoesNotExist, ValueError, TypeError):
            self.message_user(request, '請選擇有效的 BUYPROJECT。', level='ERROR')
            return redirect(changelist_url)

        if selected_buyproject.catolog_text == 'LEAN':
            add_method = 'production_month'

        if add_method == 'buy':
            buy_value = request.POST.get('buy_value', '').strip()
            if not buy_value:
                self.message_user(request, '請輸入 BUY。', level='ERROR')
            else:
                self.new_buy(request, buy_value, selected_buyproject)
        elif add_method == 'production_month':
            month_value = request.POST.get('production_month_value', '').strip()
            if not month_value:
                self.message_user(request, '請輸入生產月。', level='ERROR')
            elif selected_buyproject.catolog_text == 'LEAN':
                return self._create_lean_month_data(
                    request,
                    selected_buyproject,
                    month_value,
                    request.POST.get('month_action', '').strip(),
                )
            else:
                self.message_user(
                    request,
                    f'生產月 [{month_value}] 新增方式待定；目前沒有新增任何資料。',
                    level='INFO',
                )
        else:
            self.message_user(request, '請選擇有效的新增方式。', level='ERROR')

        next_url = request.POST.get('next', '')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect(changelist_url)

    def _create_lean_month_data(self, request, selected_buyproject, month_value, month_action=''):
        changelist_url = reverse(
            f'{self.admin_site.name}:{self.model._meta.app_label}_'
            f'{self.model._meta.model_name}_changelist'
        )
        next_url = request.POST.get('next', '')
        if not (next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )):
            next_url = changelist_url

        try:
            month_start = datetime.strptime(month_value, '%Y-%m').date().replace(day=1)
        except ValueError:
            self.message_user(request, '生產月格式無效，請選擇年月。', level='ERROR')
            return redirect(next_url)

        if month_start.month == 12:
            next_month_start = month_start.replace(year=month_start.year + 1, month=1)
        else:
            next_month_start = month_start.replace(month=month_start.month + 1)

        month_rows = buyprojectdetail.objects.filter(
            buyproject=selected_buyproject,
            prod_date__gte=month_start,
            prod_date__lt=next_month_start,
        )
        existing_count = month_rows.count()

        if existing_count and month_action not in {'overwrite', 'update'}:
            context = self.admin_site.each_context(request)
            context.update({
                'title': 'LEAN 生產月資料處理',
                'opts': self.model._meta,
                'project': selected_buyproject,
                'month': month_value,
                'existing_count': existing_count,
                'new_buy_url': reverse(
                    f'{self.admin_site.name}:{self.model._meta.app_label}_'
                    f'{self.model._meta.model_name}_new_buy'
                ),
                'next_url': next_url,
            })
            return render(request, 'admin/pki/buyprojectdetail/lean_month_confirm.html', context)

        if month_action not in {'', 'overwrite', 'update'}:
            self.message_user(request, '無效的生產月處理方式。', level='ERROR')
            return redirect(next_url)

        current_plan_rows = (
            Plan_erp.objects.filter(
                plandate_date__gte=month_start,
                plandate_date__lt=next_month_start,
                ftyarea_text='PKI',
            ).exclude(mpo_text__endswith='S')
            .exclude(group_text='')
            .exclude(ftystyle_text='')
            .values('group_text', 'ftystyle_text')
            .annotate(
                prod_date=Min('plandate_date'),
                crd_date=Min('plancrd_date'),
                factory=Min('ftytext_text'),
                customer=Min('customer_text'),
                buy=Min('buy_text'),
                season=Min('season_text'),
            )
            .order_by('ftystyle_text', 'group_text', 'prod_date')
        )
        current_rows = list(current_plan_rows)
        if not current_rows:
            self.message_user(request, f'{month_value} 沒有符合條件的 LEAN 排產資料。', level='WARNING')
            return redirect(next_url)

        current_source_styles = list(
            Plan_erp.objects.filter(
                plandate_date__gte=month_start,
                plandate_date__lt=next_month_start,
                ftyarea_text='PKI',
            )
            .exclude(group_text='')
            .exclude(ftystyle_text='')
            .values_list('group_text', 'ftystyle_text', 'season_text', 'style_text')
            .distinct()
        )
        style_lookup_q = Q()
        source_styles_by_group_factory = {}
        for group, factory_style, season, style in current_source_styles:
            style_lookup_q |= Q(season_text=season or '', style_text=style or '')
            source_styles_by_group_factory.setdefault((group, factory_style), set()).add((season, style))
        factory_styles_by_season_style = {}
        if current_source_styles:
            style_mappings = (
                Style_fty_ERP.objects.filter(style_lookup_q)
                .exclude(ftystyle_text__isnull=True)
                .exclude(ftystyle_text='')
                .values_list('season_text', 'style_text', 'ftystyle_text')
                .distinct()
            )
            for season, style, factory_style in style_mappings:
                factory_styles_by_season_style.setdefault((season, style), set()).add(factory_style)

        material_pairs = set()
        for row in current_rows:
            source_styles = source_styles_by_group_factory.get(
                (row['group_text'], row['ftystyle_text']), set()
            )
            for season_style in source_styles:
                for factory_style in factory_styles_by_season_style.get(season_style, set()):
                    material_pairs.add((row['buy'] or '', factory_style))

        material_q = Q()
        for buy, factory_style in material_pairs:
            material_q |= Q(buy_text=buy, style_text=factory_style)
        material_date_by_key = {}
        if material_pairs:
            material_data = (
                Material_set.objects.filter(material_q)
                .exclude(mpo_text__endswith='Q')
                .values('buy_text', 'style_text')
                .annotate(request_date=Max('FMaterial_date'))
            )
            material_date_by_key = {
                (row['buy_text'], row['style_text']): row['request_date']
                for row in material_data
            }

        current_styles = {row['ftystyle_text'] for row in current_rows}
        existing_detail_rows = buyprojectdetail.objects.filter(style_text__in=current_styles)
        if month_action == 'overwrite':
            existing_detail_rows = existing_detail_rows.exclude(pk__in=month_rows.values('pk'))
        existing_detail_keys = set(
            existing_detail_rows.values_list('group_text', 'style_text').distinct()
        )

        historical_plan_keys = set(
            Plan_erp.objects.filter(
                plandate_date__lt=month_start,
                ftystyle_text__in=current_styles,
            )
            .exclude(mpo_text__endswith='S')
            .values_list('group_text', 'ftystyle_text')
            .distinct()
        )
        historical_detail_rows = buyprojectdetail.objects.filter(
            prod_date__lt=month_start,
            style_text__in=current_styles,
        ).exclude(style_text='').values_list('group_text', 'style_text')
        historical_detail_keys = set(historical_detail_rows)
        historical_detail_groups_by_style = {}
        for old_group, old_style in historical_detail_keys:
            historical_detail_groups_by_style.setdefault(old_style, set()).add(old_group)

        existing_month_keys = set(month_rows.values_list('group_text', 'style_text'))
        if month_action == 'overwrite':
            existing_month_keys = set()

        create_list = []
        skipped_count = 0
        for row in current_rows:
            group = row['group_text']
            factory_style = row['ftystyle_text']
            key = (group, factory_style)
            if month_action == 'update' and key in existing_month_keys:
                skipped_count += 1
                continue
            if key in existing_detail_keys:
                skipped_count += 1
                continue

            if key in historical_plan_keys or key in historical_detail_keys:
                co_text = 'CO'
            elif any(
                old_group != group
                for old_group in historical_detail_groups_by_style.get(factory_style, set())
            ):
                co_text = 'FCO'
            else:
                co_text = 'NEW'

            create_list.append(buyprojectdetail(
                buyproject=selected_buyproject,
                group_text=group,
                style_text=factory_style,
                season_text=(row['season'] or '')[:4],
                ftytext_text=row['factory'] or '',
                customer_text=row['customer'] or '',
                buy_text=row['buy'] or '',
                request_date=max((
                    material_date_by_key[(row['buy'] or '', mapped_factory_style)]
                    for season_style in source_styles_by_group_factory.get(key, set())
                    for mapped_factory_style in factory_styles_by_season_style.get(season_style, set())
                    if (row['buy'] or '', mapped_factory_style) in material_date_by_key
                    and material_date_by_key[(row['buy'] or '', mapped_factory_style)] is not None
                ), default=None),
                prod_date=row['prod_date'],
                crd_date=row['crd_date'],
                CO_text=co_text,
                used_bool=True,
            ))

        with transaction.atomic():
            if month_action == 'overwrite':
                month_rows.delete()
            if create_list:
                buyprojectdetail.objects.bulk_create(create_list, batch_size=1000)

        self.message_user(
            request,
            f'LEAN {month_value} 生產月資料完成：新增 {len(create_list)} 筆，略過 {skipped_count} 筆。',
        )
        return redirect(next_url)

    def new_buy(modeladmin, request, buy, selected_buyproject):
        # =========================================================
        # 1. BUY 與 BUYPROJECT 均由彈窗提供
        # =========================================================
        catolog = selected_buyproject.catolog_text

        # =========================================================
        # 5. 找出 PO_erp 中這個 BUY 的所有 STYLE
        # =========================================================
        filter_condition = Q()
        if catolog == 'SMS':
            filter_condition |= Q(buy_text=buy, ftyarea_text='PKI')
        elif catolog == 'QPP':  # 這些訂單有沒有進入網頁
            filter_condition = (Q(buy_text=buy, ftyarea_text='PKI') & (
                    Q(podesc_text__icontains='客批生產辦') | Q(podesc_text__icontains='TOP')))
            print('filter_condition =', filter_condition)
        elif catolog == 'ITS':
            filter_condition = (Q(buy_text=buy, ftyarea_text='PKI', ) & (
                    Q(podesc_text__icontains='A客測試辦') | Q(cty_text__icontains='ITS') | Q(cty_text__icontains='TEST')))
        else:
            modeladmin.message_user(request, f'BUYPROJECT 類型 [{catolog}] 暫不支援 NEW BUY。', level='ERROR')
            return

        po_rows = (
            PO_erp.objects.filter(filter_condition).filter(poqty_int__gt=0).exclude(ftystyle_text='').values('buy_text',
                                                                                                             'ftystyle_text', ).distinct())
        print(po_rows.query)
        keys = [(row['buy_text'], row['ftystyle_text'],) for row in po_rows]
        if not keys:
            modeladmin.message_user(request, f'BUY [{buy}] 在 ERP 找不到 ftystyle_text。', level='ERROR', )
            return

        print('STYLE COUNT =', len(keys), )

        # =========================================================
        # 6. 建立 BUY + STYLE 條件
        # =========================================================
        po_q = Q()
        plan_q = Q()
        qc_q = Q()

        for buy_text, style in keys:
            po_q |= Q(buy_text=buy_text, ftystyle_text=style, )
            plan_q |= Q(buy_text=buy_text, ftystyle_text=style, )
            qc_q |= Q(section_text='E1M',buy_text=buy_text, ftystyle_text=style, )

        # =========================================================
        # 7. PO_erp
        #
        # BUY + STYLE
        #
        # QTY = SUM
        # CRD = MIN
        # =========================================================
        po_data = (
            PO_erp.objects.filter(filter_condition).filter(po_q).values('buy_text', 'ftystyle_text', ).annotate(
                total_qty=Sum('poqty_int'),
                min_crd=Min('pocrd_date'),
                customer=Min('customer_text'),
                season=Min('season_text'),
            ))

        po_map = {(row['buy_text'], row['ftystyle_text'],): row for row in po_data}

        # =========================================================
        # 8. Plan_erp
        #
        # prod_date = 最早 plandate_date
        # group_text = 組合
        # ftytext_text = 組合
        # =========================================================
        plan_rows = (Plan_erp.objects.filter(plan_q).values('buy_text', 'ftystyle_text', 'plandate_date', 'group_text',
                                                            'ftytext_text', ).order_by('buy_text', 'ftystyle_text',
                                                                                       'plandate_date', ))

        plan_map = {}

        for row in plan_rows:
            key = (row['buy_text'], row['ftystyle_text'],)

            if key not in plan_map:
                plan_map[key] = {'prod_date': row['plandate_date'], 'groups': [], 'factories': [], }

            # -----------------------------------------------------
            # 最早生產日期
            # -----------------------------------------------------
            if (row['plandate_date'] and (
                    plan_map[key]['prod_date'] is None or row['plandate_date'] < plan_map[key]['prod_date'])):
                plan_map[key]['prod_date'] = (row['plandate_date'])

            # -----------------------------------------------------
            # GROUP 組合
            # -----------------------------------------------------
            group = row['group_text']

            if (group and group not in plan_map[key]['groups']):
                plan_map[key]['groups'].append(group)

            # -----------------------------------------------------
            # FACTORY 組合
            # -----------------------------------------------------
            factory = row['ftytext_text']

            if (factory and factory not in plan_map[key]['factories']):
                plan_map[key]['factories'].append(factory)

        # =========================================================
        # 9. PO_prog_cal
        #
        # QC = SUM
        # =========================================================
        qc_data = (
            PO_prog_cal.objects.filter(qc_q).values('buy_text', 'ftystyle_text', ).annotate(total_qc=Sum('qc_int'), ))

        qc_map = {(row['buy_text'], row['ftystyle_text'],): row['total_qc'] or 0 for row in qc_data}

        # =========================================================
        # 10. 已存在的 BUY + STYLE
        # =========================================================
        detail_q = Q()

        for buy_text, style in keys:
            detail_q |= Q(buy_text=buy_text, style_text=style, )

        existing = (buyprojectdetail.objects.filter(buyproject=selected_buyproject).filter(detail_q)
                    .values('buy_text', 'style_text', ))

        existing_keys = {(row['buy_text'], row['style_text'],) for row in existing}

        # =========================================================
        # 11. CREATE / UPDATE
        # =========================================================
        create_list = []

        # =========================================================
        # 12. 這個 BUY 對應的 STYLE
        # =========================================================
        buy_styles = {}

        for buy_text, style in keys:
            buy_styles.setdefault(buy_text, []).append(style)

        # =========================================================
        # 13. 建立尚未存在的 BUY + STYLE 明細
        # =========================================================
        for buy_text, styles in buy_styles.items():
            # -----------------------------------------------------
            for style in styles:
                key = (buy_text, style,)

                po = po_map.get(key)

                plan = plan_map.get(key)

                qc = qc_map.get(key, 0)

                if key in existing_keys:
                    continue

                create_list.append(buyprojectdetail(
                    buyproject=selected_buyproject,
                    customer_text=(po['customer'] if po else ''),
                    season_text=(po['season'] if po else ''),
                    buy_text=buy_text,
                    style_text=style,
                    poqty_int=(po['total_qty'] if po else 0),
                    crd_date=(po['min_crd'] if po else None),
                    prod_date=(plan['prod_date'] if plan else None),
                    group_text=(','.join(plan['groups'])[:8] if plan else ''),
                    ftytext_text=(','.join(plan['factories']) if plan else ''),
                    qc_int=qc,
                ))

        # =========================================================
        # 14. 寫入 DB
        # =========================================================
        with transaction.atomic():
            # -----------------------------------------------------
            if create_list:
                buyprojectdetail.objects.bulk_create(create_list, batch_size=1000, )

        # =========================================================
        # 15. Admin Message
        # =========================================================
        modeladmin.message_user(request, f'批量建立完成：CREATE {len(create_list)} 筆。')
    @admin.action(description='UPDATE FROM ERP', permissions=['change'])
    def update_data(modeladmin, request, queryset):
        lean_count = queryset.filter(buyproject__catolog_text='LEAN').count()
        queryset = queryset.exclude(buyproject__catolog_text='LEAN')
        if not queryset.exists():
            modeladmin.message_user(
                request,
                f'未更新資料：UPDATE FROM ERP 不適用於 LEAN Catalog（略過 {lean_count} 筆）。',
                level='WARNING',
            )
            return

        # =========================================================
        # 1. 取得 Admin 勾選的 BUY + STYLE
        # =========================================================
        print(f'進入====================================1')
        keys = list(queryset.values_list('buy_text', 'style_text', ))
        if not keys:
            return

        # 去除重複
        keys = list(set(keys))

        # =========================================================
        # 2. 建立真正的 BUY + STYLE 配對條件
        # =========================================================
        po_q = Q()

        for buy, style in keys:
            po_q |= Q(buy_text=buy, style_text=style, )

        plan_q = Q()

        for buy, style in keys:
            plan_q |= Q(buy_text=buy, ftystyle_text=style, )

        qc_q = Q()
        style_lookup_q = Q()
        season_style_keys = set(
            queryset.values_list('season_text', 'style_text').distinct()
        )
        print(f'進入====================================2')
        for buy, style in keys:
            qc_q |= Q(buy_text=buy, ftystyle_text=style, )
        for season, style in season_style_keys:
            style_lookup_q |= Q(season_text=season, style_text=style)

        # =========================================================
        # 3. PO_erp
        #
        # key:
        #     buy_text
        #     style_text
        #
        # update:
        #     poqty_int = SUM
        #     crd_date  = MIN
        # =========================================================
        po_data = (PO_erp.objects.filter(po_q).values('buy_text', 'style_text', ).annotate(total_qty=Sum('poqty_int'),
                                                                                   min_crd=Min('pocrd_date'), ))

        po_map = {(row['buy_text'], row['style_text'],): row for row in po_data}

        # =========================================================
        # 4. Plan_erp
        #
        # key:
        #     buy_text
        #     ftystyle_text
        #
        # update:
        #     prod_date   = MIN(plandate_date)
        #     group_text  = GROUP 組合
        #     ftytext_text = FAC 組合
        # =========================================================
        plan_rows = (Plan_erp.objects.filter(plan_q).values('buy_text', 'ftystyle_text', 'plandate_date', 'group_text',
                                                            'ftytext_text', ).order_by('buy_text', 'ftystyle_text',
                                                                                       'plandate_date', ))

        plan_map = {}

        for row in plan_rows:
            key = (row['buy_text'], row['ftystyle_text'],)

            if key not in plan_map:
                plan_map[key] = {'prod_date': row['plandate_date'], 'groups': [], 'factories': [], }

            # -----------------------------------------------------
            # 最早上線日期
            # -----------------------------------------------------
            if (row['plandate_date'] and (
                    plan_map[key]['prod_date'] is None or row['plandate_date'] < plan_map[key]['prod_date'])):
                plan_map[key]['prod_date'] = row['plandate_date']

            # -----------------------------------------------------
            # GROUP 組合
            # -----------------------------------------------------
            group = row['group_text']

            if group and group not in plan_map[key]['groups']:
                plan_map[key]['groups'].append(group)

            # -----------------------------------------------------
            # FAC 組合
            # -----------------------------------------------------
            factory = row['ftytext_text']

            if factory and factory not in plan_map[key]['factories']:
                plan_map[key]['factories'].append(factory)

        # =========================================================
        # 5. PO_prog_cal
        #
        # key:
        #     buy_text
        #     ftystyle_text
        #
        # update:
        #     qc_int = SUM
        # =========================================================
        print(f'進入====================================3')
        qc_data = (
            PO_prog_cal.objects.filter(qc_q).values('buy_text', 'ftystyle_text', ).annotate(total_qc=Sum('qc_int'), ))

        qc_map = {(row['buy_text'], row['ftystyle_text'],): row['total_qc'] or 0 for row in qc_data}

        factory_styles_by_season_style = {}

        if season_style_keys:
            style_mappings = (
                Style_fty_ERP.objects.filter(style_lookup_q)
                .exclude(ftystyle_text__isnull=True)
                .exclude(ftystyle_text='')
                .values_list('season_text', 'style_text', 'ftystyle_text')
                .distinct()
            )
            print(f'style_mappings: {style_mappings}')
            print(f'style_lookup_q: {style_lookup_q}')
            for season, style, factory_style in style_mappings:
                factory_styles_by_season_style.setdefault((season, style), set()).add(factory_style)


        material_pairs = set()
        for obj in queryset:
            for factory_style in factory_styles_by_season_style.get((obj.season_text, obj.style_text), set()):
                material_pairs.add((obj.buy_text, factory_style))

        material_q = Q()
        for buy, factory_style in material_pairs:
            material_q |= Q(buy_text=buy, style_text=factory_style)

        material_map = {}
        if material_pairs:
            material_data = (
                Material_set.objects.filter(material_q)
                .exclude(mpo_text__endswith='Q')
                .values('buy_text', 'style_text')
                .annotate(request_date=Max('FMaterial_date'))
            )
            material_map = {
                (row['buy_text'], row['style_text']): row['request_date']
                for row in material_data
            }

        # =========================================================
        # 6. 更新 Admin 勾選的 queryset
        # =========================================================
        update_list = []

        for obj in queryset:
            key = (obj.buy_text, obj.style_text,)

            changed = False

            # -----------------------------------------------------
            # PO_erp
            # -----------------------------------------------------
            po = po_map.get(key)

            if po:
                obj.poqty_int = po['total_qty'] or 0
                obj.crd_date = po['min_crd']
                changed = True

            # -----------------------------------------------------
            # Plan_erp
            # -----------------------------------------------------
            plan = plan_map.get(key)

            if plan:
                obj.prod_date = plan['prod_date']

                obj.group_text = ','.join(plan['groups'])[:8]

                obj.ftytext_text = ','.join(plan['factories'])

                changed = True

            # -----------------------------------------------------
            # PO_prog_cal
            # -----------------------------------------------------
            if key in qc_map:
                obj.qc_int = qc_map[key]
                changed = True

            # -----------------------------------------------------
            # Material_set：以季別 + STYLE 找工廠款號，再取 BUY + 工廠款號的非 Q MPO 最晚材料到廠日
            # -----------------------------------------------------
            factory_styles = factory_styles_by_season_style.get((obj.season_text, obj.style_text), set())
            matching_material_dates = [
                material_map[(obj.buy_text, factory_style)]
                for factory_style in factory_styles
                if (obj.buy_text, factory_style) in material_map
            ]
            if matching_material_dates:
                available_dates = [material_date for material_date in matching_material_dates if material_date]
                obj.request_date = max(available_dates) if available_dates else None
                changed = True

            if changed:
                update_list.append(obj)

        # =========================================================
        # 7. bulk update
        # =========================================================
        if update_list:
            buyprojectdetail.objects.bulk_update(update_list,
                                                 ['poqty_int', 'crd_date', 'prod_date', 'group_text', 'ftytext_text',
                                                  'qc_int', 'request_date'], batch_size=1000, )

        # =========================================================
        # 8. Admin 顯示結果
        # =========================================================
        message = f'UPDATE 完成，共更新 {len(update_list)} 筆。'
        if lean_count:
            message += f' 已略過 LEAN Catalog {lean_count} 筆。'
        modeladmin.message_user(
            request,
            message,
            level='WARNING' if lean_count else 'INFO',
        )
def get_column_list():
    COLUMNS_CHOICES = [('customer_text', '客戶'), ('season_text', 'SEASON'), ('style_text', 'STYLE'),
                       ('buy_text', 'BUY'), ('poqty_int', 'QTY'), ('ftytext_text', '工廠'), ('group_text', 'GROUP'),
                       ('col_text', 'COLOR'), ('crd_date', 'CRD'), ('prod_date', 'Line Start'),
                       ('request_date', 'LIEU'),('CO_text','CO'),('technician_text','TECH')]
    return COLUMNS_CHOICES
# 表单类定义
class buyprojectForm(forms.ModelForm):
    basecolumn_text = forms.MultipleChoiceField(label='選擇基本欄位', widget=widgets.CheckboxSelectMultiple)
    kanban = forms.ModelMultipleChoiceField(
        label='KANBAN',
        queryset=KANBAN.objects.all(),
        required=False,
        widget=FilteredSelectMultiple('KANBAN', is_stacked=False),
    )

    def __init__(self, *args, **kwargs):
        super(buyprojectForm, self).__init__(*args, **kwargs)
        # 保证每次初始化有最新的标签列表
        self.fields['basecolumn_text'].choices = get_column_list()
        # 由于会在数据库中存储为列表字符串，需在赋值时转回列表对象，才能在修改表单时识别原值，新記錄為空，空值時會出錯
        if self.initial != {}:
            self.initial['basecolumn_text'] = eval(self.initial['basecolumn_text'])

        kanban_by_id = {str(item.pk): item for item in KANBAN.objects.order_by('name', 'pk')}
        if self.instance.pk:
            saved_order = [str(item_id) for item_id in (self.instance.kanban_order_json or [])]
            linked_ids = {str(item_id) for item_id in self.instance.kanban.values_list('pk', flat=True)}
            ordered_ids = [item_id for item_id in saved_order if item_id in linked_ids]
            if not ordered_ids:
                ordered_ids = sorted(linked_ids, key=lambda item_id: (kanban_by_id.get(item_id).name.casefold()
                                                                       if item_id in kanban_by_id else '', item_id))
            selected_ids = set(ordered_ids)
            remaining_ids = [item_id for item_id in kanban_by_id if item_id not in selected_ids]
            self.initial['kanban'] = ordered_ids
            self.fields['kanban'].choices = [
                (item_id, str(kanban_by_id[item_id]))
                for item_id in ordered_ids + remaining_ids
                if item_id in kanban_by_id
            ]
        else:
            self.fields['kanban'].choices = [
                (str(item.pk), str(item)) for item in kanban_by_id.values()
            ]

    def _save_m2m(self):
        super()._save_m2m()
        if not self.instance.pk:
            return

        posted_ids = self.data.getlist(self.add_prefix('kanban'))
        selected_ids = {str(item.pk) for item in self.cleaned_data.get('kanban', [])}
        ordered_ids = []
        for item_id in posted_ids:
            if item_id in selected_ids and item_id not in ordered_ids:
                ordered_ids.append(item_id)
        for item_id in sorted(selected_ids - set(ordered_ids)):
            ordered_ids.append(item_id)

        self.instance.kanban_order_json = [int(item_id) for item_id in ordered_ids]
        self.instance.save(update_fields=['kanban_order_json'])

    class Media:
        js = ('pki/admin/kanban_order.js',)

    class Meta:
        model = buyproject
        exclude = ['kanban_order_json']
class buyprojectAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    # list_display = [('catolog_text','10px'),('proname_text', '10px'),('buy_text','10px')]
    filter_horizontal = ('kanban',)
    # inlines = [buyprojectdetailTabularInline]
    form = buyprojectForm
class buyprojectsmsAdmin(admin.ModelAdmin):
    list_display = ['catolog_text', 'proname_text', ]
    fields = ('proname_text',)
    # inlines = [buyprojectdetailTabularInline]
    # raw_id_fields = ["publisher"]
    def get_queryset(self, request):
        qs = super(buyprojectsmsAdmin, self).get_queryset(request)
        qs = qs.filter(catolog_text='SMS')
        return qs  # def get_inlines(self, request, obj):  #     if obj.date < today:  # the date  #         return [ThingInline]  #     # or else  #     return []  # def get_inlines(self, request, obj):  #     if obj and obj.status == PrimaryModel.Status.FINISHED:  #         return [AuxInline]  #     return []  # def get_inline_instances(self, request, obj=None):  #     if not obj or obj.date >= today: return []  #     return super(ThingAdmin, self).get_inline_instances(request, obj)
admin.site.register(KANBAN, KANBANAdmin)
# admin.site.register(sch_group, sch_groupAdmin)
# admin.site.register(proschedule, proscheduleAdmin)
# admin.site.register(styleschedule, stylescheduleAdmin)
admin.site.register(buyproject, buyprojectAdmin)
admin.site.register(buyprojectsms, buyprojectsmsAdmin)

admin.site.register(buyprojectdetail, buyprojectdetailAdmin)  # admin.site.register(TEST, TESTAdmin)
