import shutil, time, os,posixpath
# posixpath 用於處理 Django ImageField 儲存的路徑
from datetime import timedelta
from django.contrib.admin import SimpleListFilter
from django.contrib import admin, messages
from django.apps import apps
from django.db import IntegrityError
from django.db.models import Avg, OuterRef, Subquery, Sum, Min, F, Q, IntegerField, Func, DateTimeField, Max
from django.utils.safestring import mark_safe
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import render
from django import forms
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile

from ..models.models_base import *
from ..models.models_pki01 import *
from ..myunit import *  # 引入自已的函数
from ..MYFUN import *
from ..poplanaps import *
from ..genrpt_unplan import pygen_unplan

from import_export import fields, resources
from import_export.widgets import ForeignKeyWidget
from import_export.admin import ImportExportModelAdmin, ExportMixin
from import_export.fields import Field

from PIL import Image
from openpyxl import load_workbook
# from django.core.files import File
import logging
from django.utils.html import format_html


# 假設 logger 已經設定好
logger = logging.getLogger(__name__)
logs = [['log']]  # 全局日誌列表

admin.site.site_header = '寶仁'
admin.site.site_title = '生產部'

@admin.register(FactoryCalendar)
class FactoryCalendarAdmin(ImportExportModelAdmin,admin.ModelAdmin):

    list_display = (
        'factory_text',
        'work_date',
        'weekday_display',
        'is_workday',
        'work_hours',
        'ot_hours',
        'total_hours_display',
        'remark',
    )

    list_filter = (
        'factory_text',
        'is_workday',
        'work_date',
    )

    search_fields = (
        'factory_text',
        'remark',
    )

    list_editable = (
        'is_workday',
        'work_hours',
        'ot_hours',
        'remark',
    )

    ordering = ('-work_date',)
    list_per_page = 35
    date_hierarchy = 'work_date'

    @admin.display(description='WEEKDAY')
    def weekday_display(self, obj):
        return obj.work_date.strftime('%a')

    @admin.display(description='TOTAL HRS')
    def total_hours_display(self, obj):
        return obj.total_hours

@admin.register(ScheduledTask)
class ScheduledTaskAdmin(admin.ModelAdmin):
    list_display = ("enabled","name", "cmd", "schedule_type", "next_run","remark")


@admin.register(TaskProgress)
class TaskProgressAdmin(admin.ModelAdmin):
    list_display = (
        "task",
        "module",
        "user",
        "status_badge",
        "progress_bar",
        "current",
        "total",
        "message",
        "started_at",
        "finished_at",
    )

    list_filter = (
        "status",
        "module",
        "started_at",
    )

    search_fields = (
        "task",
        "message",
    )

    ordering = (
        "-started_at", "status"
    )

    readonly_fields = [f.name for f in TaskProgress._meta.fields]

    list_per_page = 30

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(user=request.user)

    def has_add_permission(self, request):
        return False

    # def has_delete_permission(self, request, obj=None):
    #     return False

    @admin.display(description="Status")
    def status_badge(self, obj):

        color = {
            "RUNNING": "#0d6efd",
            "SUCCESS": "#198754",
            "FAILED": "#dc3545",
        }.get(obj.status, "#6c757d")

        return format_html(
            '<span style="color:white;background:{};padding:3px 8px;border-radius:8px;">{}</span>',
            color,
            obj.status,
        )

    @admin.display(description="Progress")
    def progress_bar(self, obj):

        percent = float(obj.percent)

        color = "#0d6efd"

        if obj.status == "SUCCESS":
            color = "#198754"

        elif obj.status == "FAILED":
            color = "#dc3545"

        return format_html(
            """
            <div style="width:140px;background:#eee;border-radius:6px;">
                <div style="
                    width:{}%;
                    background:{};
                    color:white;
                    text-align:center;
                    border-radius:6px;
                    ">
                    {}%
                </div>
            </div>
            """,
            percent,
            color,
            int(percent),
        )


# class DateAdd(Func):
#     function = 'DATE_ADD'
#     template = "%(function)s(%(expressions)s, INTERVAL %(days)i DAY)"
#     output_field = DateTimeField()
class DateAdd(Func):
    """
    Custom Func expression to add date and int fields as day addition
    Usage:
    Model.objects.annotate(annotation=DateAdd('field_date','field_seconds'))
    """
    arg_joiner = " + CAST("
    template = "%(expressions)s || ' days' as INTERVAL)"
    output_field = DateTimeField()


class BasedataAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    fields = ('myname', 'mydesc', 'para1', 'para2', 'used_bool')
    list_display = ('myname', 'mydesc', 'para1', 'para2', 'used_bool')
    list_display_links = ('mydesc',)
    ordering = ('-used_bool', '-myname',)


class SECTIONAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in SECTION._meta.get_fields()]


class VideoAdmin(admin.ModelAdmin):
    list_display = ('title', 'desc', 'status', 'create_time', 'cover')
    list_filter = ('status',)
    search_fields = ('title', 'desc', 'memo_text', 'tags__name')
    actions = ['recapture_cover']

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        error = getattr(obj, 'cover_error', None)
        if error:
            self.message_user(request, '自動抓封面失敗：{}'.format(error), level='ERROR')

    def recapture_cover(self, request, queryset):
        done = 0
        for video in queryset:
            video.cover_error = None
            video.cover = ''
            video.save()
            if video.cover_error or not video.cover:
                video.__class__.objects.filter(pk=video.pk).update(cover='cover/cover.jpg')
                self.message_user(request, '{}：{}'.format(video, video.cover_error or '沒有產生封面'), level='ERROR')
            else:
                done += 1
        self.message_user(request, '已重新抓取 {} 支影片的第一幀封面'.format(done))
    recapture_cover.short_description = '重新抓取第一幀封面（會覆蓋現有封面）'
    recapture_cover.allowed_permissions = ('change',)
    filter_horizontal = ('tags',)
    # list_display = [field.name for field in Video._meta.get_fields()]
    # actions = ['update_cover']
    # @admin.action(description='update photo')
    # def update_cover(modeladmin, request, queryset):
    #     for e in queryset:
    #       # q = Video.objects.filter(~Q(id=e.id))
    #       # imgfile=q.file.path
    #       # q.cover='abc.jpg'
    #       #print(e.cover.path,'aaaaaaaaaaaaaaaaaaaaa')
    #       image = NewJPG()
    #       filename=os.path.join(settings.MEDIA_ROOT, 'cover/'+ getauuid()[:10]  + '.jpg')
    #       image.save(filename)
    #       # cap1stframe(e.file.path, e.cover.path, e.title, e.desc)
    #       cap1stframe(e.file.path, filename, e.title, e.desc)
    #       e.cover.path=filename
    #     response = HttpResponse('<h1>完成</h1>')
    #     return response


class Style_ftyResource(resources.ModelResource):
    season_text = fields.Field(
        column_name='season_text',
        attribute='season_text',
        widget=ForeignKeyWidget(Season, 'name')
    )

    factoryname_text = fields.Field(
        column_name='factoryname_text',
        attribute='factoryname_text',
        widget=ForeignKeyWidget(Factory, 'name')
    )

    customer_text = fields.Field(
        column_name='customer_text',
        attribute='customer_text',
        widget=ForeignKeyWidget(Customer, 'name')
    )

    style_type_text = fields.Field(
        column_name='style_type_text',
        attribute='style_type_text',
        widget=ForeignKeyWidget(Styletype, 'name')
    )

    def before_import_row(self, row, **kwargs):
        style = row.get('style_text')

        print('========== STYLE IMPORT ==========')
        print('STYLE =', repr(style))
        print('TYPE  =', type(style))
        print('LEN   =', len(str(style)) if style is not None else None)
        print('CHARS =', [ord(c) for c in str(style)] if style is not None else None)

        return super().before_import_row(row, **kwargs)

    class Meta:
        model = Style_fty
        skip_unchanged = True
        report_skipped = False
        exclude = ('id',)
        import_id_fields = ('season_text', 'style_text')


# class Style_ftyForm(forms.ModelForm):
#     class Meta:
#         model = Style_fty
#         fields = ['season_text', 'customer_text', 'factoryname_text', 'style_type_text', ]


