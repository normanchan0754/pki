from django.contrib import admin
from ..admin_sites import custom_admin_site
from django.apps import apps
from ..models.models_daily import *

@admin.register(dailymaster)
class dailymaster(admin.ModelAdmin):
    #list_display = [field.name for field in dailymaster._meta.get_fields()]
    list_display=('datadate','name','keywords','webkeywords')
@admin.register(dailydetail)
class dailydetail(admin.ModelAdmin):
    list_display=('item',)

@admin.register(dailyoptions)
class dailyoptionsAdmin(admin.ModelAdmin):
    # 列表頁顯示的欄位
    list_display = ('config_id',)

    # 搜尋功能
    search_fields = ('config_id',)

    # 分組編輯介面
    fieldsets = (
        ('基本資訊', {
            'fields': ('config_id', 'description','showTotal')
        }),
        ('自動化配置 (JSON 格式)', {
            'fields': ('periods', 'items','itemTypes'),
            'description': '請輸入 JSON 陣列格式，例如: ["06:00-10:00", "10:00-14:00"]'
        }),
        ('連線資訊', {
            'fields': ('webkeywords','serverUrl', 'apikey_text'),
        }),
    )

    # 讓 JSONField 在編輯時有較大的輸入空間
    def formfield_for_dbfield(self, db_field, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, **kwargs)
        if db_field.name in ['periods', 'items','itemTypes', 'description']:
            from django import forms
            formfield.widget = forms.Textarea(attrs={'rows': 3, 'style': 'width: 100%; font-family: monospace;'})
        return formfield