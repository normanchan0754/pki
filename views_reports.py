from django.shortcuts import render, HttpResponse
from django.http import StreamingHttpResponse
import datetime
from .forms.forms_genrep import Gen_plan_xlsForm, Gen_unplan_xlsForm, Gen_pcpo_Form, Gen_pidate_Form
from .models.models_pki01 import *
from .models.models_base import UploadFileForm
from django_pandas.io import read_frame
from .genrpt_facplan_xls import pygen_plan  # 產生小排程
from .genrpt_fcs_plan_xls import pygen_fcs_plan  # 下載中排程
from .genrpt_unplan import pygen_unplan  # 未排數
from .genrpt_plan_layout import pygen_layout  # 產生中排程的橫排excel
from .genrpt_auto_plan import pygen_auto_plan  # 自動分配polist
from .genrpt_pidate import pygen_pidate
from .genrpt_pcpo import pygen_pcpo
from .genrpt_pcpo2 import pygen_pcpo2
from .genrpt_tmykk import pygen_tmykk
from .genrpt_planfilldown import dygen_planfilldown  # 產生充絨機計劃
from django.conf import settings
from django.http import JsonResponse
from .myunit import *
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from .models.models_common import *
import logging

def Gen_plan_xls(request):
    if request.method == "GET":
        obj = Gen_plan_xlsForm()
        context = {'myform': obj, 'fileurl': settings.MEDIA_URL}
        return render(request, 'prdrpt_gen_plan_xls.html', context=context)
    # if (request.method == "POST"):
    #     form_ojb = Gen_plan_xlsForm(request.POST)
    #     mon_list = []
    #     if form_ojb.is_valid():
    #         # 花了3小時才找到你
    #         mon_list = form_ojb.cleaned_data["mon_choice"]
    #         # for m in form_ojb.choice:
    #         #    mon_list.append(m[1])
    #         holiday_obj = Holiday.objects.all()
    #
    #         mpo_obj = PO_erp.objects.all().values('mpo_text', 'season_text').distinct()
    #         plan_obj = Plan_erp.objects.filter(planmon_text=mon_list)
    #
    #         df_holiday = read_frame(qs=holiday_obj)
    #         df_plan = read_frame(qs=plan_obj)
    #         df_mpo = read_frame(qs=mpo_obj)
    #         OK = True
    #         OK = pygen_plan(df_holiday, df_plan, df_mpo, mon_list, settings.MEDIA_ROOT)
    #         if OK:
    #             return HttpResponse('Success!')
    #         else:
    #             return HttpResponse('False!')


def Gen_plan_xlsAjax(request):
    if request.method == "POST":
        form_ojb = Gen_plan_xlsForm(request.POST)
        mon_list = []
        if form_ojb.is_valid():
            # 花了3小時才找到你
            mon_list = form_ojb.cleaned_data["mon_choice"]
            # for m in form_ojb.choice:
            #    mon_list.append(m[1])
            holiday_obj = Holiday.objects.all()
            mpo_obj = PO_erp.objects.all().values('mpo_text', 'season_text').distinct()

            plan_obj = Plan_erp.objects.filter(planmon_text=mon_list)
            df_holiday = read_frame(qs=holiday_obj)
            df_mpo = read_frame(qs=mpo_obj)
            df_plan = read_frame(qs=plan_obj)  # 用MPO 從po_erp 打到季別

            if request.is_ajax():
                ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
                myfilename = settings.MEDIA_ROOT + u'\\rpt\\E小排程fac_' + ext + '.xlsx'
                filelist = pygen_plan(df_holiday, df_mpo, df_plan, mon_list, myfilename)
                ret = ''
                for fac in filelist:
                    ret = ret + '<a href = ' + settings.MEDIA_URL + u'rpt\\E小排程' + fac + '_' + ext + '.xlsx' + '>E小排程' + fac + '</a><br>'
                return JsonResponse(ret, safe=False)


def Gen_fcs_plan_xls(request):  # 下載中排程
    if request.method == "GET":
        obj = Gen_unplan_xlsForm()
        context = {'myform': obj, 'fileurl': settings.MEDIA_URL}
        return render(request, 'prdrpt_gen_fcs_plan_xls.html', context=context)


