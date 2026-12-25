from .models import DialyFob, Style_fty
import django_filters
from django.db.models import Q, F
from .models.models_base import (
    Basedata,
    Customer,
    Factory,
    Season,
    Styletype,
    Style_fty,
)
from .models.models_pki01 import Polist, PO_erp
from .myunit import *  # 引入自已的函数

# CharFilter         字符串类型
# BooleanFilter      布尔类型
# DateTimeFilter     日期时间类型
# DateFilter         日期类型
# DateRangeFilter    日期范围
# TimeFilter         时间类型
# NumberFilter       数值类型，对应模型中IntegerField, FloatField, DecimalField
# 参数说明：
#
# field_name: 过滤字段名，一般应该对应模型中字段名
# lookup_expr: 查询时所要进行的操作，和ORM中运算符一致
# Meta字段说明
# model： 引用的模型，不是字符串
# fields：指明过滤字段，可以是列表，列表中字典可以过滤，默认是判等；也可以字典，字典可以自定义操作
# exclude = ['password'] 排除字段，不允许使用列表中字典进行过滤

# iexact：不区分大小写的等于号匹配
# contains：包含匹配
# icontains：不区分大小写的包含匹配
# gt：大于匹配
# gte：大于等于匹配
# lt：小于匹配
# lte：小于等于匹配
# in：范围内匹配
# startswith：以某个值开头的匹配
# istartswith：不区分大小写的以某个值开头的匹配
# endswith：以某个值结尾的匹配
# iendswith：不区分大小写的以某个值结尾的匹配
# year__gt


class Style_polistFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="my_custom_filter")
    style_text = django_filters.ChoiceFilter(field_name="style_text", label="款号")
    customer_text = django_filters.ChoiceFilter(
        field_name="customer_text", label="客戶"
    )
    sea_text = django_filters.ChoiceFilter(field_name="sea_text", label="季節")
    planfty_text = django_filters.ChoiceFilter(field_name="planfty_text", label="工廠")
    prodtype_text = django_filters.ChoiceFilter(
        field_name="prodtype_text", label="款式"
    )
    buy_text = django_filters.ChoiceFilter(field_name="buy_text", label="BUY")
    crdmon_text = django_filters.ChoiceFilter(field_name="crdmon_text", label="CRD")
    bulk_text = django_filters.ChoiceFilter(field_name="bulk_text", label="PO")
    DELIVERY = django_filters.NumberFilter(field_name="DELIVERY", label="貨期余天數")
    # def my_custom_filter(self, queryset, q, value):
    #     return queryset.filter(
    #         Q(style_text__icontains=value)
    #         | Q(series_text__icontains=value.replace("S:", ""))
    #         | Q(SIM=value)
    #     )
    # def my_custom_filter(self, queryset, q, value):
    #     return queryset.extra(where=["""
    #             (
    #                 pki_polist.style_text LIKE %s
    #                 OR pki_polist.series_text LIKE %s
    #                 OR pki_style_fty.Similar_text = %s
    #             )
    #             """], params=[f'%{value}%', f'%{value.replace("S:", "")}%', value, ], )
    def my_custom_filter(self, queryset, q, value):
        similar_styles = Style_fty.objects.filter(Similar_text=value).values_list('season_text', 'style_text', )
        conditions = (Q(style_text__icontains=value) | Q(series_text__icontains=value.replace('S:', '')) )
        for season, style in similar_styles:
            conditions |= Q(sea_text=season, style_text=style, )
        return queryset.filter(conditions)

    def __init__(self, *args, **kwargs):
        super(Style_polistFilter, self).__init__(*args, **kwargs)
        self.filters["customer_text"].extra["choices"] = [
            (Customer.objects.get(pk=x).name, Customer.objects.get(pk=x).name)
            for x in Customer.objects.filter(used_bool=True)
            .values_list("id", flat=True)
            .distinct()
            if x is not None
        ]
        self.filters["sea_text"].extra["choices"] = [
            (Season.objects.get(pk=x).name, Season.objects.get(pk=x).name)
            for x in Season.objects.filter(used_bool=True)
            .values_list("id", flat=True)
            .distinct()
            if x is not None
        ]
        self.filters["planfty_text"].extra["choices"] = [
            (Factory.objects.get(pk=x).name, Factory.objects.get(pk=x).name)
            for x in Factory.objects.filter(used_bool=True)
            .values_list("id", flat=True)
            .distinct()
            if x is not None
        ]
        self.filters["prodtype_text"].extra["choices"] = [
            (Styletype.objects.get(pk=x).name, Styletype.objects.get(pk=x).name)
            for x in Styletype.objects.all().values_list("id", flat=True).distinct()
            if x is not None
        ]
        self.filters["buy_text"].extra["choices"] = [
            (x, x)
            for x in Polist.objects.all()
            .values_list("buy_text", flat=True)
            .distinct()
            .order_by("buy_text")
            if x is not None
        ]
        self.filters["crdmon_text"].extra["choices"] = [
            (x, x)
            for x in Polist.objects.all()
            .values_list("crdmon_text", flat=True)
            .distinct()
            .order_by("crdmon_text")
            if x is not None
        ]
        self.filters["bulk_text"].extra["choices"] = [
            (x, x)
            for x in Polist.objects.all()
            .values_list("bulk_text", flat=True)
            .distinct()
            .order_by("bulk_text")
            if x is not None
        ]
        # self.filters['crd_date'].extra['choices'] = [('未到','未到'),('已到','已到')]

    class Meta:
        # 應該要產際連接廠區檔
        # model = Polist
        fields = {}


