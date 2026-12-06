from django import forms
from ..models.models_pki01 import *
from ..models.models_barcode import *


class Gen_plan_xlsForm(forms.Form):  #小排程月份
    # 要重新啟動
    # mon_choice = forms.MultipleChoiceField(choices=get_choicesfield(Plan_erp, 'planmon_text'),
    #                                        widget=forms.CheckboxSelectMultiple, )

    mon_choice = forms.ChoiceField(widget=forms.RadioSelect, required=True)
    mon_choice.label = '選擇月份'

    def __init__(self, *args, **kwargs):
        super(Gen_plan_xlsForm, self).__init__(*args, **kwargs)
        self.fields['mon_choice'].choices = (Plan_erp.objects.order_by('-planmon_text').values_list(
            'planmon_text', 'planmon_text').distinct()[:4])
        # mon_choice = forms.ChoiceField(choices=get_choicesfield(Plan_erp, 'planmon_text'), )
        # self.fields['mon_choice'].choices = ((x.planmon_text, x.planmon_text) for x in
        #                                      Plan_erp.objects.order_by('planmon_text').values_list(
        #                                          'planmon_text').distinct())


class Gen_unplan_xlsForm(forms.Form):
    # 要重新啟動
    season_choice = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, required=True)
    mon_choice = forms.ChoiceField(widget=forms.RadioSelect, required=True)
    mon_choice.label = '選擇小排程月份'
    season_choice.label = '按擇季度'

    def __init__(self, *args, **kwargs):
        super(Gen_unplan_xlsForm, self).__init__(*args, **kwargs)
        self.fields['mon_choice'].choices = (Plan_erp.objects.order_by('-planmon_text').values_list(
            'planmon_text', 'planmon_text').distinct()[:4])
        self.fields['season_choice'].choices = (Season.objects.filter(used_bool=True).order_by('-name').values_list(
            'name', 'name'))