def Gen_fcs_plan_xlsAjax(request):  # 下載中排程
    if request.method == "POST":
        form_ojb = Gen_unplan_xlsForm(request.POST)
        mon_list = []
        if form_ojb.is_valid():
            mon_list = form_ojb.cleaned_data["mon_choice"]  # 只取第一個月
            season_list = form_ojb.cleaned_data["season_choice"]
            # 為START,SMS,KCO增設
            season_list.append('NONE')

            df_holiday = pd.DataFrame.from_records(Holiday.objects.all().values())

            # df_stylefty = pd.DataFrame(
            #     Style_fty.objects.filter(season_text__in=season_list).values('id', 'season_text', 'style_text',
            #                                                                  'Similar_text',
            #                                                                  'factoryname_text'))

            df_plan = pd.DataFrame.from_records(Fcs_Dialy.objects.all().values())
            print('Gen_fcs_plan_xlsAjax', )

            # 取有計劃的工廠，這裏包括了ELA
            faclist = df_plan['fty_text'].unique()

            firstday = df_plan['prod_date'].min()  # + datetime.timedelta(days=1)
            ###在這裏加入每個班最後的小排程和目標
            df_erp_plan = pd.DataFrame.from_records(
                Plan_erp.objects.filter(planmon_text__gte=mon_list, ftytext_text__in=faclist).values('group_text',
                                                                                                     'customer_text',
                                                                                                     'ftystyle_text',
                                                                                                     'Similar_text',
                                                                                                     'season_text',
                                                                                                     'ftytext_text',
                                                                                                     'planmon_text', ).annotate(
                    QTY=Max("planqty_int")))  # .distinct())
            print('Gen_fcs_plan_xlsAjax')

            df_erp_plan.rename(
                columns={'planmon_text': 'pmon_str', 'ftystyle_text': 'style_text', 'ftytext_text': 'fty_text', },
                inplace=True)
            # print('AAAAAAAAAAAAAAAAAAAAAAA',df_plan[df_plan['group_text']=='A04'])

            # df_erp_plan['dailyqty_int'] = 9999
            df_erp_plan['dailyqty_int'] = df_erp_plan['QTY']
            df_erp_plan['qty_int'] = 1
            df_erp_plan['prod_date'] = firstday  # datetime.datetime.now().date()
            df_erp_plan['pocrd_date'] = firstday  # datetime.datetime.now().date()
            df_erp_plan['buy_text'] = 'PKI PLAN'  #有些BUY 是數字，所以不能用來判斷 ，改成MPO
            df_erp_plan['mpo_text'] = 'PKI PLAN'
            # df_erp_plan['season_text'] = 'SEA'
            df_erp_plan['season_text'] = df_erp_plan['pmon_str']
            # df_erp_plan['planno1_int'] = 1.5
            # df_erp_plan['planno2_int'] = 1.5
            # index = ['班組', "目標日期", '客戶', 'BUY', 'MPO', "季節", '款號', '生產月', "planno1_int",
            #          "planno2_int", '日均產量', '同款'],

            # df_plan = df_plan.append(df_erp_plan)
            df_plan = pd.concat([df_plan, df_erp_plan], ignore_index=True)
            df_plan.fillna(1, inplace=True)

            ###################################################33

            # df_plan['po_type'] = 'PO'
            # df_plan.info()
            # df_plan.pop('同款')
            # df_plan = pd.merge(df_plan, df_stylefty[['季節', '款號', '同款']], on=['季節', '款號'], how='left')

            # *****************  取unplan
            PO_erp_column_names = [field.name for field in PO_erp._meta.fields]
            Style_fty_ERP_column_names = [field.name for field in Style_fty_ERP._meta.fields]
            df_po = pd.DataFrame.from_records(
                PO_erp.objects.filter(season_text__in=season_list, ftyname_text__in=faclist).values(),columns=PO_erp_column_names)  # 要排除CANcEL 訂單

            # 刪除MPO交期已過
            # df_po.rename(columns={'style_text':'erp_style_text'},inplace=True)
            # df_po.rename(columns={'ftystyle_text':'style_text',},inplace=True)
            # df_po.rename(columns={'erp_style_text':'ftystyle_text'},inplace=True)
            # 先DROP 掉 PRE
            df_po = df_po[(df_po['ftyname_text'] != 'PRE')]
            df_po['MPOCRD_MAX'] = df_po.groupby('mpo_text')['pocrd_date'].transform('max')
            df_po = df_po[df_po['MPOCRD_MAX'] > datetime.datetime.now().date()]

            # idx = df_po.groupby(['mpo_text'])['pocrd_date'].transform(max)
            # idx1 = idx == df_po['pocrd_date']
            # df_po = df_po[idx1]

            df_facplan = pd.DataFrame.from_records(
                Plan_erp.objects.filter(planmon_text__lte=mon_list, ftytext_text__in=faclist).values())
            # print('AAAAAAAAAAAAAAAAAAAAAAA', df_facplan[df_facplan['group_text'] == 'A04'])

            df_fcs = Polist.objects.get_unplan_FORMAT('FCS', season_list)  # 直接返回了df
            df_fcs['po_type'] = 'FCS'

            df_price = pd.DataFrame.from_records(Style_FOBIE.objects.all().values())
            df_lt = pd.DataFrame.from_records(Style_lt.objects.all().values())

            df_Material_set = pd.DataFrame.from_records(Material_set.objects.all().values())

            # 獲取模型的所有字段名

            df_erp_style_fty = pd.DataFrame.from_records(
                Style_fty_ERP.objects.filter(season_text__in=season_list, proctype_text__isnull=False).values(
                    'season_text', 'ftystyle_text',
                    'proctype_text').distinct(), columns=Style_fty_ERP_column_names)
            df_erp_style_fty = df_erp_style_fty.drop_duplicates(subset=['season_text','style_text', ], keep='last')
            # 核心
            df_ttl, df_polist = pygen_unplan(df_facplan, df_po, df_fcs, df_price, df_lt, df_Material_set,
                                             df_erp_style_fty)
            # *****************  取unplan
            if request.is_ajax():
                ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())

            myfilename = settings.MEDIA_ROOT + u'\\rpt\\E中排程fac_' + ext + '.xlsx'

            filelist = pygen_fcs_plan(df_holiday, df_plan, df_polist, myfilename)
            ret = ''
            for fac in filelist:
                ret = ret + '<a href = ' + settings.MEDIA_URL + u'rpt\\E中排程' + fac + '_' + ext + '.xlsx' + '>E小排程' + fac + '</a><br>'
            return JsonResponse(ret, safe=False)


