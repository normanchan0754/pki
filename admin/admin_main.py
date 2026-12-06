from django.contrib import admin
from django.apps import apps
# Register your models here.,
from import_export.admin import ImportExportModelAdmin, ExportMixin
from import_export import fields, resources
from import_export.widgets import ForeignKeyWidget
from ..models.models_pki01 import *
# update_datebase, PlAN_FOB, DialyFob, BaseFile, FtyGroup, PO_prog, PROC_prog, \
#     PO_prog_cal, PO_erp, PO_OA,Employee, Plan_erp, Polist, Fcs_Dialy, VIEW_PO_cancel, TEST_po, BUTTONACTION, PO_DELAY,PO_outsourcing,Material_set
from ..models.models_base import *
from django.db.models import OuterRef, Subquery, Sum, Min
from ..myunit import style2cstyle
from django.shortcuts import render, redirect
from django.urls import path
from ..forms import Gen_fac_Form
from ..progress import Progress

admin.site.site_header = '越南寶仁'
admin.site.site_title = '生產1部'
admin.site.site_url = "/pkiapp"


@admin.register(DocumentStatusLog)
class TaskProgressAdmin(admin.ModelAdmin):
    list_display = ('doc_type', 'doc_no', 'process', 'status')
    list_filter = ('doc_type', 'process', )
    search_fields = ('doc_no',)


class BaseFileAdmin(admin.ModelAdmin):
    fields = ('myname', 'mydesc', 'myfile', 'para3', 'para4', 'desc_text', 'myappend',)
    # list_display = [field.name for field in BUTTONACTION._meta.get_fields()]

    actions = ['update_data']

    def get_queryset(self, request):
        qs = super(BaseFileAdmin, self).get_queryset(request)
        if request.user.is_superuser:
            # self.filter_vertical=True
            self.fields = ('myname', 'mydesc', 'myfile', 'para1', 'para2', 'para3', 'para4', 'desc_text', 'myappend',)
            return qs

        return BaseFile.objects.all()

    @admin.action(description='ERP TO WEB', permissions=['change'])
    def update_data(modeladmin, request, queryset):
        from pki.services.task.service import TaskService
        total = queryset.count()
        for i, e in enumerate(queryset, 1):
            TaskService.create(
                        user=request.user,
                        task=f"#{e.myname}",
                        module="ERP",
                        cmd="ERP_IMPORT",
                        data={
                            "catalog": e.myname,
                            "mytable": e.para1,
                            "para2": e.para2,
                            "para3": e.para3,
                            "para4": e.para4,
                        },
                        retry=3,
                    )

        # with Progress(
        #         task="ERP TO WEB",
        #         module="IMPORT",
        #         user=request.user,
        #         total=total,
        #         message="Starting...",
        # ) as progress:
        #     for i, e in enumerate(queryset, 1):
        #         # update_datebase(
        #         #     request,
        #         #     e.myname,
        #         #     e.para1,
        #         #     e.para2,
        #         #     e.para3,
        #         #     e.para4,
        #         #     progress=progress,
        #         # )
        #         progress.log(f"{i}/{total} - {e.myname}")
        #         progress.advance()

        modeladmin.message_user(
            request,
            f"ERP TO WEB 完成，共 {total} 筆。",
            # messages.SUCCESS,
        )

    class Media:
        js = ("js/pki/task_monitor_admin.js",)


# class DialyFobResource(resources.ModelResource):
#     def __init__(self):
#         super(DialyFobResource, self).__init__()
#     class Meta:
#         model = DialyFob
#         exclude = ['id']
#         import_id_fields = ['group_text', 'prod_date', 'erpstyle_text']

class PO_progResource(resources.ModelResource):
    def __init__(self):
        super(PO_progResource, self).__init__()
        # 获取所以字段的verbose_name并存放在字典
        field_list = apps.get_model('pki', 'PO_prog')._meta.fields
        self.vname_dict = {}
        for i in field_list:
            self.vname_dict[i.name] = i.verbose_name

    def get_export_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            # 如果我们设置过verbose_name，则将column_name替换为verbose_name。否则维持原有的字段名
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
                # field.column_name = self.vname_dict[verbose_name]
        return fields

    def get_import_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            # 如果我们设置过verbose_name，则将column_name替换为verbose_name。否则维持原有的字段名
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
                # field.column_name = self.vname_dict[verbose_name]
        return fields

    class Meta:
        # fields = ('fty_text',)
        model = PO_prog