class Style_ftyAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    # form = Style_ftyForm
    save_on_top = True
    resource_class = Style_ftyResource
    fields = (
        'customer_text', 'series_text', 'season_text', 'factoryname_text', 'style_type_text', 'style_text',
        'Similar_text', 'basestyle_text', 'proctype_text', 'fabric_int', 'schcode_text', 'photo', 'image_tag2',
        'photolarge', 'isnewstyle_bool', 'VideoTitle', 'Specfiles_text')
    list_display_links = ('style_text',)  # , 'image_tag',)
    list_display = (
        'image_tag', 'season_text', 'isnewstyle_bool', 'style_text', 'factoryname_text', 'Similar_text',
        'style_type_text',
        'basestyle_text',
        'series_text', 'customer_text', 'proctype_text',)
    list_filter = (
        'customer_text', 'season_text', 'factoryname_text', 'style_type_text', 'series_text', 'isnewstyle_bool',
    )
    list_editable = (
        'factoryname_text', 'isnewstyle_bool', 'style_type_text', 'Similar_text', 'proctype_text', 'series_text',
        'basestyle_text',
    )
    search_fields = ('style_text', 'Similar_text', 'season_text__name', 'series_text', 'basestyle_text',)

    # filter_horizontal = ('style_text',)  must be many to many fields
    # '''raw_id_fields'''
    # raw_id_fields = ('community',)
    ordering = ('customer_text', 'style_text', '-season_text',)
    readonly_fields = ['image_tag', 'image_tag2', ]
    list_per_page = 30
    actions = ['copyto_season', 'copyfrom_basestyle', 'copyimg_style', 'update_polistfty', 'copyfrom_samestyle','restore_photo_from_bak' ]
    # inlines = [VideoAdmin]
    filter_horizontal = ('VideoTitle',)

    # def thumb(self, obj):
    #     return "<img src='{}'  width='20' height='20' />".format(obj.get_thumb())
    #
    # thumb.allow_tags = True
    # thumb.__name__ = 'Thumb'

    @admin.action(description='copy to another season', permissions=['delete'])
    def copyto_season(modeladmin, request, queryset):
        # 获得被打钩的checkbox对应的对象id的列表
        # selected = request.POST.getlist(admin.ACTION_CHECKBOX_NAME)
        # # 获取对应的模型
        # ct = ContentType.objects.get_for_model(queryset.model)
        # # 构造访问的url，使用GET方法，跳转到相应的页面
        # return HttpResponseRedirect("/copytostyleseason/?ct=%s&ids=%s" % (ct.pk, ",".join(selected)))
        selected = queryset.values_list('pk', flat=True)  # 注意这行
        ct = ContentType.objects.get_for_model(queryset.model)
        # return render(request,
        #               'admin/order_intermediate.html',
        #               context={'orders':selected})
        # return HttpResponseRedirect('http://' + request.META['HTTP_HOST'] + '/pkiapp/prd/copytostyleseason/%s/%s/' % (
        #     ct.pk,
        #     ','.join(str(pk) for pk in selected),
        # ))
        HttpResponse('<h1>完成</h1>')

    @admin.action(description='resize_pic', permissions=['delete'])  # 要用TRUNK
    def resize_pic(modeladmin, request, queryset):
        for e in queryset:
            filename1 = os.path.join(settings.MEDIA_ROOT, e.photo.name)
            filename2 = os.path.join(settings.MEDIA_ROOT, 'STYLEPICS', e.photo.name)
            if not os.path.exists(filename2):
                # filename2 = os.path.join(settings.MEDIA_ROOT, e.photolarge.name)  #默認為user.jpg,導入也一樣，可制生產
                try:
                    # 不能使用，因為COPY 不全
                    os.popen('copy ' + filename1 + ' ' + filename2)  # 1.replace('.', '_LARGE.'))
                    img = cv2.imread(filename1)
                    img = cv2.resize(img, (768, 1024), interpolation=cv2.INTER_LINEAR)
                    cv2.imwrite(filename1, img)
                except:
                    continue

            # im = Image.open(settings.MEDIA_ROOT + '\\' + photo)

        response = HttpResponse('<h1>done</h1>')

        return response
        # redirect(request.ulr)

    @admin.action(description='copy from base style', permissions=['delete'])
    def copyfrom_basestyle(modeladmin, request, queryset):
        # 先COPY base 同款，再從同款找出info,同季度一樣是沒有同款,要往前找
        for e in queryset:
            q = Style_fty.objects.filter(Q(basestyle_text=e.basestyle_text), ~Q(id=e.id),
                                         ~Q(style_text=e.style_text)).values()
            if q.exists():
                if (q.values_list('Similar_text')[0][0]) != '':
                    Style_fty.objects.filter(id=e.id, ).update(
                        factoryname_text=q.values_list('factoryname_text_id')[0][0],
                        style_type_text=q.values_list('style_type_text_id')[0][0],
                        Similar_text=q.values_list('Similar_text')[0][0],
                        series_text=q.values_list('series_text')[0][0],
                        proctype_text=q.values_list('proctype_text')[0][0],
                        fabric_int=q.values_list('fabric_int')[0][0],
                        schcode_text=q.values_list('schcode_text')[0][0], )

        response = HttpResponse('<h1>done</h1>')

        return response

    @admin.action(description='copy from same style', permissions=['delete'])
    def copyfrom_samestyle(modeladmin, request, queryset):
        # 先COPY base 同款，再從同款找出info,同季度一樣是沒有同款,要往前找
        for e in queryset:
            q = Style_fty.objects.filter(Q(style_text=e.style_text), ~Q(id=e.id)).values()
            if q.exists():
                if (q.values_list('Similar_text')[0][0]) != '':
                    Style_fty.objects.filter(id=e.id, ).update(
                        factoryname_text=q.values_list('factoryname_text_id')[0][0],
                        style_type_text=q.values_list('style_type_text_id')[0][0],
                        Similar_text=q.values_list('Similar_text')[0][0],
                        series_text=q.values_list('series_text')[0][0],
                        proctype_text=q.values_list('proctype_text')[0][0],
                        fabric_int=q.values_list('fabric_int')[0][0],
                        schcode_text=q.values_list('schcode_text')[0][0], )

        response = HttpResponse('<h1>done</h1>')

        return response

    @admin.action(description='copyimg_to_sim_style', permissions=['delete'])
    def copyimg_style(modeladmin, request, queryset):
        photo = queryset[0].photo.name
        im = Image.open(settings.MEDIA_ROOT + '\\' + photo)
        simstyle_str = queryset[0].Similar_text
        simlist = Style_fty.objects.filter(Similar_text=simstyle_str).values_list('style_text')
        for f in simlist:
            newpath = '\\' + f[0] + '.jpg'

            im.save(settings.MEDIA_ROOT + newpath)

        response = HttpResponse('<h1>圖片已複制所有同款' + simstyle_str + '</h1>')
        return response

    @admin.action(description='update_polistfty', permissions=['delete'])
    def update_polistfty(modeladmin, request, queryset):
        for e in queryset:
            Polist.objects.filter(sea_text=e.season_text, style_text=e.style_text).update(
                planfty_text=e.factoryname_text_id)

        response = HttpResponse('<h1>已更新至polist</h1>')
        return response
    import posixpath

    @admin.action(description='檢查 PHOTO 並從 IMG_BAK 恢復路徑')
    def restore_photo_from_bak(modeladmin, request, queryset):
        success = 0
        already_exists = 0
        not_found = 0

        storage = Style_fty._meta.get_field('photo').storage

        for obj in queryset:
            if not obj.photo:
                not_found += 1
                continue

            old_path = obj.photo.name

            # 1. 檢查原圖片是否存在
            if storage.exists(old_path):
                already_exists += 1
                continue

            # 2. 建立 IMG_BAK 下一級路徑
            folder = posixpath.dirname(old_path)
            filename = posixpath.basename(old_path)

            new_path = posixpath.join(folder, 'IMG_BAK', filename)

            # 3. 檢查備份圖片是否存在
            if storage.exists(new_path):
                # 4. 更新 PHOTO 路徑，不移動圖片
                obj.photo.name = new_path
                obj.save(update_fields=['photo'])

                success += 1

            else:
                not_found += 1

        # 5. Admin 顯示結果
        modeladmin.message_user(request, f'PHOTO 檢查完成：成功恢復 {success} 筆；'
                                         f'原文件存在 {already_exists} 筆；'
                                         f'找不到文件 {not_found} 筆。',
            messages.SUCCESS if not_found == 0 else messages.WARNING)

    # def thumbnail(self, obj):
    #     width, height = 30, 40
    #     html = '<img src="/{url}" width="{width}" height={height} />'
    #     return format_html(
    #         html.format(url=obj.photo.url, width=width, height=height)
    #     )

    # def image_tag(self, obj):
    #     try:
    #         if (self.photo) and (self.photo.url is not None):
    #             return mark_safe('<img src="{url}" width="{width}" height={height} />'.format(
    #                 url=obj.photo.url,
    #                 width=30,  # obj.photo.width,
    #                 height=40,  # obj.photo.height,
    #             ))
    #         else:
    #             return ""
    #     except:
    #         pass
    # image_tag.short_description = '圖片'


class BUY_ftyResource(resources.ModelResource):
    season_text = fields.Field(column_name='season_text', attribute='season_text',
                               widget=ForeignKeyWidget(Season, 'name'))
    factoryname_text = fields.Field(column_name='factoryname_text', attribute='factoryname_text',
                                    widget=ForeignKeyWidget(Factory, 'name'))

    class Meta:
        model = BUY_fty
        skip_unchanged = True  # 是否跳过的记录出现在导入结果对象
        report_skipped = False  # 所有记录将被导入
        exclude = ('id',)
        import_id_fields = ('season_text', 'style_text', 'BUY_text')