@staff_member_required
def Gen_unplan_xls(request):  # 未排数
    if request.method == "GET":
        obj = Gen_unplan_xlsForm()
        context = {'myform': obj, 'fileurl': settings.MEDIA_URL}
        return render(request, 'prdrpt_gen_unplan_xls.html', context=context)


def Gen_unplan_xlsAjax(request):  # 未排数
    if request.method == "POST":
        form_ojb = Gen_unplan_xlsForm(request.POST)
        mon_list = []
        if form_ojb.is_valid():
            # 花了3小時才找到你
            mon_list = form_ojb.cleaned_data["mon_choice"]
            season_list = form_ojb.cleaned_data["season_choice"]
            # 為START,SMS,KCO增設
            season_list.append('NONE')

            df_po = pd.DataFrame.from_records(
                PO_erp.objects.filter(season_text__in=season_list).values())  # 要排除CANcEL 訂單
            # 刪除MPO交期已過
            # df_po.rename(columns={'style_text':'erp_style_text'},inplace=True)
            # df_po.rename(columns={'ftystyle_text':'style_text',},inplace=True)
            # df_po.rename(columns={'erp_style_text':'ftystyle_text'},inplace=True)
            df_po = df_po[(df_po['ftyname_text'] != 'PRE')]
            df_po['MPOCRD_MAX'] = df_po.groupby('mpo_text')['pocrd_date'].transform('max')
            df_po = df_po[df_po['MPOCRD_MAX'] > datetime.datetime.now().date()]

            # 用工廠款號代替款號
            # idx = df_po.groupby(['mpo_text'])['pocrd_date'].transform(max)
            # idx1 = idx == df_po['pocrd_date']
            # df_po = df_po[idx1]

            df_plan = pd.DataFrame.from_records(Plan_erp.objects.filter(planmon_text__lte=mon_list).values())
            df_plan['po_type'] = 'PO'
            # df_lastday= Plan_erp.objects.get_Plan_lastday_group()
            # 銷樣沒有進入
            # df_fcs = Polist.objects.get_unplan_FORMAT('FCS', season_list)  # 直接返回了df, #df
            df_fcs = Polist.objects.get_unplan_FORMAT('FCS', season_list)  # FCS 所有SEASON 用ALL
            df_fcs['po_type'] = 'FCS'
            # 要全部帶入嗎
            # df_stylefty = pd.DataFrame(
            #     Style_fty.objects.filter(season_text__in=season_list).values('id', 'season_text', 'style_text',
            #                                                                  'Similar_text',
            #                                                                  'factoryname_text'))
            df_price = pd.DataFrame.from_records(Style_FOBIE.objects.all().values())
            df_lt = pd.DataFrame.from_records(Style_lt.objects.all().values())
            df_Material_set = pd.DataFrame.from_records(Material_set.objects.all().values())

            if request.is_ajax():
                ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
                myfilename = settings.MEDIA_ROOT + u'\\rpt\\E未排數_' + ext + '.xlsx'
                # print(df_fcs.head())
                # 設置觸動存到服務器
                print('unplaned..................................................................')
                df_erp_style_fty = pd.DataFrame.from_records(
                    Style_fty_ERP.objects.filter(season_text__in=season_list, proctype_text__isnull=False).values(
                        'season_text', 'ftystyle_text',
                        'proctype_text').distinct())
                df_erp_style_fty = df_erp_style_fty.drop_duplicates(subset=['season_text', 'ftystyle_text', ], keep='last')
                # ~Q(variable_values='')
                df_ttl, df = pygen_unplan(df_plan, df_po, df_fcs, df_price, df_lt, df_Material_set, df_erp_style_fty)

                # 实际单结果没有湖北
                # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
                # df.to_excel(writer, sheet_name='df_plan', index=True)
                # writer.close()
                df['工廠'] = df['工廠'].fillna('TBA')
                faclist = df['工廠'].unique()
                writer = pd.ExcelWriter(myfilename, engine='openpyxl', date_format='mm/dd')

                df.to_excel(writer, sheet_name='PO PLAN', index=False)
                # 更新數據庫

                query = UNPlAN.objects.all()
                query.delete()
                # UNPLAN FOB 已經改名，需要另外
                data = dict_diangoChange(df, 'UNPLAN', True)
                data["MaterialPO_date"] = data['pocrd_date']+timedelta(-35) #datetime.date(2099, 12, 31)
                data["upplanamt_float"] = 0
                # 標准到廠日期，改為存放系列，這裏上傳不到，先粗魯改一改
                # data.drop(columns=['MaterialPO_date','upplanamt_float'], inplace=True)

                UNPlAN.objects.bulk_create(
                    UNPlAN(**vals) for vals in data.to_dict('records')
                )

                # df_ttl.to_excel(writer, sheet_name='PO TTL', index=True)
                # df_lastday.to_excel(writer, sheet_name='last', index=False)

                # 3/22 只列出'TBA'

                for fac in faclist:
                    if fac == 'TBA':
                        # df[df['工廠'] == fac].to_excel(writer, sheet_name=fac, index=False)
                        df[df['fty_text'] == fac].to_excel(writer, sheet_name=fac, index=False)

                # 改成取全部，列出廠區不一樣和'TBA'
                # STYLE_LIST = Polist.objects.filter(bulk_text='實際單', planfty_text='TBA',
                #                                    sea_text__in=season_list).values('style_text').distinct()
                STYLE_LIST = Polist.objects.filter(bulk_text='實際單',
                                                   sea_text__in=season_list).values('style_text').distinct()

                # 從款式廠區列出這些款號的info
                data = Style_fty.objects.filter(style_text__in=STYLE_LIST.values_list('style_text'),
                                                season_text__in=season_list, ).values('season_text',
                                                                                      'style_text', 'factoryname_text',
                                                                                      'style_type_text',
                                                                                      'basestyle_text', 'Similar_text',
                                                                                      'proctype_text')

                # 再從ERP中讀出對應的款號（加了A,B,C),要先有工廠款號
                dataerp = pd.DataFrame.from_records(
                    PO_erp.objects.filter(season_text__in=season_list, pocrd_date__gt=datetime.date.today(),
                                          ftystyle_text__in=list(data.values_list('style_text', flat=True))).values(
                        'customer_text', 'season_text', 'style_text', 'ftystyle_text', 'ftyname_text', 'Similar_text',
                        'basestyle_text', 'fabric_int', 'schcode_text', 'proctype_text', 'prodtype_text').distinct())

                dataerp.rename(columns={"Similar_text": "erp_Similar_text", "basestyle_text": "erp_basestyle_text",
                                        "proctype_text": "erp_proctype_text", "ftyname_text": "erp_ftyname_text",
                                        "prodtype_text": "erp_prodtype_text", }, inplace=True)
                # 再批回STYLE_LIST
                df_style = pd.DataFrame.from_records(data)
                # df_style.rename(columns={"style_text": "style_text_sty", }, inplace=True)
                dataerp = pd.merge(dataerp, df_style, left_on=['season_text', 'ftystyle_text'],
                                   right_on=['season_text', 'style_text'], suffixes=("", "_S"), how='left')

                # factoryname_text 是網頁, 只比較交期未到的
                # datadiff = dataerp[(dataerp['factoryname_text'] != dataerp[
                #     'ftyname_text'])]  # &((dataerp['mpo_text']).str.endswith('S')==False)
                datadiff = dataerp[(dataerp['factoryname_text'] != dataerp['erp_ftyname_text']) |
                                   (dataerp['Similar_text'] != dataerp['erp_Similar_text']) |
                                   (dataerp['proctype_text'] != dataerp['erp_proctype_text'])
                                   ]
                # df[(df['工廠'] != df['文件廠區']) | (df['文件款式類型'] != df['style_type_text']) | (
                #             df['加工類型'] != df['proctype_text']) | (df['文件同款'] != df['Similar_text']) | (
                #                     df['基本款'] != df['basestyle_text'])]
                #
                # 'style_type_text',
                # 'basestyle_text', 'Similar_text',
                # 'proctype_text')

                datadiff['所屬客戶'] = datadiff['customer_text']
                datadiff['系列'] = ''
                datadiff['Group Name'] = ''
                # datadiff['充絨口數'] = ''
                # datadiff['單頭機IE'] = ''

                dfstyleerp = pd.DataFrame.from_records(Style_fty_ERP.objects.all().values())
                dfstyleerp = dict_diangoChange(dfstyleerp, 'Style_fty_ERP', False)
                datadiff = pd.merge(datadiff, dfstyleerp[['客戶', '季別', 'STYLE', '充絨口數', '單頭機IE']],
                                    left_on=['customer_text', 'season_text', 'style_text'],
                                    right_on=['客戶', '季別', 'STYLE'], how='left')

                datadiff = datadiff[
                    ['所屬客戶', 'customer_text', 'season_text', 'style_text', '系列', 'ftystyle_text', 'erp_ftyname_text',
                     'style_type_text', 'Group Name', 'basestyle_text', 'erp_basestyle_text', 'erp_Similar_text',
                     'erp_proctype_text',
                     'fabric_int', 'schcode_text',
                     '充絨口數', '單頭機IE', 'style_text_S', 'factoryname_text', 'Similar_text', 'proctype_text',
                     'erp_prodtype_text',
                     ]]
                datadiff.to_excel(writer, sheet_name='ERP(ftyname)',
                                  index=False)

                datadiff = datadiff[
                    ["season_text", "ftystyle_text", "factoryname_text", 'erp_ftyname_text', "customer_text",
                     "style_type_text", 'erp_prodtype_text',
                     "basestyle_text", "erp_basestyle_text", "Similar_text", "erp_Similar_text", 'proctype_text',
                     'erp_proctype_text', ]]
                # datadiff = datadiff.drop_duplicates(subset=["season_text","style_text","factoryname_text","customer_text","style_type_text","basestyle_text","Similar_text",'ftyname_text', 'erp_Similar_text'], keep='last')
                datadiff = datadiff.drop_duplicates(subset=["season_text", "ftystyle_text", ], keep='last')
                datadiff.rename(columns={"ftystyle_text": "style_text", }, inplace=True)
                datadiff.to_excel(writer, sheet_name='WEB(ftyname)',
                                  index=False)
                # dataerp[(dataerp['factoryname_text'] != dataerp['ftyname_text']) | (
                #         dataerp['factoryname_text'] == 'TBA')].to_excel(writer, sheet_name='ERP(ftyname)',
                #                                                         index=False)

                # dataerp[[
                #     'customer_text', 'season_text', 'style_text', 'ftystyle_text', 'factoryname_text', 'style_type_text', 'basestyle_text', 'Similar_text', 'proctype_text','ftyname_text']].to_excel(
                #     writer, sheet_name='ERP', index=False)
                # 寫一個給   ERP 導入款號

                # 取ERP實際單的廠區和網面的不一樣

                writer.close()

                addformula(myfilename, ','.join(faclist))  # ALL means all sheets

                ret = ''
                # for k in result:
                #     ret = ret + '<div>' + k + ':' + result[k] + '</div>'
                ret = ret + '<div>使用以下鏈接下載文件</div>'
                ret = ret + '<a href = ' + settings.MEDIA_URL + u'rpt\\E未排數_' + ext + '.xlsx' + '>E未排數' + '</a><br>'
                return JsonResponse(ret, safe=False)



