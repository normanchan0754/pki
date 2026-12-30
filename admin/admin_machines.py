from django.contrib import admin,messages
from django.apps import apps
from ..models.models_machines import *
from ..models.models_pki01 import PO_erp
from django import forms
from django.core.exceptions import ValidationError
from datetime import datetime
from import_export.admin import ImportExportModelAdmin, ExportMixin
from django.shortcuts import render, redirect
from django.db import transaction

admin.site.site_header = '寶仁'
admin.site.site_title = '機器'

@admin.register(mc_model)
class mc_modelAdmin(admin.ModelAdmin):
    #list_display = [field.name for field in mc_model._meta.get_fields()]
    list_display = ('name_text',)

@admin.register(mc_list)
class mc_listAdmin(admin.ModelAdmin):
    list_display = ('mc_name_text', 'type_text', 'get_model_text', 'is_active')
    list_filter = ('type_text', 'is_active', 'model_text')
    search_fields = ('mc_name_text', 'model_text__name_text')
    filter_horizontal = ('model_text',)

    def get_queryset(self, request):
        # 預先抓取模具，避免每一列各查一次資料庫
        return super().get_queryset(request).prefetch_related('model_text')

    @admin.display(description='模具')
    def get_model_text(self, obj):
        return ', '.join(sorted(m.name_text for m in obj.model_text.all())) or '-'


class mc_parts_detailInline(admin.TabularInline):  # 或使用 admin.StackedInline
    model = mc_parts_detail
    extra = 3  # 預設顯示 3 個空的 Detail 表單
    # 可以自定義顯示的欄位
    fields = ('size_text','length_text','model_text')
    # 可以添加額外的配置，例如 ordering