class PO_prog_calResource(resources.ModelResource):
    def __init__(self):
        super(PO_prog_calResource, self).__init__()
        # 获取所以字段的verbose_name并存放在字典
        field_list = apps.get_model('pki', 'PO_prog_cal')._meta.fields
        self.vname_dict = {}
        for i in field_list:
            self.vname_dict[i.name] = i.verbose_name

    def get_export_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            # 如果我们设置过verbose_name，则将column_name替换为verbose_name。否则维持原有的字段名
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
                # field.column_name = self.vname_dict[verbose_name]
        return fields

    class Meta:
        # fields = ('fty_text',)
        model = PO_prog_cal


class PO_progAdmin(ExportMixin, admin.ModelAdmin):
    resource_class = PO_progResource

    list_display = ('cus_text', 'sea_text', 'buy_text', 'style_text', 'crd1_date', 'crd2_date', 'qty_int', 'ware_int',)
    list_filter = ('cus_text', 'sea_text', 'buy_text',)
    date_hierarchy = 'crd1_date'


class PROC_progAdmin(ExportMixin, admin.ModelAdmin):
    list_display = [field.name for field in PROC_prog._meta.get_fields()]
    list_filter = ('fty_text',)
    search_fields = ('mpo_text', 'style_text',)

    #
    # list_display = ('mpo_text','qty_int',)
    # list_filter = ('mpo_text',)


class PO_prog_calAdmin(ExportMixin, admin.ModelAdmin):
    list_display = [field.name for field in PO_prog_cal._meta.get_fields()]
    list_filter = ('cus_text', 'sea_text', 'buy_text',)
    date_hierarchy = 'crd_date'


class FtyGroupResource(resources.ModelResource):
    # 導入時轉換為顯示值
    fty_text = fields.Field(column_name='fty_text', attribute='fty_text', widget=ForeignKeyWidget(Factory, 'name'))
    group_text = fields.Field(column_name='group_text', attribute='group_text', widget=ForeignKeyWidget(Group, 'name'))
    type_text = fields.Field(column_name='type_text', attribute='type_text', widget=ForeignKeyWidget(Styletype, 'name'))
    type2_text = fields.Field(column_name='type2_text', attribute='type2_text',
                              widget=ForeignKeyWidget(Styletype, 'name'))
    type3_text = fields.Field(column_name='type3_text', attribute='type3_text',
                              widget=ForeignKeyWidget(Styletype, 'name'))

    def __init__(self):
        super(FtyGroupResource, self).__init__()
        # 获取所以字段的verbose_name并存放在字典
        field_list = apps.get_model('pki', 'FtyGroup')._meta.fields
        self.vname_dict = {}
        for i in field_list:
            self.vname_dict[i.name] = i.verbose_name

    def get_export_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            # 如果我们设置过verbose_name，则将column_name替换为verbose_name。否则维持原有的字段名
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
                # field.column_name = self.vname_dict[verbose_name]
        return fields

    def get_import_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            # 如果我们设置过verbose_name，则将column_name替换为verbose_name。否则维持原有的字段名
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
                # field.column_name = self.vname_dict[verbose_name]
        return fields

    class Meta:
        # fields = ('fty_text',)
        model = FtyGroup


class EmployeeResource(resources.ModelResource):
    # 導入時轉換為顯示值
    fty_text = fields.Field(column_name='fty_text', attribute='fty_text', widget=ForeignKeyWidget(Factory, 'name'))
    group_txt = fields.Field(column_name='group_txt', attribute='group_txt', widget=ForeignKeyWidget(Group, 'name'))

    def __init__(self):
        super(EmployeeResource, self).__init__()
        # 获取所以字段的verbose_name并存放在字典
        field_list = apps.get_model('pki', 'Employee')._meta.fields
        self.vname_dict = {}
        for i in field_list:
            self.vname_dict[i.name] = i.verbose_name

    def get_export_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            # 如果我们设置过verbose_name，则将column_name替换为verbose_name。否则维持原有的字段名
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
                # field.column_name = self.vname_dict[verbose_name]
        return fields

    def get_import_fields(self):
        fields = self.get_fields()
        for field in fields:
            field_name = self.get_field_name(field)
            if field_name in self.vname_dict.keys():
                field.column_name = self.vname_dict[field_name]
        return fields

    class Meta:
        # fields = ('fty_text',)
        model = Employee