@staff_member_required
def GenRpt_plan_layout(request):  # 上傳中排程
    user = User.objects.get(id=request.user.id)
    # session_key = request.session.session_key
    # if not session_key:
    #     request.session.create()  # 為未登錄用戶創建會話
    #     session_key = request.session.session_key
    if request.method == 'POST':
        form = UploadFileForm(request.POST, request.FILES)
        if form.is_valid():
            # upfilename = os.path.join(settings.MEDIA_ROOT, form.myname)
            instance = UploadFile(myfile=request.FILES['myfile'])
            instance.save()
            Log_user.objects.create(user=user, level='INFO', message='文件上傳成功',task_id='1',progress='GenRpt_plan_layout')
            the_file_name = settings.MEDIA_ROOT + '\\files\\' + str(instance.myfile.name).split("/")[-1]
            # read_frame 碰到 primary 會出錯，要用
            # df_price = read_frame(qs=price_obj)
            price_obj = Style_FOBIE.objects.all().values('season_text__name', 'style_text', 'ie_float',
                                                         'fob_float').order_by('season_text__name')
            df_price = pd.DataFrame(list(price_obj),
                                    columns=['season_text__name', 'style_text', 'ie_float', 'fob_float'])
            df_style = pd.DataFrame.from_records(
                Style_fty.objects.all().values('season_text__name', 'style_text', 'Similar_text'))
            Log_user.objects.create(user=user, level='INFO', message='取得FOB FROM STYLE_FOBIE', task_id='2',
                                    progress='GenRpt_plan_layout')

            # df_price = pd.DataFrame.from_records(Style_FOBIE.objects.all().values())
            # 返回了文件和mytablw2
            resultfile, df_plan = pygen_layout(the_file_name, df_price, df_style)
            outputname = 'pki_layout.xlsx'

            # 將中排程存起來
            # 先刪除對應的工廠，再存起來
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
                customer_text=record['客户'],
                season_text=record['季節'],
                prod_date=record['目標日期'],
                qty_int=record['目標數'],
                pocrd_date=record['最新交期'],
                fty_text=record['工廠'],
                pmon_str=record['生產月'],
                lt_decimal=record['天數'],
                fob_float=record['報價單價'],
                ie_float=record['IE'],
                fobamt_float=record['金額'],
                ieamt_float=record['總IE'],
                planno1_int=record['planno'],
                planno2_int=record['planno2'],
                dailyqty_int=record['日目標'],

            ) for record in df_records]
            # model_instances.save()
            Fcs_Dialy.objects.bulk_create(model_instances, ignore_conflicts=True)

            response = StreamingHttpResponse(readFile(resultfile))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response
            # ******************** 完成文件給下載 *************************#
    else:
        form = UploadFileForm()
    return render(request, 'prdrpt_gen_plan_layout.html', {'myform': form,'user':user})

