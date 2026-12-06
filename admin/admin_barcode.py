from django.contrib import admin
from ..admin_sites import custom_admin_site
from django.apps import apps
from ..models.models_barcode import *
from django import forms
from import_export.admin import ImportExportModelAdmin, ExportMixin
from import_export import resources

admin.site.site_header = '寶仁'
admin.site.site_title = '扫描'

class barcoderawAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in barcoderaw._meta.get_fields()]
    list_filter = ('created_at','processed' )
    list_display_links = ('username',)
    search_fields = ('username',)
class deptoptionsAdmin(admin.ModelAdmin):
    list_display = [field.name for field in deptoptions._meta.get_fields()]
    list_display_links = ('barcodeDept',)
    search_fields = ('barcodeDept',)
class processesAdmin(admin.ModelAdmin):
    list_display = [field.name for field in processes._meta.get_fields()]
    list_display_links = ('process',)
    search_fields = ('process',)
class barcodeAdmin(admin.ModelAdmin):
    list_display = [field.name for field in barcode._meta.get_fields()]
    list_filter = ('created_at', )
    list_display_links = ('style_text',)
    search_fields = ('style_text',)

class barcode_cuttingAdmin(ExportMixin,admin.ModelAdmin):
    list_display = [field.name for field in barcode_cutting._meta.get_fields()]
    list_filter = ('created_at', )
    list_display_links = ('style_text',)
    search_fields = ('style_text',)
    list_filter = ('created_at',
        'barcodeDept', 'user_text', 'group_text',)

class gc_parts_detailInline(admin.TabularInline):  # 或使用 admin.StackedInline
    model = gc_parts_detail
    extra = 3  # 預設顯示 3 個空的 Detail 表單
    # 可以自定義顯示的欄位
    fields = ('col_text','pcs_int')
    # 可以添加額外的配置，例如 ordering

class gc_partsResource(resources.ModelResource):
    def before_import_row(self, row, **kwargs):
        """把所有空白/None 转为 '' """
        for key in row.keys():
            if row[key] is None or str(row[key]).strip() == '':
                row[key] = ''
    class Meta:
        model = gc_parts
        skip_unchanged = True  # 是否跳过的记录出现在导入结果对象
        report_skipped = False  # 所有记录将被导入
        exclude = ('id',)
        import_id_fields = ('type_text', 'buy_text','style_text')
        #fields = ('code', 'name', 'price', 'status', ...)

class gc_partsAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = gc_partsResource
    list_display = [
        field.name for field in gc_parts._meta.fields
        if not field.many_to_many and not field.one_to_many
    ]
    list_filter = ('type_text','buy_text', )
    list_display_links = ('style_text',)
    search_fields = ('style_text',)
    inlines = [gc_parts_detailInline]



admin.site.register(barcoderaw, barcoderawAdmin)
admin.site.register(deptoptions, deptoptionsAdmin)
admin.site.register(processes, processesAdmin)
admin.site.register(barcode, barcodeAdmin)
admin.site.register(barcode_cutting, barcode_cuttingAdmin)
admin.site.register(gc_parts, gc_partsAdmin)