class BUY_ftyAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = BUY_ftyResource
    list_display = [field.name for field in BUY_fty._meta.get_fields()]
    list_filter = ('season_text', 'factoryname_text',)
    list_editable = ('season_text', 'factoryname_text', 'BUY_text',)
    search_fields = ('style_text',)
    list_display_links = ('style_text',)


class HolidayAdmin(admin.ModelAdmin):
    date_hierarchy = 'hdate_date'


class Style_FOBIEResource(resources.ModelResource):
    season_text = fields.Field(column_name='season_text', attribute='season_text',
                               widget=ForeignKeyWidget(Season, 'name'))
    style_text = fields.Field(column_name='style_text', attribute='style_text')

    class Meta:
        model = Style_FOBIE
        skip_unchanged = True  # 是否跳过的记录出现在导入结果对象
        report_skipped = False  # 所有记录将被导入
        exclude = ('id',)
        import_id_fields = ('season_text', 'style_text')
        # fields = ('season_text', 'style_text', 'ie_float', 'fob_float')


class SeasonFilter(SimpleListFilter):
    title = '>自定義FILTER'  # or use _('country') for translated title
    parameter_name = 'season_text'

    def lookups(self, request, model_admin):
        countries = set([c.season_text for c in model_admin.model.objects.all()])

        return [(c.id, c.name) for c in countries] + [
            ('0', '全部')]

    def queryset(self, request, queryset):
        if self.value() == '0':
            return queryset.filter(season_text__continent='FA22')
        if self.value():
            return queryset.filter(season_text__id=self.value())


class Style_FOBAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = Style_FOBIEResource
    # list_display = [field.name for field in Style_FOB._meta.get_fields()]
    # list_display_links = ('style_text', )
    list_display = [field.name for field in Style_FOBIE._meta.get_fields()]
    # list_editable= [field.name for field in Style_FOBIE._meta.get_fields()]
    # list_display = ('season_text', 'style_text', 'ie_float', 'fob_float')
    search_fields = ('season_text__name', 'style_text')  # 需要指明外鍵的字段
    list_filter = ('season_text',)

    # list_editable = ('fob_float', 'CuttingM_int','TemplateM_l_int', 'TemplateM_s_int', 'DownM_int',
    #                  'SpecialM_int', 'EmbM_int','trim_int','DG_int','HT_int','BONDING_int','laser_int')

    def get_queryset(self, request):
        return Style_FOBIE.objects.filter(season_text__used_bool=True)


class Style_ltResource(resources.ModelResource):
    season_text = fields.Field(column_name='season_text', attribute='season_text',
                               widget=ForeignKeyWidget(Season, 'name'))
    style_text = fields.Field(column_name='style_text', attribute='style_text')

    class Meta:
        model = Style_lt
        skip_unchanged = True  # 是否跳过的记录出现在导入结果对象
        report_skipped = False  # 所有记录将被导入
        exclude = ('id',)
        import_id_fields = ('season_text', 'style_text')
        # fields = ('season_text', 'style_text', 'ie_float', 'fob_float')


class Style_ltAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = Style_ltResource
    list_display = ('season_text', 'style_text')
    search_fields = ('style_text',)  # 需要指明外鍵的字段
    list_filter = ('season_text',)


class APS_FileAdminForm(forms.ModelForm):
    class Meta:
        model = APS_File
        fields = '__all__'
        widgets = {'material_priority_int': forms.RadioSelect, 'ascending_int': forms.RadioSelect,
                   'lineselect_int': forms.RadioSelect, }