@staff_member_required
def GenRpt_plan_layout2(request):  # 上傳中排程NEW
    if request.method == 'POST':
        form = UploadFileForm(request.POST, request.FILES)
        if form.is_valid():
            # upfilename = os.path.join(settings.MEDIA_ROOT, form.myname)
            instance = UploadFile(myfile=request.FILES['myfile'])
            instance.save()
            the_file_name = settings.MEDIA_ROOT + '\\files\\' + str(instance.myfile.name).split("/")[-1]
            #
            # price_obj = Style_FOBIE.objects.all().values('season_text__name', 'style_text', 'ie_float',
            #                                              'fob_float').order_by('season_text__name')
            # df_price = pd.DataFrame(list(price_obj),
            #                         columns=['season_text__name', 'style_text', 'ie_float', 'fob_float'])
            # df_style = pd.DataFrame.from_records(
            #     Style_fty.objects.all().values('season_text__name', 'style_text', 'Similar_text'))

            # dtypes = {'date': datetime.datetime, '最新交期': datetime.datetime,'標准到廠期': datetime.datetime}

            df_plan = pd.read_excel(
                the_file_name,
                sheet_name='DAILY',
                header=0,
                index_col=None,
                parse_dates=['date', '最新交期', '標准到廠期'],
                na_values=[''],
                converters={'BUY': str, '配套期': str}
            )
            # df_plan = pd.read_excel(the_file_name, sheet_name='DAILY', header=0, index_col=None, dtype=dtypes,
            #                         na_values=[''], converters={'BUY': str, '配套期': str})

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
            response = HttpResponse('<h1>完成</h1>')
            return response
            # ******************** 完成文件給下載 *************************#
    else:
        form = UploadFileForm()
    return render(request, 'prdrpt_gen_plan_layout.html', {'myform': form})