class mc_partsForm(forms.ModelForm):
    style_text = forms.ChoiceField(choices=[])

    class Meta:
        model = Style_fty
        #fields = '__all__'
        fields = ('style_text',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['style_text'].choices = [(item.style_text, item.style_text) for item in
            Style_fty.objects.only('style_text').order_by('style_text')]
        if self.instance and self.instance.style_text:
            try:
                # 假設 Book 的 author 欄位儲存的是 Author 的名字
                # initial_style_text = Style_fty.objects.get(style_text=self.instance.style_text)[0]
                # self.fields['style_text_choices'].initial = initial_style_text
                self.fields['style_text'].initial = self.instance.style_text
            except Style_fty.DoesNotExist:
                # 如果找不到對應的 Author，則不設置初始值
                pass
            except ValueError:
                # 如果 Book 的 author 欄位儲存的是 Author 的 ID
                try:
                    initial_style_text = Style_fty.objects.get(pk=self.instance.style_text).style_text
                    self.fields['style_text'].initial = initial_style_text
                except Style_fty.DoesNotExist:
                    pass

@admin.register(mc_parts)
class mc_partsAdmin(admin.ModelAdmin):
    # form = mc_partsForm
    change_list_template = 'admin/mc_parts/change_list.html'
    search_fields = ('style_text', 'part')
    list_display = ('style_text','part','pcs_int','ie_int','used_bool')
    list_editable = ('used_bool',)
    inlines = [mc_parts_detailInline]
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [path('import-excel/', self.admin_site.admin_view(self.import_excel_view),
            name='mc_parts_import_excel', ), path('import-excel/confirm/',
            self.admin_site.admin_view(self.import_excel_confirm_view),
            name='mc_parts_import_excel_confirm', ), ]
        return custom_urls + urls
    def import_excel_view(self, request):
        if request.method == 'POST':
            excel_file = request.FILES.get('excel_file')
            type_text = request.POST.get('type_text', 'MAY TUI')

            if not excel_file:
                messages.error(request, '請選擇 Excel 檔案')
                return redirect(request.path)

            try:
                df = pd.read_excel(excel_file)

                required_columns = ['款號', '口袋部位', '口袋規格', '成衣尺寸', '口袋數']

                for col in required_columns:
                    if col not in df.columns:
                        raise ValueError(f'Excel 缺少欄位：{col}')

                # Excel 第 3 欄 = MODEL
                length_column = '口袋規格' #df.columns[2]

                # ==========================================
                # 1. 分析 Excel
                # ==========================================
                current_style = None
                excel_styles = set()
                rows = []

                for _, row in df.iterrows():
                    if pd.notna(row['款號']):
                        style_text = str(row['款號']).strip()
                        if style_text:
                            current_style = style_text

                    if not current_style:
                        continue

                    if pd.isna(row['口袋部位']):
                        continue

                    part_no = row['口袋部位']

                    length_text = (
                        '' if pd.isna(row[length_column]) else str(row[length_column]).strip())

                    size_text = ('' if pd.isna(row['成衣尺寸']) else str(row['成衣尺寸']).strip())

                    pcs_int = (1 if pd.isna(row['口袋數']) else int(row['口袋數']))

                    excel_styles.add(current_style)

                    rows.append(
                        {'style_text': current_style, 'part': part_no, 'length_text': length_text,
                            'size_text': size_text, 'pcs_int': pcs_int, })

                # ==========================================
                # 2. 分析哪些 STYLE 已存在
                # ==========================================
                existing_styles = set(
                    mc_parts.objects.filter(style_text__in=excel_styles).values_list('style_text',
                        flat=True))

                new_styles = excel_styles - existing_styles

                # ==========================================
                # 3. 分析 MODEL
                # ==========================================
                model_names = {row['length_text'] for row in rows if row['length_text']}

                existing_models = set(
                    mc_model.objects.filter(name_text__in=model_names).values_list('name_text',
                        flat=True))

                missing_models = sorted(model_names - existing_models)

                # ==========================================
                # 4. 計算實際可以匯入的明細
                # ==========================================
                valid_detail_count = sum(1 for row in rows if row['length_text'])

                missing_detail_count = 0

                # ==========================================
                # 5. 保存 Excel 資料到 session
                # ==========================================
                request.session['mc_parts_import_data'] = {'type_text': type_text, 'rows': rows,
                    'excel_styles': sorted(excel_styles),
                    'existing_styles': sorted(existing_styles), 'new_styles': sorted(new_styles),
                    'existing_models': sorted(existing_models), 'missing_models': missing_models,
                    'valid_detail_count': valid_detail_count,
                    'missing_detail_count': missing_detail_count,
                                                           'total_rows': len(rows), }

                return redirect('admin:mc_parts_import_excel_confirm')

            except Exception as e:
                messages.error(request, f'Excel 分析失敗：{e}')

        context = {**self.admin_site.each_context(request), 'title': '匯入款式部件 Excel',
            'opts': self.model._meta, }

        return render(request, 'admin/mc_parts/import_excel.html', context, )
    def import_excel_confirm_view(self, request):
        import_data = request.session.get('mc_parts_import_data')

        if not import_data:
            messages.error(request, '沒有找到待匯入的 Excel 資料，請重新選擇 Excel。')
            return redirect('admin:mc_parts_import_excel')

        if request.method == 'POST':
            try:
                rows = import_data['rows']
                type_text = import_data['type_text']

                parts_cache = {}

                created_parts = 0
                created_details = 0
                deleted_parts = 0


                with transaction.atomic():
                    # ==========================================
                    # 1. 先刪除 Excel 中已存在的 STYLE
                    # ==========================================
                    excel_styles = import_data['excel_styles']

                    if excel_styles:
                        deleted_parts, _ = mc_parts.objects.filter(
                            style_text__in=excel_styles).delete()

                    # ==========================================
                    # 2. 重新建立 STYLE / PART / DETAIL
                    # ==========================================
                    model_cache = {}

                    for row in rows:
                        style_text = row['style_text']
                        part_no = row['part']
                        length_text = row['length_text']
                        size_text = row['size_text']
                        pcs_int = row['pcs_int']

                        cache_key = (style_text, part_no,)

                        # -------------------------------
                        # mc_parts
                        # -------------------------------
                        if cache_key not in parts_cache:
                            part_obj = mc_parts.objects.create(style_text=style_text, part=part_no,
                                type_text=type_text, ie_int=70, pcs_int=pcs_int, used_bool=True, )


                            parts_cache[cache_key] = part_obj
                            created_parts += 1

                        part_obj = parts_cache[cache_key]

                        # -------------------------------
                        # 沒有 MODEL
                        # -------------------------------
                        if not length_text:
                            continue

                        # -------------------------------
                        # 找 MODEL，不新增
                        # -------------------------------
                        if length_text not in model_cache:
                            try:
                                model_cache[length_text] = mc_model.objects.get(
                                    name_text=length_text)
                            except mc_model.DoesNotExist:
                                model_cache[length_text] = None

                        model_obj = model_cache[length_text]


                        # -------------------------------
                        # mc_parts_detail
                        # -------------------------------
                        detail = mc_parts_detail.objects.create(part=part_obj, size_text=size_text,
                            length_text=length_text, model_text=model_obj, )

                        created_details += 1

                # ==========================================
                # 3. 清除 session
                # ==========================================
                request.session.pop('mc_parts_import_data', None)

                messages.success(request, f'匯入完成：'
                                          f'款式部件 {created_parts} 筆，'
                                          f'部件明細 {created_details} 筆。')

                if import_data['missing_models']:
                    messages.warning(request,
                        '以下 MODEL 尚不存在，相關明細已匯入，但尚未關聯 MODEL：' + '、'.join(
                            import_data['missing_models']))

                return redirect('admin:pki_mc_parts_changelist')

            except Exception as e:
                messages.error(request, f'匯入失敗：{e}')

        context = {**self.admin_site.each_context(request), 'title': '確認匯入款式部件',
            'opts': self.model._meta, 'import_data': import_data, }

        return render(request, 'admin/mc_parts/import_excel_confirm.html', context, )
    # def save_related(self, request, form, formsets, change):
    #     style = form.cleaned_data.get('style_text')
    #     for formset in formsets:
    #         if formset.model == mc_parts_detail:
    #             for detail_form in formset.forms:  # Change 'form' to 'detail_form' to avoid confusion
    #                 if detail_form.cleaned_data and not detail_form.cleaned_data.get('DELETE', False):
    #                     size = detail_form.cleaned_data.get('size_text') # 假設您想檢查 description
    #
    #                     size_list = list(PO_erp.objects.filter(ftystyle_text=style).values_list('size_text', flat=True).distinct())
    #                     if size is not None and (size not in size_list):
    #                         #messages.warning(request, f"Detail '{style} {size[:20]}...' 的 Value 欄位小於等於 5，可能需要注意。")
    #                         raise ValidationError(
    #                             f"SIZE {size} 不在訂單中"
    #                         )
    #     super().save_related(request, form, formsets, change)


@admin.register(mc_parts_detail)
class mc_parts_detailAdmin(admin.ModelAdmin):
    # form = mc_partsForm
    list_display = ('part','size_text','length_text','model_text')

@admin.register(po_master)
class po_masterAdmin(admin.ModelAdmin):
    # form = mc_partsForm
    list_display = ('style_text',)
@admin.register(po_detail)
class po_detailAdmin(admin.ModelAdmin):
    # form = mc_partsForm
    list_display = ('size_text',)

@admin.register(mc_plan)
class mc_planAdmin(admin.ModelAdmin):
    # form = mc_partsForm
    list_display = ('mc_text','prod_date','model_text','hours_float','style_text',)

@admin.register(po_plan)
class po_planAdmin(admin.ModelAdmin):
    # form = mc_partsForm
    list_display = ('mc_text','style_text',)
# # 如果您也想單獨管理 Detail 模型，可以註冊它
# admin.site.register(mc_parts_detail)