class APS_FileAdmin(admin.ModelAdmin):
    save_on_top = True
    list_display = [field.name for field in APS_File._meta.get_fields()]
    list_display_links = ('plan_text',)
    list_editable = ('updatepo_bool',)
    form = APS_FileAdminForm
    actions = ['UPDATE','UPLOAD','LOCK_STYLE_GROUP']

    fieldsets = (
        ("文件", {
            'fields': ("F_file",)
        }),
        ("名稱", {
            'fields': ("plan_text",)
        }),
        ("工廠", {
            'fields': ("fty_text",)
        }),
        ("訂單和已排", {  # 分组名称
            'fields': (
                "updatepo_bool", "updateplan_bool","minqty_int", "season_text", "pocrd_last_date", "buydate_last_date", "planstart_date",
                "planend_date")
            # 需要展示的字段,可以嵌套多个 如: 'fields':(("user_name", "tel_phone"),("address","image"))
        }),
        ("產能", {
            'fields': ("hours_per_day_int", "pre_leadtime_int", "priority_crd_int")
        }),
        ("排單方法", {
            'fields': ("material_priority_int", 'lineselect_int', "ascending_int",)
        }),
        ("優化方法", {
            'fields': ("optimize_bool",)
        }),
        ("備注", {
            'fields': ("memo_text",)
        }),
    )

    @admin.action(description='更新APS排程')
    def UPDATE(modeladmin, request, queryset):
        # 開始計時
        # modeladmin.message_user(request,
        #     f'開始執行..........', )
        start_time = time.perf_counter()
        processed_count = 0
        error_logs = []

        for e in queryset:
            # try:
                c_pk = e.pk
                FILENAME = e.F_file.path
                NEW_FILENAME = add_incremental_number(FILENAME)

                # --- 參數提取 ---
                faclist = e.fty_text
                update_poplan = 1 if e.updatepo_bool else 0
                updateplan_bool = 1 if e.updateplan_bool else 0
                optimize_bool = 1 if e.optimize_bool else 0
                season_list = e.season_text.split(',')
                firstday = pd.to_datetime(e.planstart_date)
                endday = pd.to_datetime(e.planend_date)
                minqty = e.minqty_int

                # APS 參數
                PRE_LEADTIME = e.pre_leadtime_int
                HOURS_PER_DAY = e.hours_per_day_int
                PRI_CRD_DAY = e.priority_crd_int
                ASCENDING = True if e.ascending_int == 1 else False  #生產順序: 最早有產能還是最晚上線，騰出產能
                MATERIAL_PRIORITY = e.material_priority_int  #'材料緊張期，按訂單材料正序,貨期緊張期，按訂單貨期正序
                LINES_PRIORITY = e.lineselect_int  # 選擇線的方法：款式優先順序還是最早可上線
                pocrd_last_date = e.pocrd_last_date
                buydate_last_date = e.buydate_last_date

                print(f'APS NEW FILENAME: {NEW_FILENAME}')

                # --- 1. 檔案複製 ---
                if not os.path.exists(FILENAME):
                    error_msg = f"ID {c_pk}: 源文件不存在 ({FILENAME})"
                    # logger.error(error_msg)
                    # error_logs.append(error_msg)
                    continue  # 跳過此筆，繼續下一筆

                try:
                    shutil.copy2(FILENAME, NEW_FILENAME)
                    # logger.info(f"文件複製成功: {NEW_FILENAME}")
                except Exception as copy_err:
                    error_msg = f"ID {c_pk}: 複製失敗 - {copy_err}"
                    logger.error(error_msg)
                    error_logs.append(error_msg)
                    continue

                # --- 2. 資料準備與寫入 (如果需要更新 PO PLAN) ---
                if update_poplan == 1:
                    logger.info("開始更新: PO PLAN")

                    # 優化：提取欄位名只需做一次，或者直接依賴 values() 預設行為
                    # 這裡保留原邏輯，但建議若欄位過多可指定需要的欄位以節省記憶體

                    # Data Loading Optimization
                    # 1. Plan_erp: 使用 filter 減少數據量
                    df_plan = pd.DataFrame.from_records(
                        Plan_erp.objects.filter(plandate_date__lt=firstday).values()
                    )

                    # 2. PO_erp:
                    # 先過濾基本條件
                    qs_po = PO_erp.objects.filter(season_text__in=season_list, ftyname_text=faclist)
                    df_po = pd.DataFrame.from_records(qs_po.values())

                    if not df_po.empty:
                        # 優化日期判斷：先算出每個 mpo 的最大日期，merge 回去，比 groupby transform 快且直觀
                        # 或者維持原樣，但確保日期格式正確
                        df_po['pocrd_date'] = pd.to_datetime(df_po['pocrd_date']).dt.date
                        current_date = datetime.now().date()

                        # 計算 MPOCRD_MAX
                        max_dates = df_po.groupby('mpo_text')['pocrd_date'].max().rename('MPOCRD_MAX')
                        df_po = df_po.merge(max_dates, on='mpo_text', how='left')

                        # 過濾過期訂單
                        df_po = df_po[df_po['MPOCRD_MAX'] > current_date]
                        print(f'po 數量: {len(df_po)}')

                    # 3. Price (Style_FOBIE)
                    # 優化：警告！ objects.all() 會載入整張表。
                    # 如果 Style_FOBIE 有 season_text 欄位，務必加上 filter。
                    # 假設沒有 season 欄位，則保持現狀，但這是效能瓶頸。
                    # df_price = pd.DataFrame.from_records(Style_FOBIE.objects.filter(season_text__in=season_list).values())
                    df_price = pd.DataFrame.from_records(Style_FOBIE.objects.all().values())

                    # 4. Material  改為 FCS 直接從POLIST 取得，雙重驗證，如果有的話
                    df_Material_set = pd.DataFrame.from_records(
                        Material_set.objects.filter(season_text__in=season_list).values()
                    )



                    # 5. ERP Style
                    # 使用 distinct 減少重複資料傳輸
                    df_erp_style_fty = pd.DataFrame.from_records(
                        Style_fty_ERP.objects.filter(
                            season_text__in=season_list,
                            proctype_text__isnull=False
                        ).values('season_text', 'ftystyle_text', 'proctype_text').distinct()
                    )
                    # Pandas 端去重
                    if not df_erp_style_fty.empty:
                        # 注意：這裡原本代碼是用 'style_text' 去重，但 values 取的是 'ftystyle_text'
                        # 請確認欄位名稱是否正確。這裡假設 'ftystyle_text' 對應 'style_text'
                        col_to_dedup = 'ftystyle_text' if 'ftystyle_text' in df_erp_style_fty.columns else 'style_text'
                        df_erp_style_fty.drop_duplicates(subset=['season_text', col_to_dedup], keep='last',
                                                         inplace=True)

                    # 6. FCS
                    df_fcs = Polist.objects.get_unplan_FORMAT('FCS', season_list)
                    df_fcs['po_type'] = 'FCS'
                    print(f'FCS 數量: {len(df_fcs)}')
                    # --- 資料處理 ---
                    df_lt = []  # 原代碼為空列表
                    df_ttl, df_polist = pygen_unplan(
                        df_plan, df_po, df_fcs, df_price, df_lt, df_Material_set, df_erp_style_fty
                    )
                    print(f'未排數量: {len(df_polist['工廠'] == faclist)}')
                    # 清理數據
                    df_polist['款號'] = df_polist['款號'].fillna('TBA').replace('', 'TBA')

                    # --- Excel 寫入優化 ---
                    # 使用 openpyxl 刪除舊 Sheet,xlsm
                    wb = load_workbook(NEW_FILENAME, keep_vba=True,
                                       keep_links=True)

                    #wb = load_workbook(NEW_FILENAME)
                    sheets_to_remove = ['PO PLAN', 'Holiday','Sewing','DAILY']
                    modified = False
                    for sheet in sheets_to_remove:
                        if sheet in wb.sheetnames:
                            del wb[sheet]
                            modified = True
                    if modified:
                        wb.save(NEW_FILENAME)
                        wb.close()  # 記得關閉

                    # 準備 Holiday 資料
                    holiday_qs = Holiday.objects.all().values_list('hdate_date', flat=True)
                    df_HD = pd.DataFrame({'Holiday': list(holiday_qs)})

                    # 使用 Pandas Append 模式寫入新 Sheet
                    with pd.ExcelWriter(NEW_FILENAME, engine="openpyxl", mode="a", if_sheet_exists="replace") as writer:
                        df_HD.to_excel(writer, sheet_name='Holiday', index=False)
                        # 只寫入該工廠的資料
                        df_polist[df_polist['工廠'] == faclist].to_excel(writer, sheet_name='PO PLAN', index=False)

                    logger.info("已更新 PO PLAN 與 Holiday")

                # --- 3. 讀取 Holiday 供 APS 使用 ---
                # 直接從資料庫讀取，比讀 Excel 快且穩定
                # datelist_vals = Holiday.objects.all().values_list('hdate_date', flat=True)
                # holidaylist = [d.strftime('%Y-%m-%d') for d in datelist_vals]

                # 若必須讀取 Excel (以確保一致性)
                df_holiday_read = pd.read_excel(NEW_FILENAME, sheet_name='Holiday')
                holidaylist = df_holiday_read['Holiday'].dt.strftime('%Y-%m-%d').tolist()
                HOLIDAYS = frozenset(holidaylist)
                # --- 4. 執行 APS ---
                fcs_aps = pd.DataFrame()
                if updateplan_bool:
                    fcs_aps = pd.DataFrame.from_records(
                        Fcs_Dialy_APS.objects.filter(prod_date__gte=cfg.START_DATE,
                                                     prod_date__lte=cfg.END_DATE, ).values('line_name',
                                                                                           'prod_date',
                                                                                           'style_text',
                                                                                           'season_text',
                                                                                           'order_id',
                                                                                           'qty_int',
                                                                                           'quantity_int',
                                                                                           'hours_used',
                                                                                           'switch_time',
                                                                                           'fty_text',
                                                                                           'buy_text',
                                                                                           'customer_text',
                                                                                           'package_text',
                                                                                           'latest_crd_date',
                                                                                           'capacity_per_hour',
                                                                                           'target_qty',
                                                                                           'days',
                                                                                           'efficiency',
                                                                                           'pcs',
                                                                                           'mpo_text',
                                                                                           'similar_text',
                                                                                           'standard_arrival_date',
                                                                                           'expected_arrival_date',
                                                                                           'target_fob',
                                                                                           'unplanned_fob',
                                                                                           'order_fob',
                                                                                           'fob_unit',
                                                                                           'crd_month',
                                                                                           'sequence'))



                APS(
                    START_DATE=firstday,
                    END_DATE=endday,
                    MAX_BATCH_SIZE=minqty,
                    POCRD_LAST_DATE=pocrd_last_date,
                    BUYDATE_LAST_DATE=buydate_last_date,
                    FILENAME=NEW_FILENAME,
                    PRE_LEADTIME=PRE_LEADTIME,
                    HOURS_PER_DAY=HOURS_PER_DAY,
                    ASCENDING=ASCENDING,
                    HOLIDAYS=HOLIDAYS,
                    MATERIAL_PRIORITY=MATERIAL_PRIORITY, #材料優先策略
                    LINES_PRIORITY=LINES_PRIORITY,#全局產線優先策略
                    PRI_CRD_DAY=PRI_CRD_DAY,
                    OPTIMIZE=optimize_bool,
                    FCSAPS=fcs_aps
                )

                #某個 LINE → STYLE 組合的優先級
                #ASCENDING：該 LINE 的排程方向

                # --- 5. 更新 FileField ---

                print('NEW_FILENAME:', NEW_FILENAME)
                if os.path.exists(NEW_FILENAME):
                    with open(NEW_FILENAME, 'rb') as f:
                        # 重新獲取實例以避免並發問題，或者直接使用 e
                        # instance = APS_File.objects.get(pk=e.pk)
                        filename = default_storage.get_valid_name(os.path.basename(f.name))
                        # save() 會自動更新 instance 並保存到 DB
                        e.F_file.save(filename, ContentFile(f.read()))

                processed_count += 1

            # except Exception as e:
            #     msg = f"處理 ID {e.pk} 時發生未預期錯誤: {str(e)}"
            #     logger.error(msg, exc_info=True)
            #     error_logs.append(msg)

        # --- 計算耗時 ---
        end_time = time.perf_counter()
        execution_time = end_time - start_time

        # --- 構建回傳訊息 ---
        if error_logs:
            error_html = "<br>".join(error_logs)
            msg = f"<h1>完成 (部分失敗)</h1><p>耗時: {execution_time}</p><p>成功: {processed_count} 筆</p><hr><p style='color:red'>{error_html}</p>"
        else:
            modeladmin.message_user(
                request,
                f'UPDATE 完成，成功更新 {processed_count} 筆排程,耗時: {execution_time}。',
            )
            # msg = f"<h1>完成</h1><p>耗時: {execution_time}</p><p>成功更新 {processed_count} 筆排程</p>"


        # return HttpResponse(msg)
    @admin.action(description='上傳中排表')
    def UPLOAD(modeladmin, request, queryset):
        for e in queryset:
            try:
                FILENAME = e.F_file.path
                HOURS_PER_DAY = e.hours_per_day_int
                df_holiday_read = pd.read_excel(FILENAME, sheet_name='Holiday')
                holidaylist = df_holiday_read['Holiday'].dt.strftime('%Y-%m-%d').tolist()
                HOLIDAYS = frozenset(holidaylist)
                # NEW_FILENAME = add_incremental_number(FILENAME)
                firstday = pd.to_datetime(e.planstart_date)
                df_plan=generate_daily_schedule(START_DATE=firstday, FILENAME=FILENAME,HOURS_PER_DAY=HOURS_PER_DAY,HOLIDAYS=HOLIDAYS)

                df_plan=df_plan[(df_plan['quantity']>0) & (df_plan['班組']!='unplan')]
                fac = df_plan['工廠'].unique()
                # 全部刪除 ALL
                del_obj = Fcs_Dialy.objects.filter(fty_text__in=fac)
                del_obj.delete()
                df_plan = df_plan.fillna(0)
                df_records = df_plan.to_dict('records')
                model_instances = [Fcs_Dialy(
                    group_text=record['班組'],
                    style_text=record['款號'],
                    Similar_text=record['同款'],
                    buy_text=record['BUY'],
                    mpo_text=record['MPO'],
                    customer_text=record['客戶'],
                    season_text=record['季節'],
                    prod_date=record['date'],
                    qty_int=int(record['quantity']),
                    pocrd_date=record['最新交期'],
                    fty_text=record['工廠'],
                    pmon_str='{:%Y%m}'.format(record['date']),
                    lt_decimal=record['目標數']*record['效率']/record['quantity'],
                    fob_float=record['FOBUNIT'],
                    ie_float=0,
                    fobamt_float=record['quantity']*record['FOBUNIT'],
                    ieamt_float=0,
                    planno1_int=0,
                    planno2_int=0,
                    dailyqty_int=record['目標數'],

                ) for record in df_records]
                # model_instances.save()
                Fcs_Dialy.objects.bulk_create(model_instances, ignore_conflicts=True)
                modeladmin.message_user(
                    request,
                    f'已經中排表（Fcs_Dialy），可以查詢報表。',
                )
            except Exception as exc:
                msg = f"處理 ID {e.pk} 時發生未預期錯誤: {str(exc)}"
                logger.error(msg, exc_info=True)
    @admin.action(description='鎖定組款')
    def LOCK_STYLE_GROUP(modeladmin, request, queryset):
        for e in queryset:
            try:
                print(f'開始列新FCS APS')
                FILENAME = e.F_file.path
                HOURS_PER_DAY = e.hours_per_day_int

                df_holiday_read = pd.read_excel(FILENAME, sheet_name='Holiday')
                holidaylist = df_holiday_read['Holiday'].dt.strftime('%Y-%m-%d').tolist()
                HOLIDAYS = frozenset(holidaylist)

                firstday = pd.to_datetime(e.planstart_date)

                df_plan = generate_daily_schedule(START_DATE=firstday, FILENAME=FILENAME,
                    HOURS_PER_DAY=HOURS_PER_DAY, HOLIDAYS=HOLIDAYS)
                #去掉BLANK
                df_plan = df_plan[~df_plan['款號'].isin(['START', 'BLANK'])].copy()

                # 只保留真正已排的資料
                df_plan = df_plan[(df_plan['quantity'] > 0) & (df_plan['班組'] != 'unplan')].copy()
                # ====================================================
                # 排程順序
                # 同一 LINE + 日期，保留原 df_plan 順序
                # ====================================================
                df_plan['sequence'] = (df_plan.groupby(['班組', 'date']).cumcount() + 1)

                # ====================================================
                # NaN
                # ====================================================
                # ====================================================
                # NaN
                # 數值欄位補 0，文字欄位補空字串
                # ====================================================
                numeric_cols = ['quantity', 'capacity_per_hour', '目標數', '天數', '效率', '件數',
                    '已排數量', '目標FOB', '未排FOB', '訂單FOB', 'FOBUNIT', 'hours_used',
                    'switch_time', ]

                for col in numeric_cols:
                    if col in df_plan.columns:
                        df_plan[col] = pd.to_numeric(df_plan[col], errors='coerce', ).fillna(0)

                text_cols = ['班組', '款號', 'BUY', '客戶', '季節', '配套期', '工廠', 'MPO', '同款',
                    '交期年月', 'order_id', '標准到廠期']

                for col in text_cols:
                    if col in df_plan.columns:
                        df_plan[col] = df_plan[col].fillna('').astype(str)


                df_records = df_plan.to_dict('records')

                model_instances = []
                if e.updatepo_bool:
                    # Fcs_Dialy_APS.objects.filter(fty_text=e.fty_text).delete()
                    # modeladmin.message_user(request,
                    #                         f'{e.fty_text}的款組排表（Fcs_Dialy_APS）已經清空。', )

                    # ====================================================
                    # 寫入 Fcs_Dialy_APS
                    # ====================================================
                    # ====================================================
                    # 刪除這次 LINE 原來的 APS 排程
                    # ====================================================


                    Fcs_Dialy_APS.objects.filter(line_name__in=df_plan['班組'].dropna().unique(),).delete()
                        # prod_date__gte=firstday.date(), ).delete()
                    for record in df_records:
                        model_instances.append(Fcs_Dialy_APS(fty_text=str(record.get('工廠', '')),
                            season_text=str(record.get('季節', '')),
                            line_name=str(record.get('班組', '')),
                            prod_date=pd.to_datetime(record['date']).date(),
                            sequence=int(record.get('sequence', 0)),
                            style_text=str(record.get('款號', '')),
                            similar_text=str(record.get('同款', '')),
                            order_id=str(record.get('order_id', '')),
                            quantity_int=int(record.get('quantity', 0)),
                            qty_int=int(record.get('已排數量', 0)),
                            capacity_per_hour=float(record.get('capacity_per_hour', 0)),
                            target_qty=float(record.get('目標數', 0)),
                            days=float(record.get('天數', 0)), efficiency=float(record.get('效率', 0)),
                            pcs=float(record.get('件數', 0)), buy_text=str(record.get('BUY', '')),
                            customer_text=str(record.get('客戶', '')),
                            package_text=str(record.get('配套期', '')),
                            latest_crd_date=(
                                pd.to_datetime(record.get('最新交期'),
                                               errors='coerce').date() if pd.notna(
                                    pd.to_datetime(record.get('最新交期'),
                                                   errors='coerce')) else pd.Timestamp(
                                    '2099-12-31').date()),
                            mpo_text=str(record.get('MPO', '')),
                            standard_arrival_date=(
                                pd.to_datetime(record.get('標准到廠期'),
                                               errors='coerce').date() if pd.notna(
                                    pd.to_datetime(record.get('標准到廠期'),
                                                   errors='coerce')) else pd.Timestamp(
                                    '2099-12-31').date()),
                            expected_arrival_date=str(
                             record.get('預計到廠期', '')),
                            target_fob=float(record.get('FOBUNIT', 0)*record.get('quantity', 0)),
                            unplanned_fob=float(record.get('未排FOB', 0)),
                            order_fob=float(record.get('訂單FOB', 0)),
                            fob_unit=float(record.get('FOBUNIT', 0)),
                            crd_month=str(record.get('交期年月', '')),
                            hours_used=float(record.get('hours_used', 0)),
                            switch_time=float(record.get('switch_time', 0)), ))

                    Fcs_Dialy_APS.objects.bulk_create(model_instances, batch_size=1000, )
                else:
                    Fcs_Dialy.objects.filter(group_text__in=df_plan['班組'].dropna().unique(),).delete()
                    model_instances = [
                        Fcs_Dialy(group_text=str(record.get('班組', '')), style_text=str(record.get('款號', '')),
                            Similar_text=str(record.get('同款', '')), buy_text='',
                            mpo_text=str(record.get('MPO', '')), customer_text=str(record.get('客戶', '')),
                            season_text=str(record.get('季節', '')), prod_date=record['date'],
                            qty_int=int(record['quantity']), pocrd_date=pd.to_datetime(record['date']).date(),
                            fty_text=str(record.get('工廠', '')), pmon_str='{:%Y%m}'.format(pd.to_datetime(record['date']).date()),
                            lt_decimal=float(record.get('目標數', 0)),#record['目標數'] * record['效率'] / record['quantity'],
                            fob_float=float(record.get('FOBUNIT', 0)),ie_float=0,
                            fobamt_float=float(record.get('FOBUNIT', 0)*record.get('quantity', 0)), ieamt_float=0,
                            planno1_int=0, planno2_int=0, dailyqty_int=float(record.get('目標數', 0)), ) for
                        record in df_records]

                    Fcs_Dialy.objects.bulk_create(model_instances, ignore_conflicts=True)

                modeladmin.message_user(
                    request,
                    f'{e.fty_text},{e.updatepo_bool}已經上傳，可以選擇不重排，填入空檔。',
                )
            except Exception as exc:
                msg = (f"處理 ID {e.pk} 時發生未預期錯誤: "
                       f"{str(exc)}")
                logger.error(msg, exc_info=True)