# def readFile(filename, chunk_size=512):
#     with open(filename, 'rb') as f:
#         while True:
#             c = f.read(chunk_size)
#             if c:
#                 yield c
#             else:
#                 break


def GenRpt_plan_layoutAjax(request):
    ret = '成功'

    instance = UploadFile(myfile=request.myform)
    instance.save()
    if request.is_ajax():
        return JsonResponse(ret, safe=False)
    # if request.method == 'POST':
    #     form = UploadFileForm(request.POST, request.FILES)
    #     if form.is_valid():
    #         # upfilename = os.path.join(settings.MEDIA_ROOT, form.myname)
    #         instance = UploadFile(myfile=request.FILES['myfile'])
    #         instance.save()
    #         ret=instance.myfile.name


# def GenRpt_auto_plan(request):
#     if request.method == 'POST':
#         form = UploadFileForm(request.POST, request.FILES)
#         if form.is_valid():
#             instance = UploadFile(myfile=request.FILES['myfile'])
#             instance.save()
#             the_file_name = settings.MEDIA_ROOT + '\\files\\' + str(instance.myfile.name).split("/")[-1]
#
#             ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
#             myfilename = settings.MEDIA_ROOT + u'\\rpt\\E自動分配排程_' + ext + '.xlsx'
#             resultfile = pygen_auto_plan(the_file_name,myfilename)
#
#             outputname = 'pki_auto.xlsx'
#
#             response = StreamingHttpResponse(readFile(resultfile))
#             response['Content-Type'] = 'application/octet-stream'
#             response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
#
#             return response
#             # ******************** 完成文件給下載 *************************#
#     else:
#         form = UploadFileForm()
#     return render(request, 'prdrpt_gen_auto_plan.html', {'myform': form})


