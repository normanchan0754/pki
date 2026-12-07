from ..myunit import *  # 引入自已的函数
from django.db import models
from ..models.models_base import Style_fty,KANBAN
from datetime import datetime
from django.utils.html import format_html
# from django.contrib.postgres.fields import ArrayField
# from multiselectfield import MultiSelectField

class proscheduleManager(models.Manager):
    def get_Planno_exit(self,fac):
        df = pd.DataFrame.from_records(
            # self.filter(plandate_date__gte=datetime.today(),).values())
            self.all().values())
        return df

    def myupdate_prosch(self,newplannolist):
        # print('ooooooooooooooooooooooooook')
        # start_date=datetime(2021, 11, 1)
        data = self.filter(plangroupno_text__in=newplannolist)
        df_stylesch = pd.DataFrame.from_records(
            styleschedule.objects.all().values())
        df_stylefty = pd.DataFrame.from_records(
            Style_fty.objects.all().values('style_text','schcode_text','proctype_text',))
        df_stylesch = pd.merge(df_stylefty, df_stylesch, how='left', on='schcode_text')
        for row in data:
            styleno = row.style_text.replace(' ', '').split('-').pop(0)
            df1 = df_stylesch.loc[df_stylesch['style_text'] == styleno]
            row.proctype_text=df1['proctype_text'].values[0]
            f1 = -df1['f1_int'].values[0]
            f2 = -df1['f2_int'].values[0]
            f3 = -df1['f3_int'].values[0]
            f4 = -df1['f4_int'].values[0]
            f5 = -df1['f5_int'].values[0]
            f6 = -df1['f6_int'].values[0]
            f7 = -df1['f7_int'].values[0]
            f8 = -df1['f8_int'].values[0]
            f9 = -df1['f9_int'].values[0]
            f10 = -df1['f10_int'].values[0]
            f11 = -df1['f11_int'].values[0]
            # if len(df1)>0:
            #     f1 = df1.values[0]
            # else:
            #     f1 = 0
            # row.f1_plan_date = row.plandate_date - timedelta(days=8)
            row.f1_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f1, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f2_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f2, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f3_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f3, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f4_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f4, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f5_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f5, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f6_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f6, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f7_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f7, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f8_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f8, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f9_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f9, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f10_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f10, roll='forward',
                                                weekmask='1111110').astype(datetime)
            row.f11_plan_date = np.busday_offset(row.plandate_date.strftime('%Y-%m-%d'), f11, roll='forward',
                                                weekmask='1111110').astype(datetime)

            # print(styleno,row.f1_plan_date,row.plandate_date,f1)
            # print(row)
            row.save()

        return True



def isdelay(t1,t2):
    if pd.isnull(t1):
        return False
    else:
        if pd.isnull(t2) & (t1 < datetime.today().date()):
            delay = True
        elif (not pd.isnull(t2)) & (t1 < datetime.today().date()):
            delay = (t1 < t2)
        else:
            delay = False
        return delay