class Material_ltAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Material_lt._meta.get_fields()]
    search_fields = ('mpo_text', 'style_text')  # 需要指明外鍵的字段
    list_filter = ('fty_text', 'customer_text', 'buy_text', 'predays_int', 'season_text',)
    list_editable = ('Material_text',)
    date_hierarchy = 'prod_date'
    actions = ['update_plan', 'update_lt', 'plan_trace']

    @admin.action(description='trace', permissions=['delete'])
    def plan_trace(modeladmin, request, queryset):
        for e in queryset:
            Material_trace.objects.create(
                customer_text=e.customer_text,
                buy_text=e.buy_text,
                style_text=e.style_text,
                mpo_text=e.mpo_text,
                buy_date=e.buy_date,
                fty_text=e.fty_text,
                group_text=e.group_text,
                poqty_int=e.poqty_int,
                predays_int=e.predays_int,
                prod_date=e.prod_date,
                Material_date=e.Material_date,
                MaterialPO_date=e.MaterialPO_date,
                Material_text=e.Material_text)

    @admin.action(description='update plan', permissions=['delete'])
    def update_plan(modeladmin, request, queryset):
        queryset.update(prod_date=Subquery(
            Plan_erp.objects.filter(mpo_text=OuterRef('mpo_text')).values(
                'mpo_text', ).annotate(prod_date=Min("plandate_date")).values('prod_date')[:1]))
        queryset.update(fty_text=Subquery(
            Style_fty.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'factoryname_text')[:1]))
        queryset.update(group_text=Subquery(
            Plan_erp.objects.filter(mpo_text=OuterRef('mpo_text')).values(
                'mpo_text', 'group_text').annotate(prod_date=Min("plandate_date")).values('group_text')[:1]))
        for e in queryset:
            e.save()

    # ,season_text=OuterRef('season_text')

    @admin.action(description='update lt', permissions=['delete'])
    def update_lt(modeladmin, request, queryset):
        queryset.update(Lt_int=Subquery(
            Style_lt.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'Lt_int')[:1]))
        queryset.filter(Lt_int=None).update(Lt_int=90)

        # queryset.update(Material_date=timedelta(days=1)*F('Lt_int') + F('buy_date'))
        # queryset.update(Material_date=DateAdd('buy_date','Lt_int'))
        queryset.update(TransitTime_int=Subquery(
            Style_lt.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'TransitTime_int')[:1]))
        queryset.update(Longvendor_itext=Subquery(
            Style_lt.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'Longvendor_itext')[:1]))
        queryset.update(Longitem_text=Subquery(
            Style_lt.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'Longitem_text')[:1]))
        queryset.update(Mainvendor_text=Subquery(
            Style_lt.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'Mainvendor_text')[:1]))
        queryset.update(Mainitem_text=Subquery(
            Style_lt.objects.filter(style_text=OuterRef('style_text'), season_text=OuterRef('season_text')).values(
                'Mainitem_text')[:1]))
        queryset.update(MaterialF_date=Subquery(
            Material_status.objects.filter(mpo_text=OuterRef('mpo_text')).values(
                'lastpi_date')[:1]))
        for e in queryset:
            e.save()