# def GenRpt_auto_planAjax(request):
#     ret = '成功'

#     instance = UploadFile(myfile=request.myform)
#     instance.save()
#     if request.is_ajax():
#         return JsonResponse(ret, safe=False)


# def GenRpt_pcpo(request):
#     if request.method == "GET":
#         obj = Gen_pcpo_Form()
#         context = {'myform': obj}
#         return render(request, 'prdrpt_gen_pcpo_xls.html', context=context)
#
# def GenRpt_pcpoAjax(request):
#     if request.method == "POST":
#         form_ojb = Gen_pcpo_Form(request.POST)
#         if form_ojb.is_valid():
#             buy_list = form_ojb.cleaned_data["buy_choice"]
#             f1 = BaseFile.objects.get(myname='采購綜合查詢', mydesc=buy_list).myfile.path
#             # f2 = BaseFile.objects.get(myname='應付評價',mydesc=buy_list).myfile.path
#             f2 = pd.DataFrame.from_records(
#                 Notes_payable.objects.filter(buy_text=buy_list).values())
#
#             if request.is_ajax():
#                 ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
#                 myfilename = settings.MEDIA_ROOT + u'\\rpt\\E材料進度_' + ext + '.xlsx'
#                 # print(df_fcs.head())
#                 df = pygen_pcpo(f1, f2)  # 當F2沒有記錄時時有問題
#                 query = Material_status.objects.filter(buy_text__contains=buy_list)  # 因為BUY變數數字
#                 query.delete()
#                 data = dict_diangoChange(df, 'Material_status', True)
#                 Material_status.objects.bulk_create(
#                     Material_status(**vals) for vals in data.to_dict('records')
#                 )
#                 writer = pd.ExcelWriter(myfilename, engine='openpyxl', date_format='mm/dd')
#                 df.to_excel(writer, sheet_name='材料進度', index=False)
#
#                 writer.close()
#                 formatpcpo(myfilename)
#
#                 ret = ''
#                 # for k in result:
#                 #     ret = ret + '<div>' + k + ':' + result[k] + '</div>'
#                 ret = ret + '<html><div>使用以下鏈接下載文件</div>'
#                 ret = ret + '<a href = ' + settings.MEDIA_URL + u'rpt\\E材料進度_' + ext + '.xlsx' + '>E材料進度' + '</a><br></html>'
#                 return JsonResponse(ret, safe=False)

