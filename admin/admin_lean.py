from django.contrib import admin
from ..admin_sites import custom_admin_site
from django.apps import apps
from ..models.models_lean import *
from import_export.admin import ImportExportModelAdmin, ExportMixin

class Lean_FilesAdmin(admin.ModelAdmin):
    # 1. 在列表頁面顯示版本號，方便一眼看到最新版本
    # list_display = [field.name for field in Lean_Files._meta.get_fields()]
    # 3. 搜尋功能
    search_fields = ('style_text',)
# 關鍵步驟：因為 editable=False，必須加入 readonly_fields 才能在詳情頁顯示
    readonly_fields = ('version_code',)

@admin.register(MachineModel)
class MachineModel(ImportExportModelAdmin,admin.ModelAdmin):
    #list_display = [field.name for field in dailymaster._meta.get_fields()]
    list_display=('code','name','description')
    list_display_links = ('code',)


admin.site.register(Lean_Files,Lean_FilesAdmin)
admin.site.register(ProductionProcess)