class Material_setAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Material_set._meta.get_fields()]
    search_fields = ('mpo_text', 'style_text')  # 需要指明外鍵的字段
    list_filter = ('fty_text', 'customer_text', 'buy_text', 'Fpredays_int', 'season_text',)
    list_editable = ('Material_text',)
    date_hierarchy = 'prod_date'


class Material_statusAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Material_status._meta.get_fields()]
    search_fields = ('mpo_text', 'style_text')  # 需要指明外鍵的字段
    list_filter = ('buy_text',)


# class Material_detailAdmin(ImportExportModelAdmin, admin.ModelAdmin):
#     list_display = [field.name for field in Material_detail._meta.get_fields()]
#     search_fields = ('mpo_text', 'style_text')  # 需要指明外鍵的字段
#     list_filter = ('buy_text',)

class Material_traceAdmin(admin.ModelAdmin):
    list_display = [field.name for field in Material_trace._meta.get_fields()]
    # (        'season_text', 'mpo_text', 'style_text', 'Lt_int', 'Material_date', 'prod_date', 'buy_text', 'buy_date')
    search_fields = ('mpo_text', 'style_text')  # 需要指明外鍵的字段
    list_filter = ('fty_text', 'customer_text', 'buy_text')
    list_editable = ('used_bool', 'trace_date', 'Material_text',)

    # actions = ['draw_prize']
    # def draw_prize(self, request, queryset):
    #     pass
    # draw_prize.short_description = '开始抽奖'
    # draw_prize.type = 'warning'
    # draw_prize.confirm = '确认即开始抽奖并发送中奖通知'

    def get_queryset(self, request):
        return Material_trace.objects.filter(used_bool=False)


class Notes_traceAdmin(admin.ModelAdmin):
    list_display = ('subject_text', 'trace_date', 'incharge_user', 'incharged_text', 'owner',
                    'repeat_text', 'used_bool')
    search_fields = ('subject_text', 'desc_text')  # 需要指明外鍵的字段

    def get_queryset(self, request):
        return Notes_trace.objects.visible_to(request.user).filter(used_bool=False)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.owner = request.user
        if not note_is_manager(request.user) and (not change or 'incharge_user' in form.changed_data):
            obj.incharge_user = request.user
        closing = change and obj.used_bool and 'used_bool' in form.changed_data
        super().save_model(request, obj, form, change)
        if closing:
            obj.create_next()


class Notes_payableAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Notes_payable._meta.get_fields()]
    search_fields = ('buy_text', 'style_text', 'mpo_text',)


class Vendor_areaAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Vendor_area._meta.get_fields()]
    search_fields = ('vendor_text',)
    list_editable = ('memo_text',)


class GroupAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = ('name', 'dept_text', 'memo_text', 'catolog_text', 'sunriseline_text')
    search_fields = ('dept_text',)
    list_editable = ('memo_text',)
    list_filter = ('catolog_text', 'dept_text',)
    ordering = ('name',)
    formfield_overrides = {
        models.TextField: {'widget': Textarea(attrs={'rows': 2, 'cols': 120})},
    }


class Group_planResource(resources.ModelResource):
    mon_text = fields.Field(column_name='mon_text', attribute='mon_text')
    name = fields.Field(column_name='name', attribute='name')

    class Meta:
        model = Group_plan
        skip_unchanged = True  # 是否跳过的记录出现在导入结果对象
        report_skipped = False  # 所有记录将被导入
        exclude = ('id',)
        import_id_fields = ('mon_text', 'name')


class Group_plandmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = Group_planResource
    list_display = [field.name for field in Group_plan._meta.get_fields()]
    search_fields = ('mon_text',)
    list_filter = ('mon_text',)


# class Area_shipmentAdmin(ImportExportModelAdmin, admin.ModelAdmin):
#     list_display = [field.name for field in Area_shipment._meta.get_fields()]
#     search_fields = ('area_text',)
class EventsAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Events._meta.get_fields()]


class Group_worktimeAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Group_worktime._meta.get_fields()]
    list_filter = ('mon_text',)
    list_display_links = ('name',)


class Group_kpiAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in Group_kpi._meta.get_fields()]
    list_filter = ('mon_text',)
    list_display_links = ('name',)


class MAYRAP_IEAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in MAYRAP_IE._meta.get_fields()]
    list_filter = ('machine_text',)
    list_display_links = ('style_text',)
    search_fields = ('style_text',)


class DOWNPORTAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in DOWNPORT._meta.get_fields()]
    list_filter = ('season_text', 'isdown_bool', 'item_text',)
    list_display_links = ('style_text',)
    search_fields = ('style_text',)


# class ClassificationAdmin(admin.ModelAdmin):v
#     list_display = [field.name for field in Classification._meta.get_fields()]
class TagAdmin(admin.ModelAdmin):
    list_display = ('id', 'name')


class partsAdmin(admin.ModelAdmin):
    list_display = [field.name for field in parts._meta.get_fields()]


class sizesAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    list_display = [field.name for field in sizes._meta.get_fields()]


class ITEM_typeAdmin(admin.ModelAdmin):
    list_display = ('name',)


class ITEM_PICAdmin(admin.ModelAdmin):
    list_display_links = ('item_text',)  # , 'image_tag',)
    search_fields = ('item_text',)
    list_display = (
        'image_tag', 'photo', 'item_text', 'itemtype_text', 'desc_text')