# def GenRpt_pcpo2(request):
#     if request.method == 'POST':
#         form = Gen_pcpo_Form(request.POST, request.FILES)
#         if form.is_valid():
#             instance = UploadFile(myfile=request.FILES['myfile'])
#             instance.save()
#
#             the_file_name = settings.MEDIA_ROOT + '\\files\\' + str(instance.myfile.name).split("/")[-1]
#
#             ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
#             myfilename = settings.MEDIA_ROOT + u'\\rpt\\matrialset_' + ext + '.xlsx'
#             resultfile = pygen_pcpo2(the_file_name,myfilename)
#
#             outputname = 'materialset.xlsx'
#
#             response = StreamingHttpResponse(readFile(resultfile))
#             response['Content-Type'] = 'application/octet-stream'
#             response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
#
#             return response
#             # ******************** 完成文件給下載 *************************#
#     else:
#         form = Gen_pcpo_Form()
#     return render(request, 'prdrpt_gen_pcpo2.html', {'myform': form})


# def GenRpt_pcpo2Ajax(request):
#     ret = '成功'

#     instance = UploadFile(myfile=request.myform)
#     instance.save()
#     if request.is_ajax():
#         return JsonResponse(ret, safe=False)

def GenRpt_tmykk(request):
    if request.method == 'POST':
        form = Gen_pidate_Form(request.POST, request.FILES)
        if form.is_valid():
            instance = UploadFile(myfile=request.FILES['myfile'])
            instance.save()

            the_file_name = settings.MEDIA_ROOT + '\\files\\' + str(instance.myfile.name).split("/")[-1]

            ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
            myfilename = settings.MEDIA_ROOT + u'\\rpt\\YKK_' + ext + '.xlsx'
            resultfile = pygen_tmykk(the_file_name, myfilename)

            outputname = 'vendorPI.xlsx'

            response = StreamingHttpResponse(readFile(resultfile))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response
            # ******************** 完成文件給下載 *************************#
    else:
        form = Gen_pidate_Form()
    return render(request, 'prdrpt_gen_tmykk.html', {'myform': form})


def GenRpt_tmykkAjax(request):
    ret = '成功'

    instance = UploadFile(myfile=request.myform)
    instance.save()
    if request.is_ajax():
        return JsonResponse(ret, safe=False)


def Gen_pidate_xls(request):
    if request.method == 'POST':
        form = Gen_pidate_Form(request.POST, request.FILES)
        if form.is_valid():
            instance = UploadFile(myfile=request.FILES['myfile'])
            instance.save()
            vendor = form.cleaned_data["vendor_choice"]
            the_file_name = settings.MEDIA_ROOT + '\\files\\' + str(instance.myfile.name).split("/")[-1]

            ext = '{:%Y%m%d%H%M%S}'.format(datetime.datetime.now())
            myfilename = settings.MEDIA_ROOT + u'\\rpt\\YKK_' + ext + '.xlsx'
            resultfile = pygen_pidate(vendor, the_file_name, myfilename)

            outputname = 'vendorPI.xlsx'

            response = StreamingHttpResponse(readFile(resultfile))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response
            # ******************** 完成文件給下載 *************************#
    else:
        form = Gen_pidate_Form()
    return render(request, 'prdrpt_gen_pidate_xls.html', {'myform': form})


def Gen_pidate_xlsAjax(request):
    ret = '成功'
    instance = UploadFile(myfile=request.myform)
    instance.save()
    if request.is_ajax():
        return JsonResponse(ret, safe=False)
