from django.contrib import admin
# from ..models.models_daily_production import FactoryCalendar
from import_export.admin import ImportExportModelAdmin

# @admin.register(FactoryCalendar)
# class FactoryCalendarAdmin(ImportExportModelAdmin,admin.ModelAdmin):
#
#     list_display = (
#         'factory_text',
#         'work_date',
#         'weekday_display',
#         'is_workday',
#         'work_hours',
#         'ot_hours',
#         'total_hours_display',
#         'remark',
#     )
#
#     list_filter = (
#         'factory_text',
#         'is_workday',
#         'work_date',
#     )
#
#     search_fields = (
#         'factory_text',
#         'remark',
#     )
#
#     list_editable = (
#         'is_workday',
#         'work_hours',
#         'ot_hours',
#         'remark',
#     )
#
#     ordering = ('-work_date',)
#     list_per_page = 35
#     date_hierarchy = 'work_date'
#
#     @admin.display(description='WEEKDAY')
#     def weekday_display(self, obj):
#         return obj.work_date.strftime('%a')
#
#     @admin.display(description='TOTAL HRS')
#     def total_hours_display(self, obj):
#         return obj.total_hours