class Style_fty_ERPAdmin(admin.ModelAdmin):
    list_display = [field.name for field in Style_fty_ERP._meta.get_fields()]
    list_filter = ('season_text', 'customer_text',)
    list_display_links = ('style_text',)
    search_fields = ('style_text', 'Similar_text', 'basestyle_text')
    actions = ['update_BACE_PROC', ]

    @admin.action(description='update BASE&PROC')
    def update_BACE_PROC(modeladmin, request, queryset):
        # 因為 ERP 有很多 A,B,C，所以最好只選 NIK，也不包括 FAN
        style_type_map = {'羽绒': '羽絨', '棉衣': '棉衣', '上衣': '上衣', '裤子': '褲子', '仿绒': '仿絨',
            '防水': '防水', '防水Goretex': '防水', '防水羽绒': '防水羽絨', '帽子': '帽子', }

        for e in queryset:
            print(e.season_text, e.style_text)

            if e.proctype_text is None:
                continue

            update_data = {'proctype_text': e.proctype_text, }

            # BASestyle
            if e.basestyle_text:
                update_data['basestyle_text'] = e.basestyle_text
            elif e.Similar_text:
                update_data['basestyle_text'] = e.Similar_text[:20]

            # STYLE TYPE
            raw_style_type = (e.style_type_text or '').strip()
            style_type = style_type_map.get(raw_style_type, 'TBA')
            update_data['style_type_text_id'] = style_type

            # GORETEX
            if 'GORE' in raw_style_type.upper():
                update_data['series_text'] = 'GORETEX'

            # 一次 UPDATE
            Style_fty.objects.filter(season_text=e.season_text, style_text=e.ftystyle_text).update(**update_data)

        modeladmin.message_user(request, 'UPDATE 完成')




class LOG_FileAdmin(admin.ModelAdmin):
    list_display = ('catalog_text', 'memo_text', 'para1', 'F_file', 'log_date')
    list_filter = ('catalog_text', 'log_date')  # 用DELETE PERMISSION
    list_display_links = ('memo_text',)
    actions = ['update_balance', 'output1', 'output2', 'PLAN']

    @admin.action(description='update BALANCE')
    def update_balance(modeladmin, request, queryset):
        for e in queryset:
            if e.memo_text == 'BALANCE CAPACITY':
                FILENAME = e.F_file.path
                NEW_FILENAME = add_incremental_number(FILENAME)
                try:
                    shutil.copy2(FILENAME, NEW_FILENAME)  # copy2 保留元数据
                    print(f"文件从 {FILENAME} 复制到 {NEW_FILENAME} 成功！")
                except FileNotFoundError:
                    print("源文件不存在！")
                except PermissionError:
                    print("没有权限复制文件！")
                except Exception as e:
                    print(f"复制文件时出错：{e}")

                from django.db.models import F, OuterRef, Subquery
                style_qs = Style_fty.objects.filter(season_text=OuterRef('sea_text'),
                    style_text=OuterRef('style_text'), )

                base_qs = (Polist.objects.filter(poqty_int__gt=0).annotate(
                    factoryname_text=Subquery(style_qs.values('factoryname_text')[:1]),
                    styletype=Subquery(style_qs.values('style_type_text')[:1]),
                    proctype_text=Subquery(style_qs.values('proctype_text')[:1]),
                    Similar_text=Subquery(style_qs.values('Similar_text')[:1]),
                    series_txt=Subquery(style_qs.values('series_text')[:1]),
                    schcode_text=Subquery(style_qs.values('schcode_text')[:1]), PRICE=F('fob_dec'),
                    AMT=F('amt_dec'), ))
                valuelist = ["bulk_text", "series_txt", "planfty_text", "customer_text", "sea_text",
                             "style_text", "Similar_text", "buy_text","crd_date",  "styletype",
                             "proctype_text", "crdmon_text", "poqty_int", "AMT","PRICE","buy_date",
                              ]
                base_qs = (base_qs.values('id', *valuelist).order_by('bulk_text'))
                UPDATE_BALANCE(NEW_FILENAME, base_qs, 'polist', valuelist)

                target_date = date.today().replace(day=1)
                print(f'target_date: {target_date}')
                done_qs = (PO_prog_cal.objects.filter(section_text='E1M',crd_date__gte=target_date,
                                                 ftyarea_text='PKI').exclude(
                    Q(ftyname_text='OM') | Q(shipmode_text='SB') | Q(
                        buy_text__contains='S')).values("cus_text", "sea_text", "buy_text",
                                                        "style_text", "crdmon_text", "crd_date",
                                                        "shipmode_text", "fty_text", "poqty_int",
                                                        "qty_int", "qc_int","qcamt_float",
                                                        "ftyname_text", "ftystyle_text",
                                                        "ftyarea_text", "prd_f_int","qcok_text").order_by(
                    "crd_date"))

                valuelist = ["ftyname_text", "ftystyle_text", "ftyarea_text", "cus_text",
                             "sea_text", "buy_text", "style_text", "crdmon_text", "crd_date",
                             "shipmode_text", "fty_text", "poqty_int", "qty_int", "qc_int",
                             "qcamt_float", "prd_f_int", "qcok_text"]
                done_qs = (done_qs.values('id', *valuelist).order_by('ftyname_text'))
                UPDATE_BALANCE(NEW_FILENAME, done_qs, 'podone', valuelist)

                print('NEW_FILENAME:', NEW_FILENAME)
                if os.path.exists(NEW_FILENAME):
                    with open(NEW_FILENAME, 'rb') as f:
                        instance = LOG_File.objects.get(pk=e.pk)
                        filename = default_storage.get_valid_name(os.path.basename(f.name))
                        instance.F_file.save(filename, ContentFile(f.read()))

                # e.save()  # 保存到数据库
                response = HttpResponse('<h1>完成</h1>')
                return response
            else:
                response = HttpResponse('<h1>不是天地表O</h1>')
                return response

    @admin.action(description='update 比较同款')
    def output2(modeladmin, request, queryset):
        for e in queryset:
            if e.memo_text == 'SAME STYLE OUTPUT2':
                FILENAME = e.F_file.path
                NEW_FILENAME = add_incremental_number(FILENAME)
                try:
                    shutil.copy2(FILENAME, NEW_FILENAME)  # copy2 保留元数据
                    print(f"文件从 {FILENAME} 复制到 {NEW_FILENAME} 成功！")
                except FileNotFoundError:
                    print("源文件不存在！")
                except PermissionError:
                    print("没有权限复制文件！")
                except Exception as e:
                    print(f"复制文件时出错：{e}")

                base_qs = DialyFob.objects.filter(Q(hour_int__gt=0),
                                                  Q(style_text__in=e.para1.split(",")),
                                                  Q(prod_date__gte=datetime.strptime(e.para2, '%Y/%m/%d'),
                                                    ), ).values('group_text', 'prod_date').annotate(
                    FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"),
                    HRS=Sum("hour_int"), CMT_H=Sum("cmt_float") / Sum("hour_int"),
                    WK=Avg("sewingworker_int"), WKHRS=Sum(0),
                    WKRATE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum(
                        'wkhour_float'))

                # 目標
                base_mt = Plan_erp.objects.filter(Q(ftystyle_text__in=e.para1.split(",")),
                                                  Q(plandate_date__gte=datetime.strptime(e.para2, '%Y/%m/%d'),
                                                    ), ).values('group_text').annotate(
                    QTY_MT=Sum('planqty_int')).values(
                    "group_text", "plandate_date", "QTY_MT", ).order_by(
                    'group_text')

                df = pd.DataFrame.from_records(base_qs)
                df['DAY'] = 1 * (df['group_text'] == df['group_text'].shift(1))
                df['DAY'] = df.groupby('group_text')['DAY'].transform('cumsum') + 1

                df_mt = pd.DataFrame.from_records(base_mt)
                df = pd.merge(df, df_mt, how='left', left_on=['group_text', 'prod_date'],
                              right_on=['group_text', 'plandate_date'])

                # valuelist = ["group_text", "prod_date", "DAY", "QTY", "CMT_H","QTY_MT", "style_text"]
                valuelist = ["group_text", "prod_date", "DAY", "QTY", "CMT_H", "QTY_MT", "WKRATE", "HRS"]
                df = df[valuelist]

                UPDATE_FROMSERVER(NEW_FILENAME, df, 'DATA', valuelist)
                print('NEW_FILENAME:', NEW_FILENAME)
                if os.path.exists(NEW_FILENAME):
                    with open(NEW_FILENAME, 'rb') as f:
                        instance = LOG_File.objects.get(pk=e.pk)
                        filename = default_storage.get_valid_name(os.path.basename(f.name))
                        instance.F_file.save(filename, ContentFile(f.read()))

                # e.save()  # 保存到数据库
                response = HttpResponse('<h1>完成</h1>')
                return response
            else:
                response = HttpResponse('<h1>不是天地表O</h1>')
                return response

    @admin.action(description='已經轉移到0.4 APS')
    def PLAN(modeladmin, request, queryset):
        # for e in queryset:
        #     c_pk = e.pk
        #     # print(e.pk, '1111111111111111111111111111111111111111111111111111111111111111111111')
        #     if e.memo_text == 'PLAN':
        #
        #         FILENAME = e.F_file.path
        #         para = e.para1.split(',')
        #         faclist = para[0]
        #         first_date = para[1]  # '2025-03-01
        #         update_poplan = int(e.para2)
        #         season_list = e.para3.split(',')
        #         mon_list = pd.to_datetime(first_date).strftime('%Y%m')
        #         firstday = pd.to_datetime(first_date)
        #
        #         para = e.para4.split(',')
        #         PRE_LEADTIME = int(para[0])
        #         HOURS_PER_DAY = int(para[1])
        #         ASCENDING = True if int(para[2]) == 1 else False  # 新增參數：True表示正序1，False表示倒序0
        #         MATERIAL_PRIORITY = int(para[3])
        #
        #         NEW_FILENAME = add_incremental_number(FILENAME)
        #         print(f'APS NEW FILENAME:{NEW_FILENAME}')
        #
        #         try:
        #             shutil.copy2(FILENAME, NEW_FILENAME)  # copy2 保留元数据
        #             print(f"文件从 {FILENAME} 复制到 {NEW_FILENAME} 成功！")
        #         except FileNotFoundError:
        #             print("源文件不存在！")
        #         except PermissionError:
        #             print("没有权限复制文件！")
        #         except Exception as e:
        #             print(f"复制文件时出错：{e}")
        #
        #         # 接資料 ###############################################3333
        #         if update_poplan == 1:
        #             logger.info(f"開始更新: PO PLAN")
        #             # df_polist=pd.DataFrame()
        #             PO_erp_column_names = [field.name for field in PO_erp._meta.fields]
        #             Style_fty_ERP_column_names = [field.name for field in Style_fty_ERP._meta.fields]
        #             Fcs_Dialy_column_names = [field.name for field in Fcs_Dialy._meta.fields]
        #             Style_FOBIE_column_names = [field.name for field in Style_FOBIE._meta.fields]
        #             Material_set_column_names = [field.name for field in Material_set._meta.fields]
        #             Plan_erp_column_names = [field.name for field in Plan_erp._meta.fields]
        #
        #             df_plan = pd.DataFrame.from_records(Plan_erp.objects.filter(plandate_date__lt=firstday).values(),
        #                                                     columns=Plan_erp_column_names)
        #             # df_plan = pd.DataFrame.from_records(Fcs_Dialy.objects.filter(mpo_text='').values(),
        #             #                                     columns=Fcs_Dialy_column_names)
        #             # df_plan.reset_index(drop=True, inplace=True)
        #             #
        #             # df_erp_plan.reset_index(drop=True, inplace=True)
        #             # df_plan = pd.concat([df_plan, df_erp_plan], ignore_index=True)
        #
        #             df_po = pd.DataFrame.from_records(
        #                 PO_erp.objects.filter(season_text__in=season_list, ftyname_text__in=faclist).values(),
        #                 columns=PO_erp_column_names)  # 要排除CANcEL 訂單
        #             df_po['MPOCRD_MAX'] = df_po.groupby('mpo_text')['pocrd_date'].transform('max')
        #             df_po = df_po[df_po['MPOCRD_MAX'] > datetime.now().date()]  # 取MPO 未過期
        #
        #             # SEASON_TEXT 沒有ID
        #
        #             df_price = pd.DataFrame.from_records(Style_FOBIE.objects.all().values())
        #
        #             df_lt = []
        #             df_Material_set = pd.DataFrame.from_records(
        #                 Material_set.objects.filter(season_text__in=season_list).values(),
        #                 columns=Material_set_column_names)
        #             df_erp_style_fty = pd.DataFrame.from_records(
        #                 Style_fty_ERP.objects.filter(season_text__in=season_list, proctype_text__isnull=False).values(
        #                     'season_text', 'ftystyle_text',
        #                     'proctype_text').distinct(), columns=Style_fty_ERP_column_names)
        #             df_erp_style_fty = df_erp_style_fty.drop_duplicates(subset=['season_text', 'style_text', ],
        #                                                                 keep='last')
        #
        #             df_fcs = Polist.objects.get_unplan_FORMAT('FCS', season_list)  # 直接返回了df
        #             df_fcs['po_type'] = 'FCS'
        #             #######################################################################3
        #
        #             df_ttl, df_polist = pygen_unplan(df_plan, df_po, df_fcs, df_price, df_lt, df_Material_set,
        #                                              df_erp_style_fty)
        #             #df_polist = df_polist[df_polist['最新交期'] >= firstday]
        #
        #             df_polist['款號'].fillna('TBA', inplace=True)
        #             df_polist['款號'] = df_polist['款號'].apply(lambda s: 'TBA' if s == '' else s)
        #
        #             book = load_workbook(NEW_FILENAME)
        #             for sheet in ['PO PLAN', 'Holiday']:
        #                 if sheet in book.sheetnames:
        #                     book.remove(book[sheet])
        #                     book.save(NEW_FILENAME)
        #                     logger.info(f"已刪除工作表: {sheet}")
        #
        #             df_HD = pd.DataFrame.from_records(list(Holiday.objects.all().values('hdate_date')))
        #             df_HD.rename(columns={'hdate_date': 'Holiday'}, inplace=True)
        #             with pd.ExcelWriter(NEW_FILENAME, engine="openpyxl", mode="a") as writer:
        #                 df_HD.to_excel(writer, sheet_name='Holiday', index=False)
        #                 df_polist[df_polist['工廠'] == faclist].to_excel(writer, sheet_name='PO PLAN', index=False)
        #
        #             logger.info(f"已經更新 PO PLAN")
        #         ###############################################################################
        #         # datelist = Holiday.objects.all().values('hdate_date').values_list('hdate_date', flat=True)
        #         datelist = pd.read_excel(NEW_FILENAME, sheet_name='Holiday', header=0,
        #                                  index_col=None)  # , converters={'Holiday': datetime,})  # keep_default_na=False
        #         holidaylist = [d.strftime('%Y-%m-%d') for d in datelist['Holiday']]
        #         print(holidaylist)
        #         HOLIDAYS = frozenset(holidaylist)  # 使用frozenset提高查找效率
        #
        #         APS(START_DATE=firstday, FILENAME=NEW_FILENAME, PRE_LEADTIME=PRE_LEADTIME, HOURS_PER_DAY=HOURS_PER_DAY,
        #             ASCENDING=ASCENDING,
        #             HOLIDAYS=HOLIDAYS, MATERIAL_PRIORITY=MATERIAL_PRIORITY)
        #
        #         print('NEW_FILENAME:',NEW_FILENAME)
        #         if os.path.exists(NEW_FILENAME):
        #             with open(NEW_FILENAME, 'rb') as f:
        #                 instance = LOG_File.objects.get(pk=e.pk)
        #                 filename = default_storage.get_valid_name(os.path.basename(f.name))
        #                 instance.F_file.savefilename, ContentFile(f.read()))
        #
        #
        #         response = HttpResponse('<h1>完成</h1>')
        #         return response
        #     else:
        #         response = HttpResponse('<h1>不是天地表O</h1>')
        #         return response
        messages.success(request, f"已完成。")
        # return response


