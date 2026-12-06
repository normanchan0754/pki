"""PMP Django admin configuration. Import this module from pki/admin.py."""
from django.contrib import admin
from django.db.models import Sum

from pki.models.models_pmp import (
    PMPPlan, PMPDemand, PMPDemandDetail, PMPDemandDue,
    PMPProcessTask, PMPDailyAllocation, PMPMachineSchedule,
)


class PMPDemandInline(admin.TabularInline):
    model = PMPDemand
    extra = 0
    fields = ('work_order_no', 'style_text', 'group_text', 'qty_int')
    readonly_fields = fields
    show_change_link = True
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PMPPlan)
class PMPPlanAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'process', 'source_plan_id', 'start_date',
                    'early_workdays', 'daily_hours', 'mold_change_hours',
                    'status', 'updated_at')
    list_display_links = ('id', 'name')
    list_filter = ('process', 'status', 'start_date')
    search_fields = ('name', '=source_plan_id')
    ordering = ('-id',)
    list_per_page = 50
    readonly_fields = ('source_signature', 'created_at', 'updated_at')
    fields = ('name', 'process', 'source_plan_id', 'start_date',
              'early_workdays', 'daily_hours', 'mold_change_hours',
              'status', 'source_signature', 'created_at', 'updated_at')
    inlines = (PMPDemandInline,)


class PMPDemandDetailInline(admin.TabularInline):
    model = PMPDemandDetail
    extra = 0
    fields = ('mpo_text', 'cpo_text', 'col_text', 'size_text', 'qty_int')
    readonly_fields = fields
    show_change_link = True
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PMPDemand)
class PMPDemandAdmin(admin.ModelAdmin):
    list_display = ('id', 'plan', 'work_order_no', 'style_text', 'group_text', 'qty_int')
    list_filter = ('plan__process',)
    search_fields = ('work_order_no', 'style_text', 'group_text', 'plan__name')
    list_select_related = ('plan',)
    readonly_fields = ('plan', 'work_order_no', 'style_text', 'group_text', 'qty_int')
    inlines = (PMPDemandDetailInline,)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PMPDemandDueInline(admin.TabularInline):
    model = PMPDemandDue
    extra = 0
    fields = ('source_allocation_id', 'source_date', 'due_date', 'qty_int')
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PMPDemandDetail)
class PMPDemandDetailAdmin(admin.ModelAdmin):
    list_display = ('id', 'demand', 'mpo_text', 'cpo_text', 'col_text', 'size_text', 'qty_int')
    search_fields = ('demand__work_order_no', 'mpo_text', 'cpo_text', 'col_text', 'size_text')
    list_select_related = ('demand',)
    readonly_fields = ('demand', 'mpo_text', 'cpo_text', 'col_text', 'size_text', 'qty_int')
    inlines = (PMPDemandDueInline,)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PMPDemandDue)
class PMPDemandDueAdmin(admin.ModelAdmin):
    list_display = ('id', 'detail', 'source_allocation_id', 'source_date', 'due_date', 'qty_int')
    list_filter = ('source_date', 'due_date')
    search_fields = ('detail__demand__work_order_no', '=source_allocation_id')
    list_select_related = ('detail',)
    readonly_fields = ('detail', 'source_allocation_id', 'source_date', 'due_date', 'qty_int')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PMPDailyAllocationInline(admin.TabularInline):
    model = PMPDailyAllocation
    extra = 0
    fields = ('prod_date', 'qty_int', 'is_manual')
    show_change_link = True


@admin.register(PMPProcessTask)
class PMPProcessTaskAdmin(admin.ModelAdmin):
    list_display = ('id', 'work_order', 'part_no', 'size_text', 'model_text',
                    'pcs_per_garment', 'takt_seconds', 'qty_int', 'allocated_qty',
                    'priority', 'is_manual')
    list_filter = ('demand__plan__process', 'part_no', 'is_manual')
    search_fields = ('demand__work_order_no', 'demand__style_text', 'model_text', 'size_text')
    list_select_related = ('demand',)
    readonly_fields = ('demand', 'part_no', 'size_text', 'model_text',
                       'pcs_per_garment', 'takt_seconds', 'qty_int', 'is_manual')
    fields = readonly_fields + ('priority',)
    inlines = (PMPDailyAllocationInline,)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_allocated_qty=Sum('allocations__qty_int'))

    @admin.display(description='WD')
    def work_order(self, obj):
        return obj.demand.work_order_no

    @admin.display(description='已安排數量')
    def allocated_qty(self, obj):
        return obj._allocated_qty or 0

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PMPDailyAllocation)
class PMPDailyAllocationAdmin(admin.ModelAdmin):
    list_display = ('id', 'task', 'prod_date', 'qty_int', 'is_manual')
    list_filter = ('prod_date', 'is_manual')
    search_fields = ('task__demand__work_order_no', 'task__model_text')
    list_select_related = ('task',)
    readonly_fields = ('task',)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PMPMachineSchedule)
class PMPMachineScheduleAdmin(admin.ModelAdmin):
    list_display = ('id', 'machine_text', 'prod_date', 'sequence', 'task',
                    'model_text', 'qty_int', 'production_minutes',
                    'changeover_minutes', 'status')
    list_filter = ('status', 'prod_date', 'machine_text')
    search_fields = ('machine_text', 'model_text', 'task__demand__work_order_no')
    list_select_related = ('task', 'allocation')
    readonly_fields = ('task', 'allocation', 'machine_text', 'model_text', 'prod_date',
                       'sequence', 'qty_int', 'production_minutes', 'changeover_minutes', 'status')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