class Style_ftyFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="my_custom_filter")
    style_text = django_filters.ChoiceFilter(field_name="style_text", label="款号")
    customer_text = django_filters.ChoiceFilter(
        field_name="customer_text", label="客戶"
    )
    sea_text = django_filters.ChoiceFilter(field_name="sea_text", label="季節")
    planfty_text = django_filters.ChoiceFilter(field_name="planfty_text", label="工廠")
    prodtype_text = django_filters.ChoiceFilter(
        field_name="prodtype_text", label="款式"
    )

    # crdbegin_text = django_filters.ChoiceFilter(field_name='crdbegin_text', label='款式')

    # def my_custom_filter(self, queryset, q, value):
    #     return queryset.filter(Q(style_text__contains=value) | Q(customer_text__contains=value) | Q(sea_text=value) | Q(
    #         planfty_text=value) | Q(prodtype_text=value))
    def my_custom_filter(self, queryset, q, value):
        return queryset.filter(
            Q(customer_text__contains=value)
            | Q(sea_text=value)
            | Q(planfty_text=value)
            | Q(prodtype_text=value)
        )

    # & Q(crd_date__gt=datetime.today())
    def __init__(self, *args, **kwargs):
        super(Style_ftyFilter, self).__init__(*args, **kwargs)
        self.filters["customer_text"].extra["choices"] = [
            (Customer.objects.get(pk=x).name, Customer.objects.get(pk=x).name)
            for x in Customer.objects.all().values_list("id", flat=True).distinct()
            if x is not None
        ]
        self.filters["sea_text"].extra["choices"] = [
            (Season.objects.get(pk=x).name, Season.objects.get(pk=x).name)
            for x in Season.objects.filter(used_bool=True)
            .values_list("id", flat=True)
            .distinct()
            if x is not None
        ]
        self.filters["planfty_text"].extra["choices"] = [
            (Factory.objects.get(pk=x).name, Factory.objects.get(pk=x).name)
            for x in Factory.objects.all().values_list("id", flat=True).distinct()
            if x is not None
        ]
        self.filters["prodtype_text"].extra["choices"] = [
            (Styletype.objects.get(pk=x).name, Styletype.objects.get(pk=x).name)
            for x in Styletype.objects.all().values_list("id", flat=True).distinct()
            if x is not None
        ]

    class Meta:
        # 應該要產際連接廠區檔
        model = Polist
        fields = {}


class prodstyleFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="my_custom_filter")
    group_text = django_filters.ChoiceFilter(field_name="group_text", label="班組")

    def my_custom_filter(self, queryset, q, value):
        return queryset.filter(Q(班組__contains=value))

    class Meta:
        model = DialyFob
        fields = {}


class buyFilter(django_filters.FilterSet):
    # q = django_filters.CharFilter(method='my_buy_filter')
    #
    buy_text = django_filters.CharFilter(
        field_name="buy_text", lookup_expr="icontains", label="BUY关键词"
    )
    fty_text = django_filters.ModelChoiceFilter(
        field_name="planfty_text", queryset=Factory.objects.all(), label="工厂"
    )

    def my_buy_filter(self, queryset, q, value):
        return queryset.filter(Q(buy_text__contains=value))

    class Meta:
        model = Polist
        fields = {}
        # fields = {'buy_text':['icontains'],'buy_date':['year__gt']}


class VideoFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="my_custom_filter")
    tags = django_filters.ChoiceFilter(field_name="tags", label="標簽")
    title_text = django_filters.ChoiceFilter(field_name="title", label="title")

    def my_custom_filter(self, queryset, q, value):
        # return queryset.filter(Q(title__contains=value) | Q(tags__name__icontains=value))
        # 全文搜尋：多個關鍵字須全部符合
        for word in value.split():
            queryset = queryset.filter(
                Q(title__icontains=word) | Q(desc__icontains=word)
                | Q(memo_text__icontains=word) | Q(tags__name__icontains=word)
            ).distinct()
        return queryset

    def __init__(self, *args, **kwargs):
        super(VideoFilter, self).__init__(*args, **kwargs)
        self.filters["tags"].extra["choices"] = [
            (Tag.objects.get(pk=x).id, Tag.objects.get(pk=x).name)
            for x in Tag.objects.all().values_list("id", flat=True).distinct()
            if x is not None
        ]
        # self.filters['tags'].extra['choices'] = [
        #     (x, x)
        #     for x in
        #     Video.objects.all().values_list('tags', flat=True).distinct().order_by('tags')
        #     if x is not None]

    class Meta:
        model = Video
        fields = {}