admin.site.register(APS_File, APS_FileAdmin)
admin.site.register(sizes, sizesAdmin)
admin.site.register(parts, partsAdmin)
admin.site.register(Holiday, HolidayAdmin)
admin.site.register(Customer)
admin.site.register(Factory)
admin.site.register(work_area)
admin.site.register(major_section)
admin.site.register(UploadFile)
admin.site.register(Group, GroupAdmin)
admin.site.register(Group_worktime, Group_worktimeAdmin)
admin.site.register(Group_kpi, Group_kpiAdmin)
admin.site.register(Group_plan, Group_plandmin)
admin.site.register(Season)
admin.site.register(Styletype)
admin.site.register(Basedata, BasedataAdmin)
admin.site.register(Style_fty, Style_ftyAdmin)
admin.site.register(Style_FOBIE, Style_FOBAdmin)
admin.site.register(MAYRAP_IE, MAYRAP_IEAdmin)
admin.site.register(DOWNPORT, DOWNPORTAdmin)
admin.site.register(Style_lt, Style_ltAdmin)
admin.site.register(BUY_fty, BUY_ftyAdmin)

# admin.site.register(Classification,ClassificationAdmin)
admin.site.register(Tag, TagAdmin)
admin.site.register(SECTION, SECTIONAdmin)

admin.site.register(Video, VideoAdmin)
admin.site.register(LOG_File, LOG_FileAdmin)
# admin.site.register(Material_lt, Material_ltAdmin)
admin.site.register(Material_set, Material_setAdmin)
# admin.site.register(Material_status, Material_statusAdmin)
# admin.site.register(Material_detail, Material_detailAdmin)
# admin.site.register(Material_trace, Material_traceAdmin)
admin.site.register(Notes_trace, Notes_traceAdmin)
# admin.site.register(Notes_payable, Notes_payableAdmin)
# admin.site.register(Vendor_area, Vendor_areaAdmin)
# admin.site.register(Area_shipment, Area_shipmentAdmin)
admin.site.register(Events, EventsAdmin)
admin.site.register(Style_fty_ERP, Style_fty_ERPAdmin)
admin.site.register(ITEM_type, ITEM_typeAdmin)
admin.site.register(ITEM_PIC, ITEM_PICAdmin)