class Gen_plan_polist_Form(forms.Form):
    # 要重新啟動
    showfac_boolean = forms.BooleanField(required=False, initial=False)
    showfac_boolean.label = '顯示工廠'
    showcst_boolean = forms.BooleanField(required=False, initial=False)
    showcst_boolean.label = '顯示客戶'

    halfyear_choice = forms.ChoiceField(required=True, initial='2021-1nd')
    fac_choice = forms.ChoiceField(required=True, initial='ALL')
    fobonly_choice = forms.ChoiceField(choices=[
        ('2', '只列FOB'),
        ('1', '包括數量'),
        # ('0', '包括客户数量'),
    ], initial=2, required=True)
    fac_choice.label = '選擇工廠'
    halfyear_choice.label = '按擇年度'

    def __init__(self, *args, **kwargs):
        super(Gen_plan_polist_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['halfyear_choice'].choices = (
            Basedata.objects.filter(myname='HALFYEAR').order_by('-used_bool', '-mydesc').values_list(
                'mydesc', 'mydesc'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]

class Gen_plan_Form(forms.Form):  #工廠，月份，CMT選項
    # 要重新啟動

    name = forms.CharField(required=False, initial='Please provide your name')   #title
    fac_detail = forms.BooleanField(required=True, initial=True)
    fac_detail.label = '顯示工廠'
    mon_choice = forms.ChoiceField(required=True)
    fac_choice = forms.ChoiceField(required=True, initial='ALL')
    fobqty_choice = forms.ChoiceField(choices=[
        ('2', '只列CMT'),
        ('1', '只列FOB'),
        ('0', '只列數量'),
    ], initial=0, required=True)
    fobqty_choice = forms.ChoiceField(initial=0, required=True)
    fac_choice.label = '選擇工廠'
    mon_choice.label = '選擇月份'


    def __init__(self, *args, **kwargs):
        # initial_arguments = kwargs.get('initial', None)
        # updated_initial = {}
        # if initial_arguments:
        #     # We have initial arguments, fetch 'user' placeholder variable if any
        #     user = initial_arguments.get('name', None)
        #     updated_initial['name'] = 'abcdef'
        #     # Now update the form's initial values if user
        #     if user:
        #         # updated_initial['name'] = getattr(user, 'first_name', None)
        #         updated_initial['name'] = user
        #
        # # You can also initialize form fields with hardcoded values
        # # or perform complex DB logic here to then perform initialization
        # # updated_initial['comment'] = 'Please provide a comment'
        # # Finally update the kwargs initial reference
        # kwargs.update(initial=updated_initial)

        super(Gen_plan_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]
        self.fields['mon_choice'].choices = (Plan_erp.objects.order_by('-planmon_text').values_list(
            'planmon_text', 'planmon_text').distinct()[:4])
        initial_arguments = kwargs.get('initial', None)
        # updated_initial = {}
        if initial_arguments:
            self.fields['fobqty_choice'].choices = initial_arguments.get('fobqty_choice', None)
            # updated_initial['fobqty_choice'] = user
        #     # Now update the form's initial values if user
        #     print(self.fields['fobqty_choice'].choices)
        #     if user:
        #         updated_initial['fobqty_choice'] = user
        # kwargs.update(initial=updated_initial)

class Gen_DialyFob_MON_FAC_Form(forms.Form):  #工廠，月份，CMT選項
    # 要重新啟動
    mon1_choice = forms.ChoiceField(required=True)
    mon2_choice = forms.ChoiceField(required=True)
    fac_choice = forms.ChoiceField(required=True, initial='ALL')
    onlylast_choice = forms.BooleanField(required=False, initial=True)
    lt_int = forms.IntegerField(required=True, initial=30)
    lt_int.label = '保留前幾天'

    onlylast_choice.label = '最近款式'
    fac_choice.label = '選擇工廠'
    mon1_choice.label = '開始月份'
    mon2_choice.label = '結束月份'

    def __init__(self, *args, **kwargs):
        super(Gen_DialyFob_MON_FAC_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]
        self.fields['mon1_choice'].choices = (DialyFob.objects.order_by('-pmon_str').values_list(
            'pmon_str', 'pmon_str').distinct())
        self.fields['mon2_choice'].choices = (DialyFob.objects.order_by('-pmon_str').values_list(
            'pmon_str', 'pmon_str').distinct())


class Gen_buy_Form(forms.Form):
    # 要重新啟動

    halfyear_choice = forms.ChoiceField(required=True, initial='2021-1nd')
    fac_choice = forms.ChoiceField(required=True, initial='ALL')
    buy_choice = forms.ChoiceField(initial='ALL', required=True)

    halfyear_choice.label = '顯示工廠'
    fac_choice.label = '選擇工廠'
    buy_choice.label = '選擇buy'

    def __init__(self, *args, **kwargs):
        super(Gen_buy_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]
        self.fields['halfyear_choice'].choices = (
            Basedata.objects.filter(myname='HALFYEAR').order_by('-used_bool', '-mydesc').values_list(
                'mydesc', 'mydesc'))
        self.fields['buy_choice'].choices = (Polist.objects.order_by('-buy_text').values_list(
            'buy_text', 'buy_text').distinct())

class ChooseSeason_Form(forms.Form):
    # 要重新啟動
    season_choice = forms.ChoiceField(required=True, initial='')
    season_choice.label = '選擇season'

    def __init__(self, *args, **kwargs):
        super(ChooseSeason_Form, self).__init__(*args, **kwargs)
        self.fields['season_choice'].choices = (Season.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))


class Gen_pcpo_Formbak(forms.Form):
    # 要重新啟動

    buy_choice = forms.ChoiceField(widget=forms.RadioSelect, required=True)
    buy_choice.label = '按擇BUY'

    def __init__(self, *args, **kwargs):
        super(Gen_pcpo_Formbak, self).__init__(*args, **kwargs)
        self.fields['buy_choice'].choices = (Material_detail.objects.order_by('-buy_text').values_list(
            'buy_text', 'buy_text').distinct()[:6])
class Gen_cmt_Form(forms.Form):
    # 要重新啟動
    lt_choice = forms.CharField(initial='7', required=True)
    #sort_choice = forms.CharField(initial='-', required=True)
    day_choice = forms.CharField(initial='10', required=True)
    sort_choice = forms.ChoiceField(choices=[
        ('TOP', 'TOP'),
        ('LAST', 'LAST'),
    ], initial='LAST', required=True)

    lt_choice.label = '統計天數'
    sort_choice.label = 'TOP/LAST'
    day_choice.label = '前幾名'

    def __init__(self, *args, **kwargs):
        super(Gen_cmt_Form, self).__init__(*args, **kwargs)


class Gen_pcpo_Form(forms.Form):
    # 要重新啟動

    vendor_choice = forms.ChoiceField(widget=forms.RadioSelect, required=True)
    myfile = forms.FileField()
    # myfile = forms.FileField(widget=forms.ClearableFileInput(attrs={'multiple': True}))
    vendor_choice.label = '廠商'
    myfile.label = '文件'

    def __init__(self, *args, **kwargs):
        super(Gen_pcpo_Form, self).__init__(*args, **kwargs)
        self.fields['vendor_choice'].choices = (Basedata.objects.filter(myname='廠商').order_by('-mydesc').values_list(
            'mydesc', 'mydesc'))


class Gen_pidate_Form(forms.Form):
    # 要重新啟動

    vendor_choice = forms.ChoiceField(widget=forms.RadioSelect, required=True)
    myfile = forms.FileField()
    # myfile = forms.FileField(widget=forms.ClearableFileInput(attrs={'multiple': True}))
    vendor_choice.label = '廠商'
    myfile.label = '文件'

    def __init__(self, *args, **kwargs):
        super(Gen_pidate_Form, self).__init__(*args, **kwargs)
        self.fields['vendor_choice'].choices = (Basedata.objects.filter(myname='廠商').order_by('-mydesc').values_list(
            'mydesc', 'mydesc'))


class Gen_prog_Form(forms.Form):
    field_choice = forms.ChoiceField(choices=[
        ('QC數', 'QC數'),
        ('排程數', '排程數'),
    ], initial=0, required=True)
    fac_choice = forms.ChoiceField(required=True, initial='PKI')
    lt_int = forms.IntegerField(required=True, initial=15)
    lt_int.label = '天數'
    fac_choice.label = '選擇工廠'
    field_choice.label = '選擇項目'

    def __init__(self, *args, **kwargs):
        super(Gen_prog_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]


class Gen_yearfac_Form(forms.Form):
    halfyear_choice = forms.ChoiceField(required=True, initial='2021-1nd')
    fac_choice = forms.ChoiceField(required=True, initial='PKI')
    fac_choice.label = '選擇工廠'
    halfyear_choice.label = '半年度'

    def __init__(self, *args, **kwargs):
        super(Gen_yearfac_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]
        self.fields['halfyear_choice'].choices = (
            Basedata.objects.filter(myname='HALFYEAR').order_by('-used_bool', '-mydesc').values_list(
                'mydesc', 'mydesc'))

class Gen_fac_Form(forms.Form):
    fac_choice = forms.ChoiceField(required=True, initial='PKI')
    fac_choice.label = '選擇工廠'

    def __init__(self, *args, **kwargs):
        super(Gen_fac_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['fac_choice'].choices = self.fields['fac_choice'].choices + [('ALL', 'ALL')]

class Gen_showkpi_Form(forms.Form):

    catolog_choice = forms.ChoiceField(required=True, initial='類別')
    catolog_choice.label = '選擇類別'

    dept_choice = forms.ChoiceField(required=False, initial='部門',)
    dept_choice.label = '選擇部門'



    lt_int = forms.IntegerField(required=True, initial=6)
    lt_int.label = '月數'

    detail_boot = forms.BooleanField(required=False, initial=False)
    detail_boot.label = 'Detail'

    # time_detail = forms.BooleanField(required=True, initial=True)
    # time_detail.label = '顯示工时'
    #
    # qty_detail = forms.BooleanField(required=True, initial=True)
    # qty_detail.label = '顯示分數'

    def __init__(self, *args, **kwargs):
        super(Gen_showkpi_Form, self).__init__(*args, **kwargs)
        # self.fields['dept_choice'].choices = (Group.objects.order_by('dept_text').values_list(
        #     'dept_text', 'dept_text').distinct())
        # self.fields['dept_choice'].choices = [('ALL', 'ALL')] + self.fields['dept_choice'].choices
        self.fields['dept_choice'].choices = [('ALL', 'ALL')]
        self.fields['catolog_choice'].choices = (Group.objects.order_by('catolog_text').values_list(
            'catolog_text', 'catolog_text').distinct())
        self.fields['catolog_choice'].choices = self.fields['catolog_choice'].choices + [('ALL', 'ALL')]


class Gen_update_Form(forms.Form):
    choiced = forms.ChoiceField(required=True, choices=[('DISPLAY', 'DISPLAY'), ('UPDATE', 'UPDATE')], initial='DISPLAY')
    choiced.label = '選擇'
    def __init__(self, *args, **kwargs):
        super(Gen_update_Form, self).__init__(*args, **kwargs)


class Gen_catalog_Form(forms.Form):

    catalog = forms.ChoiceField(
        label="Catalog",
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})  # 使用 Bootstrap 的下拉選單樣式
    )

    buy = forms.ChoiceField(
        label="Buy",
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})  # 使用 Bootstrap 的下拉選單樣式
    )

    fct = forms.ChoiceField(
        label="FCT",
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})  # 使用 Bootstrap 的下拉選單樣式
    )


    # 【必须加入这一行】后端的 Form 必须认识 crd，form.is_valid() 才会通过！
    crd = forms.DateField(
        label="CRD 截止日期",
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'placeholder': '请选择日期'})
    )
    def __init__(self, *args, **kwargs):
        super(Gen_catalog_Form, self).__init__(*args, **kwargs)


        raw_catalog = buyproject.objects.all().values_list('catolog_text', 'catolog_text').distinct()
        catalog_choices = list(raw_catalog)
        self.fields['catalog'].choices = catalog_choices

        raw_buys = buyprojectdetail.objects.all().values_list('buy_text', 'buy_text').distinct()
        buy_choices = [('', '-- ALL --')] + list(raw_buys)
        self.fields['buy'].choices = buy_choices

        raw_fct = buyprojectdetail.objects.all().values_list('ftytext_text', 'ftytext_text').distinct()
        # 組裝選項：將「全部/請選擇」放在最上面，避免一進入網頁就自動強制篩選了第一個 buy_text
        fty_choices = [('', '-- ALL --')] + list(raw_fct)
        self.fields['fct'].choices = fty_choices