class EmployeeAdmin(ImportExportModelAdmin, admin.ModelAdmin, ):
    resource_class = EmployeeResource
    list_display = ('fty_text', 'group_txt', 'cardid_text', 'name_text',)


class PO_erpAdmin(ImportExportModelAdmin, admin.ModelAdmin, ):
    list_display = ('customer_text', 'season_text', 'buy_text', 'style_text', 'mpo_text', 'poqty_int')
    list_filter = ('customer_text', 'season_text', 'buy_text',)
    search_fields = ('style_text', 'mpo_text',)
    date_hierarchy = 'pocrd_date'


class PO_OAAdmin(ImportExportModelAdmin, admin.ModelAdmin, ):
    list_display = [field.name for field in PO_OA._meta.get_fields()]
    # list_display = ('customer_text', 'season_text', 'buy_text', 'style_text', 'mpo_text', 'poqty_int')
    # list_filter = ('customer_text', 'season_text', 'buy_text',)
    # search_fields = ('style_text', 'mpo_text',)
    # date_hierarchy = 'pocrd_date'


class PO_outsourcingAdmin(ImportExportModelAdmin, admin.ModelAdmin, ):
    list_display = [field.name for field in PO_outsourcing._meta.get_fields()]
    # list_display = ('customer_text', 'buy_text', 'style_text', 'mpo_text', 'poqty_int')
    list_filter = ('buy_text',)
    list_display_links = ('style_text',)
    list_editable = ('finish_bool', 'ftyname_text', 'ftyOUT_text', 'fab_date')
    list_filter = ('finish_bool',)
    search_fields = ('style_text', 'mpo_text',)
    date_hierarchy = 'pocrd_date'
    actions = ['update_maerial']

    @admin.action(description='更新布料交期', permissions=['delete'])
    def update_maerial(modeladmin, request, queryset):
        for e in queryset:
            try:
                print(e.mpo_text, 'bbbbbbbbbbbbbbbbbb')
                style = Material_set.objects.get(mpo_text=e.mpo_text)  # 通过主键获取实例
                PO_outsourcing.objects.filter(mpo_text=e.mpo_text).update(fab_date=style.FMaterial_date)
            except:
                print("not found")


class Plan_erpAdmin(ImportExportModelAdmin, admin.ModelAdmin, ):
    list_display = [field.name for field in Plan_erp._meta.get_fields()]
    # list_display = ('group_text', 'style_text', 'planqty_int', 'plandate_date', 'planmon_text', 'ftytext_text')
    list_filter = ('ftytext_text', 'group_text', 'planmon_text',)
    search_fields = ('style_text',)
    date_hierarchy = 'plandate_date'


class FtyGroupInline(admin.TabularInline):
    model = FtyGroup
    # raw_id_fields = ("type_text",)


class DialyFobAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = ('prod_date', 'group_text', 'style_text', 'qty_int', 'fob_float', 'CSTNAME',)
    list_filter = ('group_text',)
    search_fields = ('style_text',)
    date_hierarchy = 'prod_date'
    # readonly_fields = ('CSTNAME',)


class Fcs_DialyAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = ('prod_date', 'group_text', 'style_text', 'qty_int', 'fobamt_float')
    list_filter = ('group_text', 'season_text')
    search_fields = ('style_text',)
    date_hierarchy = 'prod_date'


class PO_DELAYAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in PO_DELAY._meta.get_fields()]
    search_fields = ('style_text',)
    date_hierarchy = 'pocrd_date'


class PolistAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = (
        'bulk_text', 'customer_text', 'sea_text', 'style_text', 'planfty_text', 'CRD7', 'crd_date', 'buy_text',
        'poqty_int',
        'mpo_text')
    list_filter = ('bulk_text', 'customer_text', 'sea_text', 'planfty_text', 'buy_text')
    search_fields = ('style_text',)
    date_hierarchy = 'crd_date'
    actions = ['CHANGE_FTY']

    @admin.action(description='CHANGE_FTY', permissions=['delete'])
    def CHANGE_FTY(self, request, queryset):
        request.session['queryset_ids'] = list(queryset.values_list('id', flat=True))
        # Redirect to the custom form view
        return redirect('admin:change_fty_input')

    # Define the custom view for the input form
    def change_fty_input(self, request):
        if request.method == 'POST':
            form = Gen_fac_Form(request.POST)
            if form.is_valid():
                new_fty = form.cleaned_data['fac_choice']
                queryset_ids = request.session.get('queryset_ids', [])
                # Update the model with the new value
                Polist.objects.filter(id__in=queryset_ids).update(planfty_text=new_fty)  # Adjust field name as needed
                self.message_user(request, f"Updated FTY to {new_fty} for {len(queryset_ids)} records.")
                return redirect('admin:pki_polist_changelist')  # Replace with your app and model name
        else:
            form = Gen_fac_Form()

        return render(request, 'admin/change_fty_form.html', {
            'form': form,
            'title': 'Change Factory',
        })

    # Add the custom URL for the form view
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('change-fty-input/', self.admin_site.admin_view(self.change_fty_input), name='change_fty_input'),
        ]
        return custom_urls + urls


class TEST_poAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = ('fty_text',
                    'used_bool', 'season_text', 'customer_text', 'buy_text', 'style_text', 'mpo_text', 'cpo_text',
                    'col_text',
                    'cty_text', 'pocrd_date', 'mr_date', 'pd_date', 'planonline_date', 'planonline_col_date',
                    'fcsonline_date', 'buygroup_text')
    # 'planonline_date', 'planonline_col_date', 'fcsonline_date',
    list_filter = ('fty_text', 'used_bool', 'buygroup_text')
    list_editable = ('used_bool', 'pd_date',)
    date_hierarchy = 'mr_date'
    search_fields = ('style_text',)
    actions = ['update_online']

    @admin.action(description='update ONLINE', permissions=['delete'])
    def update_online(modeladmin, request, queryset):
        # 找不到無法update
        queryset.update(planonline_date=Subquery(
            Plan_erp.objects.filter(style_text__startswith=OuterRef('style_text'),
                                    plandate_date__gte=datetime.date.today(), ).values(
                'style_text', ).annotate(online=Min("plandate_date")).values('online')[:1]))

    @admin.action(description='update ONLINE', permissions=['delete'])
    def update_online(modeladmin, request, queryset):
        # 找不到無法update
        queryset.update(planonline_date=Subquery(
            Plan_erp.objects.filter(style_text__startswith=OuterRef('style_text'),
                                    plandate_date__gte=datetime.date.today(), ).values(
                'style_text', ).annotate(online=Min("plandate_date")).values('online')[:1]))
        queryset.update(planonline_col_date=Subquery(
            Plan_erp.objects.filter(style_text__startswith=OuterRef('style_text'), col_text=OuterRef('col_text'),
                                    plandate_date__gte=datetime.date.today(), ).values(
                'style_text', ).annotate(online=Min("plandate_date")).values('online')[:1]))
        queryset.update(fcsonline_date=Subquery(
            Fcs_Dialy.objects.filter(style_text__startswith=OuterRef('style_text'),
                                     season_text=OuterRef('season_text')).values(
                'style_text', ).annotate(online=Min("prod_date")).values('online')[:1]))


