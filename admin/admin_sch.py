from django.contrib import admin
from ..models.models_sch import *
from ..models.models_pki01 import *
from django.forms import widgets
from django.db.models import Subquery
from django.contrib.auth.models import User, Group
from import_export.admin import ImportExportModelAdmin, ExportMixin
from django import forms
from datetime import datetime
from django.forms import TextInput, Textarea
from django.db import models
from django.db.models import Q, Min, Avg, OuterRef, Subquery, Sum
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
    fields = ('used_bool', 'buyproject', 'customer_text', 'buy_text', 'season_text', 'ftytext_text', 'group_text',
              'style_text', 'col_text', 'poqty_int', 'crd_date', 'request_date', 'prod_date',)
    list_display = ('used_bool', 'buyproject', 'customer_text', 'buy_text', 'season_text', 'ftytext_text', 'group_text',
                    'style_text', 'col_text', 'poqty_int', 'crd_date', 'request_date', 'prod_date')
    list_display_links = ('buy_text',)
    list_editable = ('used_bool',)
    list_filter = ('used_bool', 'buy_text', 'buyproject')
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
        selected_ids = request.POST.getlist('_selected_action')
        queryset = self.get_queryset(request).filter(pk__in=selected_ids)

        if add_method == 'buy':
            self.new_buy(request, queryset)
        elif add_method == 'production_month':
            self.message_user(
                request,
                '生產月新增方式待定；目前沒有新增任何資料。',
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

    @admin.action(description='NEW BUY', permissions=['change'])
    def new_buy(modeladmin, request, queryset):
        # =========================================================
        # 1. 必須只勾選一筆
        # =========================================================
        if queryset.count() != 1:
            modeladmin.message_user(request, '此 Action 必須只勾選一筆資料。', level='ERROR', )
            return
        # =========================================================
        # 2. 取得勾選的資料
        # =========================================================
        obj = queryset.first()
        if not obj.buy_text:
            modeladmin.message_user(request, '這筆資料沒有 BUY，無法執行。', level='ERROR', )
            return
        buy = obj.buy_text
        catolog = obj.buyproject.catolog_text

        # =========================================================
        # 3. 確認 BUY 在 DETAIL 中剛好只有一筆
        # =========================================================
        detail_count = (buyprojectdetail.objects.filter(buy_text=buy, buyproject__catolog_text=catolog).count())

        if detail_count != 1:
            modeladmin.message_user(request, (f'BUY [{buy}] project [{id}] 在 BUYPROJECTDETAIL 中目前有 '
                                              f'{detail_count} 筆資料，'
                                              f'必須剛好 1 筆才能執行。'), level='ERROR', )
            return

        print('BUY =', buy, 'PROJECT_ID =', obj.buyproject_id, 'DETAIL COUNT =', detail_count, )

        # =========================================================
        # 4. BUY
        # =========================================================
        buys = [buy]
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
            modeladmin.message_user(request, '這筆資料沒有 BUY，無法執行。', level='ERROR', )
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
            PO_erp.objects.filter(po_q).values('buy_text', 'ftystyle_text', ).annotate(total_qty=Sum('poqty_int'),
                                                                                       min_crd=Min('pocrd_date'), ))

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

        existing = (buyprojectdetail.objects.filter(detail_q).values('buy_text', 'style_text', ))

        existing_keys = {(row['buy_text'], row['style_text'],) for row in existing}

        # =========================================================
        # 11. CREATE / UPDATE
        # =========================================================
        create_list = []
        update_list = []

        # =========================================================
        # 12. 這個 BUY 對應的 STYLE
        # =========================================================
        buy_styles = {}

        for buy_text, style in keys:
            buy_styles.setdefault(buy_text, []).append(style)

        # =========================================================
        # 13. 第一個 STYLE → UPDATE 原本勾選資料
        # =========================================================
        for buy_text, styles in buy_styles.items():
            # -----------------------------------------------------
            # 只有一筆，所以直接使用 obj
            # -----------------------------------------------------
            obj = queryset.first()

            for index, style in enumerate(styles):
                key = (buy_text, style,)

                po = po_map.get(key)

                plan = plan_map.get(key)

                qc = qc_map.get(key, 0)

                # =================================================
                # 第一個 STYLE
                # → UPDATE 原本資料
                # =================================================
                if index == 0:
                    obj.style_text = style

                    # -------------------------------------------------
                    # PO
                    # -------------------------------------------------
                    if po:
                        obj.poqty_int = (po['total_qty'] or 0)

                        obj.crd_date = (po['min_crd'])

                    # -------------------------------------------------
                    # PLAN
                    # -------------------------------------------------
                    if plan:
                        obj.prod_date = (plan['prod_date'])
                        obj.group_text = (','.join(plan['groups']))[:8]
                        obj.ftytext_text = (','.join(plan['factories']))

                    # -------------------------------------------------
                    # QC
                    # -------------------------------------------------
                    obj.qc_int = qc
                    update_list.append(obj)

                # =================================================
                # 後面的 STYLE
                # → CREATE
                # =================================================
                else:
                    # -------------------------------------------------
                    # 已存在就跳過
                    # -------------------------------------------------
                    if key in existing_keys:
                        continue

                    create_list.append(buyprojectdetail(  # =========================================
                        # ★ 從原本勾選資料繼承
                        # =========================================
                        buyproject_id=(obj.buyproject_id), customer_text=(obj.customer_text),
                        season_text=(obj.season_text),  # =========================================
                        # BUY / STYLE
                        # =========================================
                        buy_text=buy_text, style_text=style,  # =========================================
                        # PO
                        # =========================================
                        poqty_int=(po['total_qty'] if po else 0), crd_date=(po['min_crd'] if po else None),
                        # =========================================
                        # PLAN
                        # =========================================
                        prod_date=(plan['prod_date'] if plan else None),
                        group_text=(','.join(plan['groups'])[:8] if plan else ''),
                        ftytext_text=(','.join(plan['factories']) if plan else ''),
                        # =========================================
                        # QC
                        # =========================================
                        qc_int=qc, ))

        # =========================================================
        # 14. 寫入 DB
        # =========================================================
        with transaction.atomic():
            # -----------------------------------------------------
            # UPDATE
            # -----------------------------------------------------
            if update_list:
                buyprojectdetail.objects.bulk_update(update_list,
                                                     ['style_text', 'poqty_int', 'crd_date', 'prod_date', 'group_text',
                                                      'ftytext_text', 'qc_int', ], batch_size=1000, )

            # -----------------------------------------------------
            # CREATE
            # -----------------------------------------------------
            if create_list:
                buyprojectdetail.objects.bulk_create(create_list, batch_size=1000, )

        # =========================================================
        # 15. Admin Message
        # =========================================================
        modeladmin.message_user(request, (f'批量建立完成：'
                                          f'UPDATE {len(update_list)} 筆，'
                                          f'CREATE {len(create_list)} 筆。'))
    @admin.action(description='UPDATE FROM ERP', permissions=['change'])
    def update_data(modeladmin, request, queryset):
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
        print(f'進入====================================2')
        for buy, style in keys:
            qc_q |= Q(buy_text=buy, ftystyle_text=style, )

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

            if changed:
                update_list.append(obj)

        # =========================================================
        # 7. bulk update
        # =========================================================
        if update_list:
            buyprojectdetail.objects.bulk_update(update_list,
                                                 ['poqty_int', 'crd_date', 'prod_date', 'group_text', 'ftytext_text',
                                                  'qc_int', ], batch_size=1000, )

        # =========================================================
        # 8. Admin 顯示結果
        # =========================================================
        modeladmin.message_user(request, f'UPDATE 完成，共更新 {len(update_list)} 筆。', )
def get_column_list():
    COLUMNS_CHOICES = [('customer_text', '客戶'), ('season_text', 'SEASON'), ('style_text', 'STYLE'),
                       ('buy_text', 'BUY'), ('poqty_int', 'QTY'), ('ftytext_text', '工廠'), ('group_text', 'GROUP'),
                       ('col_text', 'COLOR'), ('crd_date', 'CRD'), ('prod_date', 'Line Start'),
                       ('request_date', 'LIEU'), ]
    return COLUMNS_CHOICES
# 表单类定义
class buyprojectForm(forms.ModelForm):
    basecolumn_text = forms.MultipleChoiceField(label='選擇基本欄位', widget=widgets.CheckboxSelectMultiple)
    def __init__(self, *args, **kwargs):
        super(buyprojectForm, self).__init__(*args, **kwargs)
        # 保证每次初始化有最新的标签列表
        self.fields['basecolumn_text'].choices = get_column_list()
        # 由于会在数据库中存储为列表字符串，需在赋值时转回列表对象，才能在修改表单时识别原值，新記錄為空，空值時會出錯
        if self.initial != {}:
            self.initial['basecolumn_text'] = eval(self.initial['basecolumn_text'])
    class Meta:
        model = buyproject
        exclude = []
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