class Gen_halfyear_Form(forms.Form):
    # 要重新啟動
    halfyear_choice = forms.ChoiceField(required=True, initial='2024-1nd')
    halfyear_choice.label = '顯示年度'
    def __init__(self, *args, **kwargs):
        super(Gen_halfyear_Form, self).__init__(*args, **kwargs)
        self.fields['halfyear_choice'].choices = (
            Basedata.objects.filter(myname='HALFYEAR',used_bool=True).order_by('-mydesc').values_list(
                'mydesc', 'mydesc'))


class DateInput(forms.DateInput):
    input_type = 'date'
    attrs={'class':'datepicker', 'value': datetime.datetime.now().strftime("%d-%m-%Y")}
class Gen_polistpic_Form(forms.Form):
    crdmonstart = forms.ChoiceField(required=False, initial='')   #title
    crdmonend = forms.ChoiceField(required=False, initial='')   #title
    buydatestart = forms.ChoiceField(required=False)  # title
    # buydatestart = forms.ChoiceField(widget=DateInput(),widget=forms.DateTimeInput(
    #                                        format='%d/%m/%Y %H:%M',
    #                                        attrs={'class': 'form-control', 'id': 'datetimepicker'}),required=False, initial='')   #title
    buydateend = forms.ChoiceField(required=False, initial='')   #title
    fac_choice = forms.ChoiceField(required=True, initial='PKI')

    bulkonly = forms.ChoiceField(choices=[
        ('0', '大貨'),
        ('1', '銷樣'),
        ('2', '大貨銷樣'),
    ], initial=0, required=True)
    customer = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple(attrs={"checked":""}), required=True)
    season = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple(attrs={"checked":""}), required=True)
    serial = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple(attrs={"checked":""}), required=True)

    crdmonstart.label = '貨期開始月'
    crdmonend.label = '貨期結束月'
    buydatestart.label = '下單開始日'
    buydateend.label = '下單結束日'
    serial.label = '系列'
    fac_choice.label = '工廠'
    bulkonly.label = '訂單類型'
    season.label = '季節'
    customer.label = '客戶'

    # widgets = {
    #     'buydatestart': DateInput(),
    # }

    def __init__(self, *args, **kwargs):
        super(Gen_polistpic_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))

        self.fields['season'].choices = (Polist.objects.all().order_by('sea_text').values_list(
                'sea_text', 'sea_text')).distinct()

        self.fields['serial'].choices = (Polist.objects.all().order_by('series_text').values_list(
                'series_text', 'series_text')).distinct()
        #self.fields['serial'].choices = self.fields['serial'].choices + [('ALL', 'ALL')]
        self.fields['customer'].choices = (Customer.objects.filter(used_bool=True).order_by('name').values_list(
                'name', 'name')).distinct()

        self.fields['crdmonstart'].choices = (
            Polist.objects.all().order_by('crdmon_text').values_list(
                'crdmon_text', 'crdmon_text')).distinct()
        self.fields['crdmonend'].choices = (
            Polist.objects.all().order_by('crdmon_text').values_list(
                'crdmon_text', 'crdmon_text')).distinct()
        self.fields['buydatestart'].choices = (
            Polist.objects.all().order_by('buy_date').values_list(
                'buy_date', 'buy_date')).distinct()
        self.fields['buydateend'].choices = (
            Polist.objects.all().order_by('-buy_date').values_list(
                'buy_date', 'buy_date')).distinct()