class FtyGroupAdmin(ImportExportModelAdmin, admin.ModelAdmin, ):
    # 禁止刪除
    # FtyGroup.objects.fields['type_text'].widget.can_add_related = False
    def has_delete_permission(self, request, obj=None):
        return False

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field=from_field)
        # Cache object for use in formfield_for_manytomany
        request.report_obj = obj
        return obj

    resource_class = FtyGroupResource
    fields = (('fty_text', 'group_text',), ('type_text', 'type2_text', 'type3_text',), 'Pocket_text',)
    list_display = ('group_text', 'type_text', 'type2_text', 'type3_text', 'last_edit_timestamp',)
    list_filter = ('fty_text', 'dept_text',)
    ordering = ('fty_text', 'group_text',)
    list_display_links = ('group_text',)
    # list_editable = ('type_text', 'type2_text', 'type3_text',)
    readonly_fields = ('fty_text', 'group_text', 'type_text', 'type2_text', 'type3_text',)
    # fieldsets = (
    #     ('班別', {
    #         'fields': (('fty_text', 'group_text',), 'type_text', 'type2_text', 'type3_text',),
    #     }),
    # )

    # 禁止widget
    filter_horizontal = ['Pocket_text', ]

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "Pocket_text" and hasattr(request, 'report_obj'):
            kwargs["queryset"] = Employee.objects.filter(group_txt=request.report_obj.group_text)
        return super(FtyGroupAdmin, self).formfield_for_manytomany(db_field, request, **kwargs)

    def formfield_for_dbfield(self, *args, **kwargs):
        formfield = super().formfield_for_dbfield(*args, **kwargs)
        if formfield:
            formfield.widget.can_delete_related = False
            formfield.widget.can_change_related = False
            formfield.widget.can_add_related = False  # can change this, too
            # formfield.widget.can_view_related = False  # can change this, too
        return formfield


class BUTTONACTIONAdmin(admin.ModelAdmin):
    list_display = [field.name for field in BUTTONACTION._meta.get_fields()]


class PlAN_FOBAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in PlAN_FOB._meta.get_fields()]
    list_filter = ('planyear_text', 'planmon_text', 'planfty_text', 'ISTTL')
    actions = ['updateFROM_dailyfob3', 'SUM_FROM_SUBTOTAL']

    @admin.action(description='update form fob3', permissions=['delete'])
    def updateFROM_dailyfob3(modeladmin, request, queryset):
        # 找不到無法update
        queryset.update(planfob_int=Subquery(
            DialyFob.objects.filter(fty_text=OuterRef('planfty_text'), pmon_str=OuterRef('planmon_text'),
                                    CSTNAME=OuterRef('plancst_text'), ).values(
                'fty_text', ).annotate(FOB=Sum("fob_float")).values('FOB')[:1]))
        queryset.update(planqty_int=Subquery(
            DialyFob.objects.filter(fty_text=OuterRef('planfty_text'), pmon_str=OuterRef('planmon_text'),
                                    CSTNAME=OuterRef('plancst_text'), ).values(
                'fty_text', ).annotate(QTY=Sum("qty_int")).values('QTY')[:1]))

    @admin.action(description='匯總', permissions=['delete'])
    def SUM_FROM_SUBTOTAL(modeladmin, request, queryset):
        # 找不到無法update
        queryset.update(planfob_int=Subquery(
            DialyFob.objects.filter(fty_text=OuterRef('planfty_text'), pmon_str=OuterRef('planmon_text'), ).values(
                'fty_text', ).annotate(FOB=Sum("fob_float")).values('FOB')[:1]))
        queryset.update(planqty_int=Subquery(
            DialyFob.objects.filter(fty_text=OuterRef('planfty_text'), pmon_str=OuterRef('planmon_text'), ).values(
                'fty_text', ).annotate(QTY=Sum("qty_int")).values('QTY')[:1]))


admin.site.register(Polist, PolistAdmin),
admin.site.register(Plan_erp, Plan_erpAdmin),
admin.site.register(PO_erp, PO_erpAdmin),
admin.site.register(PO_OA, PO_OAAdmin),
admin.site.register(PO_outsourcing, PO_outsourcingAdmin),
admin.site.register(PO_DELAY, PO_DELAYAdmin),
# admin.site.register(VIEW_PO_cancel, ImportExportModelAdmin),
admin.site.register(PO_prog, PO_progAdmin),
admin.site.register(PROC_prog, PROC_progAdmin),
admin.site.register(PO_prog_cal, PO_prog_calAdmin),
admin.site.register(DialyFob, DialyFobAdmin),
admin.site.register(Fcs_Dialy, Fcs_DialyAdmin),
admin.site.register(BaseFile, BaseFileAdmin),
admin.site.register(FtyGroup, FtyGroupAdmin),
# admin.site.register(PlAN_FOB, PlAN_FOBAdmin),
# admin.site.register(Employee, EmployeeAdmin),
# admin.site.register(TEST_po, TEST_poAdmin),
admin.site.register(BUTTONACTION, BUTTONACTIONAdmin),