class proschedule(models.Model):
    # fields = [.....]  # here comes the fields open to all users
    # def change_view(self, request, object_id, extra_context=None):  # override default admin change behaviour
    #     if request.user in gruop2:  # an example
    #         self.fields.append('field2')  # add field 2 to your `fields`
    #         self.fields.append('field3')  # add field 3 to your `fields`
    end_bool = models.BooleanField(default=False, verbose_name='結束')
    group_text = models.CharField(max_length=8, verbose_name='CHUYEN')
    style_text = models.CharField(max_length=30, verbose_name='STYLE')
    buy_text = models.CharField(max_length=10, blank=True, verbose_name='BUY')
    plandate_date = models.DateField(blank=True, null=True, verbose_name='MT NGAY CL')
    planqty_int = models.IntegerField(default=0, blank=True, null=True, verbose_name='MT SL')
    ftytext_text = models.CharField(max_length=10, blank=True, verbose_name='工廠')
    plangroupno_text = models.CharField(max_length=20, blank=True, verbose_name='計劃號')
    proctype_text = models.CharField(max_length=20, blank=True, verbose_name='GC')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    f1_plan_date = models.DateField(blank=True, null=True, verbose_name='KHAU DAU KH')
    f1_close_date = models.DateField(blank=True, null=True, verbose_name='KHAU DAU HT')
    f2_plan_date = models.DateField(blank=True, null=True, verbose_name='PL KH')
    f2_close_date = models.DateField(blank=True, null=True, verbose_name='PL HT')
    f3_plan_date = models.DateField(blank=True, null=True, verbose_name='IN GC KH')
    f3_close_date = models.DateField(blank=True, null=True, verbose_name='IN GC HT')
    f4_plan_date = models.DateField(blank=True, null=True, verbose_name='KC KH')
    f4_close_date = models.DateField(blank=True, null=True, verbose_name='KC HT')
    f5_plan_date = models.DateField(blank=True, null=True, verbose_name='CL KH')
    f5_close_date = models.DateField(blank=True, null=True, verbose_name='CL HT')
    f6_plan_date = models.DateField(blank=True, null=True, verbose_name='PC KH')
    f6_close_date = models.DateField(blank=True, null=True, verbose_name='PC HT')
    f7_plan_date = models.DateField(blank=True, null=True, verbose_name='SO DO KH')
    f7_close_date = models.DateField(blank=True, null=True, verbose_name='SO DO HT')
    f8_plan_date = models.DateField(blank=True, null=True, verbose_name='DO RUT KH')
    f8_close_date = models.DateField(blank=True, null=True, verbose_name='DO RUT HT')
    f9_plan_date = models.DateField(blank=True, null=True, verbose_name='BM KH')
    f9_close_date = models.DateField(blank=True, null=True, verbose_name='BM HT')
    f10_plan_date = models.DateField(blank=True, null=True, verbose_name='CL VE KH')
    f10_close_date = models.DateField(blank=True, null=True, verbose_name='CL VE HT')
    f11_plan_date = models.DateField(blank=True, null=True, verbose_name='PL VE KH')
    f11_close_date = models.DateField(blank=True, null=True, verbose_name='PL VE HT')
    f12_plan_date = models.DateField(blank=True, null=True, verbose_name='')
    f12_close_date = models.DateField(blank=True, null=True, verbose_name='')
    f13_plan_date = models.DateField(blank=True, null=True, verbose_name='')
    f13_close_date = models.DateField(blank=True, null=True, verbose_name='')
    f14_plan_date = models.DateField(blank=True, null=True, verbose_name='')
    f14_close_date = models.DateField(blank=True, null=True, verbose_name='')
    f15_plan_date = models.DateField(blank=True, null=True, verbose_name='')
    f15_close_date = models.DateField(blank=True, null=True, verbose_name='')
    f16_plan_date = models.DateField(blank=True, null=True, verbose_name='')
    f16_close_date = models.DateField(blank=True, null=True, verbose_name='')

    objects = proscheduleManager()



    def f1_col(self):
        if isdelay(self.f1_plan_date,self.f1_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')

    f1_col.allow_tags = True
    f1_col.short_description = '1'
    def f2_col(self):
        if isdelay(self.f2_plan_date,self.f2_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f2_col.allow_tags = True
    f2_col.short_description = '2'
    def f3_col(self):
        if isdelay(self.f3_plan_date,self.f3_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f3_col.allow_tags = True
    f3_col.short_description = '3'
    def f4_col(self):
        if isdelay(self.f4_plan_date,self.f4_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f4_col.allow_tags = True
    f4_col.short_description = '4'
    def f5_col(self):
        if isdelay(self.f5_plan_date,self.f5_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f5_col.allow_tags = True
    f5_col.short_description = '5'
    def f6_col(self):
        if isdelay(self.f6_plan_date,self.f6_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f6_col.allow_tags = True
    f6_col.short_description = '6'
    def f7_col(self):
        if isdelay(self.f7_plan_date,self.f7_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f7_col.allow_tags = True
    f7_col.short_description = '7'
    def f8_col(self):
        if isdelay(self.f8_plan_date,self.f8_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f8_col.allow_tags = True
    f8_col.short_description = '8'
    def f9_col(self):
        if isdelay(self.f9_plan_date,self.f9_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f9_col.allow_tags = True
    f9_col.short_description = '9'
    def f10_col(self):
        if isdelay(self.f10_plan_date,self.f10_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f10_col.allow_tags = True
    f10_col.short_description = '10'
    def f11_col(self):
        if isdelay(self.f11_plan_date,self.f11_close_date) :
            return format_html('<span style="color:{}" ><img src="/static/admin/img/icon-no.svg" alt="False">{}</span>', "green",'')
    f11_col.allow_tags = True
    f11_col.short_description = '11'
    class Meta:
        verbose_name = u'4.1 時程門檻A'
        verbose_name_plural = verbose_name
        ordering = ["group_text"]

    def __str__(self):
        return self.style_text


class styleschedule(models.Model):
    schcode_text = models.CharField(max_length=30, verbose_name='TYPE')
    schremark_text = models.CharField(max_length=30, blank=True, verbose_name='remark')
    f1_int = models.IntegerField(default=0, verbose_name='前段配套完成')
    f2_int = models.IntegerField(default=0, verbose_name='輔料配套完成')
    f3_int = models.IntegerField(default=0, verbose_name='外印繡完成')
    f4_int = models.IntegerField(default=0, verbose_name='裁剪完成')
    f5_int = models.IntegerField(default=0, verbose_name='主料發料完成')
    f6_int = models.IntegerField(default=0, verbose_name='派工完成')
    f7_int = models.IntegerField(default=0, verbose_name='馬克完成')
    f8_int = models.IntegerField(default=0, verbose_name='縮率完成')
    f9_int = models.IntegerField(default=0, verbose_name='色卡完成(驗布)')
    f10_int = models.IntegerField(default=0, verbose_name='主料到廠')
    f11_int = models.IntegerField(default=0, verbose_name='副料到廠')
    f12_int = models.IntegerField(default=0, verbose_name='F12天數')
    f13_int = models.IntegerField(default=0, verbose_name='F13天數')
    f14_int = models.IntegerField(default=0, verbose_name='F14天數')
    f15_int = models.IntegerField(default=0, verbose_name='F15天數')
    f16_int = models.IntegerField(default=0, verbose_name='F16天數')

    class Meta:
        verbose_name = u'4.2 標准時程門檻A'
        verbose_name_plural = verbose_name
        ordering = ["schcode_text"]

    def __str__(self):
        return self.schcode_text


class sch_group(models.Model):
    # choice_list = (
    #     ('f1', 'f1: 所有字段'),
    #     ('f2', 'f2: 所有字段'),
    #     ('f3', 'f3: 所有字段'),
    #     ('f4', 'f4: 所有字段'),
    #     ('f5', 'f5: 所有字段'),
    #     ('f6', 'f6: 所有字段'),
    #     ('f7', 'f7: 所有字段'),
    #     ('f8', 'f5: 所有字段'),
    #     ('f9', 'f6: 所有字段'),
    #     ('f10', 'f7: 所有字段'),
    # )
    schgroup_text = models.CharField(max_length=8, verbose_name='schGROUP')
    schfield_text = models.CharField(max_length=50, blank=True,verbose_name='schfield')
    viewfield_text = models.CharField(max_length=50, blank=True,verbose_name='viewfield')

    class Meta:
        verbose_name = u'4.0 時程門檻權限'
        verbose_name_plural = verbose_name
    def __str__(self):
        return self.schgroup_text


# class ModifiedArrayField(ArrayField):  #用於多選
#     def formfield(self, **kwargs):
#         defaults = {
#             "form_class": forms.MultipleChoiceField,
#             "choices": self.base_field.choices,
#             "widget": forms.CheckboxSelectMultiple,
#             **kwargs
#         }
#         return super(ArrayField, self).formfield(**defaults)

#建立一个通用的进度跟踪表格，针对销样
class buyproject(models.Model):
    choice_list = (
        ('SMS', 'SMS'),
        ('QPP', 'QPP'),
        ('IN', 'IN'),
        ('BULK', 'BULK'), ('LEAN', 'LEAN'),
        ('THEU', 'THEU'),
        ('ITS','ITS'),
    )

    catolog_text = models.CharField(max_length=30, choices=choice_list,verbose_name='項目種類')
    proname_text = models.CharField(max_length=30, blank=True,verbose_name='項目名稱')
    promemo_text = models.CharField(max_length=30, blank=True, verbose_name='項目備注')
    kanban = models.ManyToManyField(KANBAN)
    kanban_order_json = models.JSONField(default=list, blank=True, editable=False)
    basecolumn_text = models.TextField(null=True, verbose_name='基礎欄位', default='')
    # basecolumn_text = ModifiedArrayField(
    #     models.CharField(
    #         choices=COLUMNS_CHOICES,
    #         max_length=100,
    #         blank=True,
    #         null=True
    #     ),
    #     blank=True,
    #     null=True
    # )

    class Meta:
        verbose_name = u'4.21 項目跟蹤主表'
        verbose_name_plural = verbose_name
        ordering = ["proname_text"]
    def __str__(self):
        return self.catolog_text

class buyprojectsms(buyproject):
    class Meta:
        verbose_name = "SMS 跟蹤"
        verbose_name_plural = verbose_name
        proxy = True

class buyprojectdetail(models.Model):
    buyproject = models.ForeignKey(buyproject, on_delete=models.CASCADE)
    customer_text = models.CharField(max_length=3, blank=True, verbose_name='客戶')
    buy_text = models.CharField(max_length=12, blank=True, verbose_name='BUY')
    season_text = models.CharField(max_length=4, blank=True, verbose_name='SEASON')
    ftytext_text = models.CharField(max_length=10, blank=True, verbose_name='FAC')
    group_text = models.CharField(max_length=8, blank=True,verbose_name='GROUP')
    style_text = models.CharField(max_length=30, blank=True, verbose_name='STYLE')
    col_text=models.CharField(max_length=12, blank=True, verbose_name='COL')
    poqty_int = models.IntegerField(default=0, verbose_name='QTY')
    prod_date = models.DateField(blank=True, null=True, verbose_name='上線')
    crd_date = models.DateField(blank=True, null=True, verbose_name='crd')
    request_date=models.DateField(blank=True, null=True, verbose_name='LieuVe')
    qc_int = models.IntegerField(default=0, verbose_name='登數分配')  # QC數
    qcolevel_text= models.CharField(max_length=4, blank=True, verbose_name='QCO')
    isnew_bool = models.BooleanField(default=True, verbose_name='新款')
    CO_text = models.CharField(max_length=30, blank=True, verbose_name='CO')
    technician_text=models.CharField(max_length=30, blank=True, verbose_name='技術員')
    used_bool = models.BooleanField(default=True, verbose_name='啟用')
    f1_plan_date = models.DateField(blank=True, null=True, verbose_name='f1p',help_text='abc')
    f2_plan_date = models.DateField(blank=True, null=True, verbose_name='f2p')
    f3_plan_date = models.DateField(blank=True, null=True, verbose_name='f3p')
    f4_plan_date = models.DateField(blank=True, null=True, verbose_name='f4p')
    f5_plan_date = models.DateField(blank=True, null=True, verbose_name='f5p')
    f6_plan_date = models.DateField(blank=True, null=True, verbose_name='f6p')
    f7_plan_date = models.DateField(blank=True, null=True, verbose_name='f7p')
    f8_plan_date = models.DateField(blank=True, null=True, verbose_name='f8p')
    f9_plan_date = models.DateField(blank=True, null=True, verbose_name='f9p')
    f10_plan_date = models.DateField(blank=True, null=True, verbose_name='f10p')
    f11_plan_date = models.DateField(blank=True, null=True, verbose_name='f11p')
    f12_plan_date = models.DateField(blank=True, null=True, verbose_name='f12p')
    f13_plan_date = models.DateField(blank=True, null=True, verbose_name='f13p')
    f14_plan_date = models.DateField(blank=True, null=True, verbose_name='f14p')
    f15_plan_date = models.DateField(blank=True, null=True, verbose_name='f15p')
    f16_plan_date = models.DateField(blank=True, null=True, verbose_name='f16p')
    f17_plan_date = models.DateField(blank=True, null=True, verbose_name='f17p')
    f18_plan_date = models.DateField(blank=True, null=True, verbose_name='f18p')
    f19_plan_date = models.DateField(blank=True, null=True, verbose_name='f19p')
    f20_plan_date = models.DateField(blank=True, null=True, verbose_name='f20p')
    f21_plan_date = models.DateField(blank=True, null=True, verbose_name='f21p')
    f22_plan_date = models.DateField(blank=True, null=True, verbose_name='f22p')
    f23_plan_date = models.DateField(blank=True, null=True, verbose_name='f23p')
    f24_plan_date = models.DateField(blank=True, null=True, verbose_name='f24p')
    f25_plan_date = models.DateField(blank=True, null=True, verbose_name='f25p')
    f26_plan_date = models.DateField(blank=True, null=True, verbose_name='f26p')
    f27_plan_date = models.DateField(blank=True, null=True, verbose_name='f27p')
    f28_plan_date = models.DateField(blank=True, null=True, verbose_name='f28p')
    f29_plan_date = models.DateField(blank=True, null=True, verbose_name='f29p')
    f30_plan_date = models.DateField(blank=True, null=True, verbose_name='f30p')


    class Meta:
        verbose_name = u'4.22 項目跟蹤明細'
        verbose_name_plural = verbose_name
        ordering = ["buyproject"]
    def __str__(self):
        return self.ftytext_text


class AnalysisResult(models.Model):
    LEVEL_CHOICES = [
        ('HIGH', '高'),
        ('MEDIUM', '中'),
        ('LOW', '低'),
        ('INFO', '資訊'),
    ]

    # 分析類型
    category = models.CharField(max_length=50, db_index=True)

    # 風險等級
    level = models.CharField(
        max_length=20,
        choices=LEVEL_CHOICES,
        db_index=True,
    )

    # 分析分數
    score = models.IntegerField(default=0, db_index=True)

    # 分析結果
    title = models.CharField(max_length=200)
    message = models.TextField()
    reason = models.TextField(blank=True, default='')
    suggestion = models.TextField(blank=True, default='')

    # 關聯對象
    factory = models.CharField(max_length=50, blank=True, default='', db_index=True)
    style = models.CharField(max_length=100, blank=True, default='', db_index=True)
    buy = models.CharField(max_length=100, blank=True, default='', db_index=True)

    # 其他分析資料
    data = models.JSONField(default=dict, blank=True)

    # 哪一天的分析結果
    analysis_date = models.DateField(db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pki_analysis_result'
        ordering = ['-score', '-id']
        indexes = [
            models.Index(fields=['analysis_date', 'category']),
            models.Index(fields=['analysis_date', 'level']),
            models.Index(fields=['analysis_date', 'factory']),
        ]

    def __str__(self):
        return f'{self.category} | {self.level} | {self.title}'
# class TEST(buyprojectdetail):
#     class Meta:
#         verbose_name = "TEST"
#         verbose_name_plural = verbose_name
#         proxy = True