class Gen_lt_Form(forms.Form):
    # 要重新啟動
    lt_choice = forms.CharField(initial='1', required=True)
    lt_choice.label = '後幾周'

    def __init__(self, *args, **kwargs):
        super(Gen_lt_Form, self).__init__(*args, **kwargs)

class Gen_OA_Form(forms.Form):
    # 要重新啟動
    lt_choice = forms.CharField(initial='1', required=True)
    MPO_choice = forms.CharField(initial='', required=False)
    SIZE_choice = forms.CharField(initial='L', required=False)
    #ALLPO_check = forms.BooleanField(required=False, initial=False)
    lt_choice.label = '後幾周'
    MPO_choice.label = 'MPO'
    SIZE_choice.label= '優先SIZE'
    #ALLPO_check.label = 'ALL PO'
    def __init__(self, *args, **kwargs):
        super(Gen_OA_Form, self).__init__(*args, **kwargs)

class POOrderForm(forms.ModelForm):
    class Meta:
        model = PO_erp
        fields = ['cpo_text', 'size_text', 'poqty_int']
        widgets = {
            'cpo_text': forms.TextInput(attrs={'class': 'form-control'}),
            'size_text': forms.TextInput(attrs={'class': 'form-control'}),
            'poqty_int': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }

class barcodeForm(forms.Form):
    barcodeDept = forms.ChoiceField(required=True, initial='')
    process = forms.ChoiceField(required=True, initial='')
    lt = forms.IntegerField(required=True, initial=3)
    showprinted_boolean = forms.BooleanField(
        required=False,
        initial=False,
        label='Printed'
    )

    def __init__(self, *args, **kwargs):
        process_param = kwargs.pop('process_param', None)

        super().__init__(*args, **kwargs)

        # 1. PROCESS 選項
        self.fields['process'].choices = (
            processes.objects.filter(
                used_bool=True
            ).order_by('process')
            .values_list('process', 'process')
            .distinct()
        )

        # 2. 取得目前 PROCESS
        process_value = (
            self.data.get('process')
            if self.is_bound
            else process_param or self.initial.get('process')
        )

        # 3. 根據 PROCESS 過濾部門
        self.fields['barcodeDept'].choices = (
            deptoptions.objects.filter(
                used_bool=True,
                process=process_value
            ).order_by('barcodeDept')
            .values_list('barcodeDept', 'barcodeDept')
            .distinct()
        ) if process_value else []
