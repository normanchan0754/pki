from . import views_search, views_plan, VERCEL, view_logs, views, view_weekplan, views_lean, views_reports, views_json, \
    barcode_json, machines, view_litegraph, views_tools, view_machines, scancode, dailymanage, gen_qrcode, Gen_pdfrpt, \
    progress_views,views_analysis,views_sunrise,views_jsonrpt,views_barcode_cutting as bc_views,views_dailyplan,views_pmp,views_pmp_global
from django.urls import path, re_path
from django.contrib import admin
# from django.conf.urls import url
from django.conf.urls.static import static
from django.conf import settings
from pki.search.views import global_search, global_search_api
from . import views_exception
from . import views_notes
from . import plan_target_check_views
from . import views_monthpic
app_name = 'pkiapp'

urlpatterns = [path('', views.index, name="index"), path('26/', views.index26, name="index26"),
    path('prd/plan-target-check/', plan_target_check_views.plan_target_check_page, name='plan_target_check'),
    path('prd/plan-target-check/data/', plan_target_check_views.plan_target_check_api, name='plan_target_check_api'),

    # 在 urlpatterns 裡加
    path('prd/exception/', views_exception.exception_board, name='exception_board'),
    path('common/commongetlogs/', view_logs.common_get_logs, name='common_get_logs'),  # 開始任務
    # path('prd/start_task/', views.start_task, name='start_task'),  # 開始任務
    # path('prd/get_progress/', views.get_progress, name='get_progress'),  # 獲取進度
    # re_path(r'^prd/dailycmt/(?P<fac>)/(?P<lt>)/$', views.dailycmt, name='cmt'),
    path("prd/daily-health/", views.daily_health, name="daily_health", ),
    path("task-monitor/", progress_views.task_monitor, name="task_monitor", ),
    path("task-monitor/data/", progress_views.task_monitor_data, name="task_monitor_data", ),
    path("task-monitor/log/<int:task_id>/", progress_views.task_monitor_log, name="task_monitor_log", ),
    path('prd/cmtheatmap/<fac>/', views.cmt_heatmap, name='cmtheatmap'),
    path('prd/showprogress1/', views.test_progress1, name='test_progress1'),
    path('prd/showprogress/', views.show_progress, name='show_progress'),
    path('prd/processdata/', views.process_data, name='process_data'),
    path('prd/dashboard/', views.dashboard, name='dashboard'),  # 匯總表
    path('prd/jsonnotestrace/', views_json.json_notes_trace, name='json_notes_trace'),  # 記事本
    path('prd/notes/due-soon/', views_notes.notes_due_soon, name='notes_due_soon'),
    path('prd/notes/file/<int:pk>/', views_notes.notes_file, name='notes_file'),
    path('prd/notes/', views_notes.notes_page, name='notes_page'),
    path('prd/notes/<int:pk>/<str:action>/', views_notes.notes_action, name='notes_action'),
    path('prd/jsonnotesgroup/<fac>/', views_json.json_notes_group, name='json_notes_group'),  # 記事本
    path('prd/calendar/<fac>/', views.calendar, name='calendar'),  # 日历表
    path('prd/json_event/<jsondata>/', views_json.jons_event, name='json_event'),  # 今天轉款
    path('prd/changefield/', views.change_field, name='change_field'),  # 統一輸入
    # path('prd/changefield/<model>/<field>/<pklist>/<simvalue>/', views.change_field, name='change_field'),  # 統一輸入
    # (r'^view/(?P<item_id>[^=]+)=/(?P<changekey>\w+)/$', 'view')
    # just for json
    path('prd/prdplan/<jsondata>/', views.prdplan, name='prdplan'),  # 以下用prdplan  和 prdplanqty 是form 的差別
    # 這裏要大改，將參數改為動態參數問號
    path('prd/jsonposch/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_po_sch,
         name='json_po_sch'),  # FCS 的訂單表天表
    path('prd/jsonfacsch/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_fac_sch,
         name='json_fac_sch'),  # 中排程產值
    # path('prd/jsonfacfob/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_fac_fob,
    #      name='json_fac_fob'),  # 實際產值地表
    path('prd/jsonfacact/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_fac_act,
         name='json_fac_act'),  # 小排程產值
    path('prd/jsonfacoutput/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/',
                    views_json.json_fac_output, name='json_fac_output'),  # 合并報表,小排程產值和實際產值

    path('prd/ftykpi/', views_json.json_ftykpi, name='ftykpi'),  # 以下用prdplan  和 prdplanqty 是form 的差別
    path('prd/json/ftykpi/efficiency/', views_json.json_ftykpi_efficiency, name='json_ftykpi_efficiency', ),
    path('prd/json/ftykpi/trend/', views_json.json_ftykpi_trend, name='json_ftykpi_trend', ),
    path('prd/json/ftykpi/factory-trend/', views_json.json_ftykpi_factory_trend, name='json_ftykpi_factory_trend', ),
    path('prd/prdplanqty/<jsondata>/', views.prdplanqty, name='prdplanqty'),  # 以下三個用prdplanqty
    path('prd/jsonfactarqtyget/<fac>/<mon>/<fobqty>', views_json.json_fac_targetqty, name='json_fac_targetqty'), # 小排程目標
    path('prd/jsonplancompare/<fac>/<mon>/<fobqty>', views_json.json_plancompare, name='json_plancompare'), # 中小排目標比較
    path('prd/jsonfacfobcmt/<fac>/<mon>/<fobqty>', views_json.json_fac_fobcmt, name='json_fac_fobcmt'),  # 小排程時均
    path('prd/jsonyearfob/<halfyear>', views_json.json_year_fob, name='json_year_fob'),  # 產值計畫
    path('prd/jsonfacCapacity/<fac>/<mon>/<fobqty>', views_json.json_fac_Capacity, name='json_fac_Capacity'),  # 小排程產能
    path('prd/jsonRapCapacity/<fac>/<mon>/<fobqty>', views_json.json_Rap_Capacity, name='json_Rap_Capacity'),  # RAP 產能
    path('prd/jsonDownCapacity/<fac>/<mon>/<fobqty>', views_json.json_Down_Capacity, name='json_Down_Capacity'), # 充絨 產能
    path('prd/jsonDownFillplan/<fac>/<mon>/<fobqty>', views_json.json_DownFillplan, name='json_Down_Fillplan'),  # 充絨機計劃
    path('prd/jsoncmtsort/<int:lt>/<sort>/<int:countn>', views_json.json_cmtsort, name='json_cmtsort'),  # 充絨機計劃
    path('prd/oabalance/<int:lt>/<MPO>/<SIZE>/', views.rpt_pooa_balance, name='oabalance'),  # OA 多出来的数量
    path('prd/jsonoabalance/<int:crdlt>/<MPO>/<SIZE>/', views_json.json_pooa_balance, name='json_pooabalance'),  # 充絨機計劃
    path('prd/jsonwip/<fac>/<mon>/<fobqty>', views_json.json_wip, name='json_wip'),  # 小排程產能
    path('prd/balanceexcel/<type>', views.balance_excel, name='balance_excel'),  # 以下三個用prdplanqty
    path('prd/jsonbalanceexcel/<choised>', views_json.json_balance_excel, name='json_balance_excel'),  # 天地表
    path('prd/jsonlearningcurve/<mon1>/<mon2>/<fac>/<onlylast>/<lt>/', views_json.json_Learning_Curve,
         name='jsonlearningcurve'),  # 小排程產能
    path('prd/learning_curve/', views.Learning_Curve, name='learningcurve'),  # 學習曲線
    # 充絨 產能
    # 圖片
    path('prd/rptplanpic/', views.planpic, name='planpic'),  # 中排程表圖片，先擇月份
    path('prd/jsonplanpic/', views_json.json_planpic, name='json_planpic'),  # 中排程表圖片，先擇月份
    path('prd/planpics/', views.planpics.as_view(), name='planpicsview'),  # 中排程表圖片，先擇月份
    path('prd/rpthistorypic/', views.historypic, name='historypic'),  # 歷史排程
    path('prd/rptpolistpic/', views.polistpic, name='polistpic'),  # polist圖片，先擇月份
    # 中小程程進度
    path('prd/poprogpki/', views.poprogpki, name='poprogpki'),  # 訂單進度wip
    path('prd/fcsplanjons/', views.get_poprog_pki_df, name='get_poprog_pki_df'),  # 訂單和小排目標日期
    # 包裝積壓
    path('prd/poprogware/<fac>/<showtotal>', views.poprogware, name='poprogware'),  # 包裝進度
    path('prd/poprogwarejons/<fac>/<showtotal>', views.get_poprogware_df, name='get_poprogware_df'),  # 包裝進度
    # 排程和貨期
    path('prd/schNcrd/<fac>/', views.schNcrd, name='schNcrd'),  # 排程和貨期
    path('prd/schNcrdjons/<fac>/', views.get_schNcrd_df, name='get_schNcrd_df'),  # 排程和貨期
    path('prd/jsonschNcrd/<fac>/', views_json.json_schNcrd, name='json_schNcrd'),  # 排程和貨期
    path('prd/jsonschschCO/<fac>/', views_json.json_schCO, name='json_schCO'),  # 排程和翻單
    # 小排程進度
    path('prd/check_planprog/<mon>/<fac>/', views.check_planprog, name='check_planprog'),  # 小排程訂單進度
    # 各種分析報表
    # path('prd/analysisRpt/', views.analysis_Rpt, name='analysis_Rpt'),  # 分析報表
    path('prd/analysisview/', views.analysisView.as_view(), name='analysisview'),  # 分析報表
    path('prd/analysisview/dashboard/', views_json.json_dashboard, name='json_dashboard'),  # DASHBOARD 資料
    path('prd/analysisview/dashboard/options/', views_json.json_dashboard_options, name='json_dashboard_options'),  # DASHBOARD 篩選選項
    path('prd/orderanalysis/', views.orderAnalysisView.as_view(), name='orderanalysis'),  # 訂單分析
    path('prd/orderanalysis/data/', views_json.json_orderanalysis, name='json_orderanalysis'),  # 訂單分析資料
    path('prd/orderanalysis/options/', views_json.json_orderanalysis_options, name='json_orderanalysis_options'),  # 訂單分析篩選選項
    path('prd/orderanalysis/catalog-data/', views_json.json_orderanalysis_catalog, name='json_orderanalysis_catalog'),  # 分類統計
    path('prd/inventory/', views.inventoryForecastView.as_view(), name='inventory_forecast'),  # 庫存預計
    path('prd/inventory/data/', views_json.json_inventory, name='json_inventory'),  # 庫存預計資料
    path('prd/inventory/save/', views_json.json_inventory_save, name='json_inventory_save'),  # 庫存預計：儲存期初 / 預計產值
    path('prd/inventory/calculate/', views_json.json_inventory_calculate, name='json_inventory_calculate'),  # 庫存預計：計算指定月份的預計產值／產量
    path('prd/jsonanalysis/<str:halfyear>/<str:jsonstr>/<str:vorh>/<str:fieldlist>/', views_json.json_analysis,
         name='json_analysis'), # 分析報表吊掛e
    path('prd/jsonanalysisFMS/<str:halfyear>/<str:fieldlist>/', views_json.json_analysisFMS, name='json_analysisFMS'),
    path('prd/analysisFMSRpt/', views.analysisFMS_Rpt, name='analysisFMS_Rpt'),  # 分析報表吊掛
    # 產值
    path('prd/dailycmt/<str:fac>/<int:lt>/', views.dailycmt, name='cmt'),
    path('prd/dailydeltail/<fac>/<group>/', views.dailydetail, name='cmtdetail'),  # 显示CMT每日明細
    path('prd/dailylastcmt/<int:lt>/', views_json.json_last_cmt, name='json_last_cmt'),  # 最後的效率
    path('prd/dailycustie/<int:lt>/', views_json.json_cust_performance, name='json_cust_performance'),  # 客戶的效率
    path('prd/dailycustqty/<int:lt>/', views_json.json_cust_qty, name='json_cust_qty'),  # 客戶的效率
    # path('prd/changeover/<group>/<start>/<style>/', views_json.jons_changeover, name='jons_changeover'),  # 轉款
    path('prd/dailycmtsort/<int:lt>/<sort>/<int:countn>/', views.cmtsort, name='dailycmt_sort'),  # 暫時不要LA
    # 吊掛線
    # path('prd/sunrise/<constr>/', views.SUNRISE, name='SUNRISE'),  # sunrise
    path('prd/sunrise/<constr>/', views.SUNRISE, name='SUNRISE'),  # sunrise
    path('prd/sunrise2/<constr>/', views.SUNRISE2, name='SUNRISE2'),  # sunrise
    path('prd/sunrise3/', views.SUNRISE3, name='SUNRISE3'),  # sunrise
    path('prd/sunriseTTL/', views.SUNRISETTL, name='SUNRISETTL'),  # sunrise
   path('prd/hanginglines/', views_sunrise.hanginglines, name='hanginglines'),
   path('prd/hanginglines/api/', views_sunrise.hanginglines_api, name='hanginglines_api'),
    # PKI
    path('prd/jsonshowkpi/<catolog>/<dept>/<int:lt>/<showdetail>/', views_json.json_showkpi, name='json_showkpi'), # kpi
    path('prd/prdshowkpi/<catolog>/<dept>/<int:lt>/<showdetail>/', views.showkpi, name='showkpi'),  # KPI 最新做法
    path('prd/prdshowkpiALL/<int:lt>/', views_json.json_showkpiALL, name='showkpiALL'),  # KPI 最近幾月
    # polist 圖片
    # path('prd/STYLEPIC/<styleno>/', views.Style_pic, name='STYLEPIC'),  # 款號返回圖片link
    path('prd/poliststylesearch/<orderfield>/', views.Style_polist_Search, name='Style_polist_Search'),  # POLIST 款式檔
    path('prd/poliststylesearch1208/<orderfield>/', views.Style_polist_Search1208, name='Style_polist_Search1208'),
    # POLIST 款式檔
    path('prd/styledetail/<styleno>/<seano>/', views.style_detail2, name='polist_style_detail'),
    path('prd/stylespec/<int:styleid>/', views.style_spec, name='polist_style_spec'),
    path('prd/stylespecupdate/', views.style_spec_update, name='polist_style_spec_update'),
    path('prd/styleupdatepic/', views.style_update_pic, name='polist_style_update_pic'),
    path('prd/stylespecplay/<styleno>/', views.style_spec_play, name='style_spec_play'),
    path('prd/noimgexcel/', views.stylenoimg_excel, name='stylenoimg_excel'),
    # path('prd/checksimpic/', views.check_simpic, name='check_simpic'),
    path('prd/tools/polist_excel/', views.polist_excel, name='polist_excel'),
    path('prd/tools/polist_pic/', views.polist_pic, name='polist_pic'),  # 一張完整的圖片
    # path('prd/polist_piclist/', views.polist_piclist, name='polist_piclist'),  # 分類的圖片
    path('prd/tools/polist_1piclist/', views.polist_1pic, name='polist1pic'),  # 分類的圖片
    path('prd/tools/month_style_pic/', views_monthpic.month_style_pic, name='month_style_pic'),  # 月款式圖
    path('prd/tools/poliststyledownload/<orderfield>/', views.Style_polist_download, name='Style_polist_download'),
    path('prd/tools/StyleExcelUploadView/', views.StyleExcelUploadView.as_view(), name='StyleExcelUploadView'),
    # 自动输入STYLE
    path('prd/style-autocomplete/', views.StyleAutocompleteView.as_view(), name='style_autocomplete'),
    path('prd/group-autocomplete/', views.GroupAutocompleteView.as_view(), name='group_autocomplete'), # POLIST 款式檔
    path('prd/videosearch/', views.video_search, name='video_search'),
    path('prd/videodetail/<int:pk>/', views.video_detail.as_view(), name='video_detail'),
    path('prd/videocover/<int:pk>/', views.video_set_cover, name='video_set_cover'),
    path('prd/videostream/<int:pk>/', views.video_stream, name='video_stream'),
    path('prd/cart/', views.CartView.as_view(), name='cart'),
    path('prd/addcart/<int:styleid>/', views.addcart.as_view(), name='addcart'),
    path('prd/addpagecart/<str:objlist>/', views.addpagecart, name='addpagecart'),  # (?P<list>[^/]+)/$
    path('prd/delcart/<int:styleid>/', views.DeleteCartView.as_view(), name='delcart'),
    path('prd/clearcart/', views.ClearCartView.as_view(), name='clearcart'),
    path('prd/cartexcel/', views.polist_pic_excel, name='polist_pic_excel'),
    path('prd/addoutsourcing/', views.add_PO_outsourcing, name='addoutsourcing'),
    path('prd/addoapo/', views.add_POOA, name='addoapo'),
    # path('prd/unplanpicexcel/', views.unplan_picView.as_view(), name='unplan_picView'),
    # qc，排程進度
    path('prd/poprog2/', views.poprog2, name='poprog2'),  # QC數,排程數，使用的是生產進度推算
    path('prd/jsonpoprogcal/<fac>/<int:lt>/<searchfield>/<int:showdetail>/', views_json.json_poprog_cal,
         name='json_poprog_cal'),  # QC數等進度
    path('prd/jsonpoprogcal2/', views_json.json_poprog_cal2, name='json_poprog_cal2'),  # QC數等進度
    path('prd/poprog_cal/list/', views.poprog_cal_list_view, name='poprog_cal_list'),
    path('prd/jsondailycustomer/<fac>/<int:lt>/', views_json.json_showdailycustomer, name='json_showdaily_customer'),
    # 每天做了什么客户
    path('prd/jsondailyot/<fac>/<int:lt>/', views_json.json_showdailyot, name='json_showdaily_ot'),  # 每天做了什么客户
    # 工具
    path('prd/Gen_plan_xlsAjax/', views_reports.Gen_plan_xlsAjax, name='Gen_plan_xlsAjax'),
    path('prd/GenRpt_unplan_xls/', views_reports.Gen_unplan_xls, name='GenRpt_unplan_xls'),  # 未排數
    path('prd/Gen_unplan_xlsAjax/', views_reports.Gen_unplan_xlsAjax, name='Gen_unplan_xlsAjax'),
    # path('prd/GenRpt_plan_layout/', views_reports.GenRpt_plan_layout, name='GenRpt_plan_layout'),  # 上傳中排程
    path('prd/GenRpt_plan_layout2/', views_reports.GenRpt_plan_layout2, name='GenRpt_plan_layout2'),  # 上傳中排程2
    path('prd/GenRpt_plan_layoutAjax/', views_reports.GenRpt_plan_layoutAjax, name='GenRpt_plan_layoutAjax'),
    # path('prd/GenRpt_fcs_plan_xls/', views_reports.Gen_fcs_plan_xls, name='GenRpt_fcs_plan_xls'),  # 下載中排程，含sewingM
    path('prd/Gen_fcs_plan_xlsAjax/', views_reports.Gen_fcs_plan_xlsAjax, name='Gen_fcs_plan_xlsAjax'),
    path('prd/GenRpt_playpic/<filenamejson_barcodeKC>/', views.playpic, name='playpic'),
    path('prd/scanqrcode/', views.scanqrcode, name='scanqrcode'),
    path('prd/scanqrcoderesult/', views.scanqrcoderesult, name='scanqrcoderesult'),
    path('prd/generate_qrcode/', gen_qrcode.generate_qrcode, name='generate_qrcode'),
    path('prd/generate_pdf/', bc_views.qrcodeKC_generate_pdf, name='qrcodeKC_generate_pdf'),
    path('prd/scanqrcode/csv/', bc_views.upload_csv, name='scanqrcodecsv'),  # 将CSV传送
    # path('prd/scanqrcode/array/', bc_views.upload_array, name='scanqrcodearray'),  # 将数组传送，正在使用这个
    path('prd/scanqrcode/file/', bc_views.upload_file, name='scanqrcodefile'),  # JSON 传送
    path('prd/qrcode/dept_options/<process>/', bc_views.get_dept_options, name='getdeptoptions'),  # JSON 传送
    path('prd/qrcode/settlement_view/', bc_views.settlement_view, name='settlement_view'),
    path('prd/qrcode/settlement/', bc_views.settlement, name='settlement'),
    path('prd/qrcode/settlement_detail_list/', bc_views.settlement_detail_list, name='settlement_detail_list'),
    path('prd/qrcode/undo_settlement/', bc_views.undo_settlement, name='undo_settlement'),
    path('prd/qrcode/settlement_balance/', bc_views.barcode_KC_balanceXLS, name='barcode_KC_balanceXLS'),
    path('prd/qrcode/settlement_mon_print/', bc_views.barcode_KC_settle_print, name='barcode_KC_settle_print'),
    path('prd/qrcode/check_missing_barcode/', bc_views.check_missing_barcode, name='check_missing_barcode'),
    path('prd/qrcode/create_manual_barcode/', bc_views.create_manual_barcode, name='create_manual_barcode'),
    path('prd/GC/homepage/', bc_views.GC_view, name='gc_homepage'),
    path('prd/contract/create/', bc_views.contract_create, name='contract_create'),
    path('prd/contract/save/', bc_views.save_contract, name='save_contract'),
    path('prd/contract/import/', bc_views.ajax_import_excel_details, name='ajax_import_contract_details'),
    path('prd/contract/export/', bc_views.export_contract_detail_to_excel, name='export_contract_detail_to_excel'),
    path('prd/contract/list/', bc_views.contract_list_view, name='contract_list'),
    path('prd/contract/edit/<int:contract_id>/', bc_views.contract_edit, name='contract_edit'),
    path('prd/contract/delete/<int:contract_id>/', bc_views.contract_delete, name='contract_delete'),
    path('prd/qrcode/processing_plan/', bc_views.processing_plan_view, name='processing_plan'),
    path('prd/qrcode/export_processing_plan/', bc_views.export_processing_plan, name='export_processing_plan'),
    path('prd/jsonscanqrcode/<barcodeDept>/<int:lt>/<int:printed>/', barcode_json.json_barcode, name='json_scanqrcode'),
    # JSON 传送
    path('prd/jsonscanqrcodeKC/<barcodeDept>/<int:lt>/<int:printed>/', barcode_json.json_barcodeKC,
         name='json_scanqrcodeKC'),
    path('prd/json_barcodeKC_printed/<barcodeDept>/<int:lt>/', barcode_json.json_barcodeKC_printed,
         name='json_barcodeKC_printed'),
    path('prd/jsonscanqrcodeKCbalance/<barcodeDept>/<int:finished>/', barcode_json.json_barcodekcbalance,
         name='json_scanqrcodeKCbalance'), # JSON 传送
    path('prd/qrcodeprint/<barcodeDept>/<int:lt>/<int:printed>/', bc_views.barcode_print, name='qrcodeprint'),
    # KC 的barcode处理画面
    path('prd/barcodekcprint/<barcodeDept>/<int:lt>/<int:printed>/', bc_views.barcode_kc_print, name='barcodekcprint'),
    # JSON 传送
    path('prd/kcbalancelist/', bc_views.kcbalance_list, name='kcbalance_list'),
    path('prd/jsonkcbalancelist/<barcodeDept>/<start>/<end>/<di_from>/', bc_views.json_kcbalancelist,
         name='json_kcbalancelist'),
    path('prd/jsonkcbalancettl/<barcodeDept>/<start>/<end>/<di_from>/', bc_views.json_kcbalancettl,
         name='json_kcbalancettl'),
    path('prd/jsonkcbalancedetail/<barcodeDept>/<start>/<end>/<di_from>/', bc_views.json_kcbalancedetail,
         name='json_kcbalancedetail'), path('prd/dmssetting/', dailymanage.dms, name='dmssetting'),

    # 以下這一套專門來手動建立記錄到BARCODE_CUTTING, 將洗水也整合到這里

# Barcode Cutting CRUD
   path('barcode-cutting/', bc_views.barcode_cutting_page, name='barcode_cutting_page'),
   path('api/barcode-cutting/', bc_views.barcode_cutting_list,
       name='barcode_cutting_list'),
   path('api/barcode-cutting/depts/', bc_views.barcode_cutting_depts,
       name='barcode_cutting_depts'),
   path('api/barcode-cutting/jobs/', bc_views.barcode_cutting_jobs,
       name='barcode_cutting_jobs'),
   path('api/barcode-cutting/work-order/', bc_views.barcode_cutting_work_order,
       name='barcode_cutting_work_order'),
   path('api/barcode-cutting/create/', bc_views.barcode_cutting_create,
       name='barcode_cutting_create'),
   path('api/barcode-cutting/update/<int:pk>/', bc_views.barcode_cutting_update,
       name='barcode_cutting_update'),
   path('api/barcode-cutting/delete/<int:pk>/', bc_views.barcode_cutting_delete,
       name='barcode_cutting_delete'),
    path('barcode/non-kc-report/',bc_views.barcode_non_kc_report_page,name='barcode_non_kc_report'),
    path('barcode/json-non-kc-report/',bc_views.json_barcode_non_kc_report,name='json_barcode_non_kc_report'),
    path('barcode/json-non-kc-daily/',bc_views.json_barcode_non_kc_daily,name='json_barcode_non_kc_daily'),
    path('barcode/json-non-kc-cpo/',bc_views.json_barcode_non_kc_cpo,name='json_barcode_non_kc_cpo'),

    path('prd/dmsview', dailymanage.daily_pivot_view, name='dmsview'),
    path('prd/dmsdelete_group/', dailymanage.delete_daily_group, name='delete_daily_group'),
    path('prd/vercel/files_list', VERCEL.vercelfiles_list, name='vercelfiles_list'),
    path('prd/vercel/import_stream', VERCEL.vercelimport_stream, name='vercelimport_stream'),
    # path('prd/dms/qrcode', dailymanage.gen_optioncode, name='dmsqrcode'),
    path('prd/qrcodeprintxls/', bc_views.barcode_printXLS, name='qrcodeprintxls'),  # JSON 传送
    path('prd/qrcodeprintimport/', bc_views.barcode_printImport, name='qrcodeprintimport'),  # 只是导入文件
    # path('prd/qrcodeKCremoteimport/', bc_views.barcode_KCremoteImport, name='qrcodeKCremoteimport'),  # 文件 传送
    # path('prd/qrcodeKCremoteimport_list/', bc_views.qrcodeKCremoteimport_list, name='qrcodeKCremoteimport_list'),
    # path('prd/qrcodeKCremoteimport_stream/', bc_views.qrcodeKCremoteimport_stream, name='qrcodeKCremoteimport_stream'),
    path('prd/qrcodeKCprintxls/<process>/<barcodeDept>/', bc_views.barcode_KC_printXLS, name='qrcodeKCprintxls'),  # JSON 传送
    path('prd/qrcodeKCprintPDF/', bc_views.barcode_KC_printPDF, name='qrcodeKCprintPDF'),  # JSON 传送
    path('prd/generate_pdf_df/', Gen_pdfrpt.generate_pdf_df, name='generate_pdf_df'),  # JSON 传送
    # 進度跟進
    path('prd/projectshow/<catalog>/', views.project_show, name='project_show'),  # project明細
    path('prd/jsonproject/<catalog>/', views_json.json_project, name='json_project'),  # project明細
    path('prd/jsonprojectsave/', views.json_projectsave, name='json_projectsave'),
    path('prd/export_project_excel/', views.export_project_excel, name='export_project_excel'),
    # path('prd/copytostyleseason/<ct>/<ids>/', views.copytostyleseason, name='copytostyleseason'),  #copy style to new season
    path('prd/dailypic/', views.dailypic, name='dailypic'),  # 顯示正在生產的款式
    # path('prd/jsonpodone/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_podone,
    #      name='json_podone'),  # 已完成
    path('prd/jsonpodone/', views_json.json_podone, name='json_podone'),  # FOB 完成状态，包括完成和未完成
    # path('prd/jsonpobalance/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_pobalance,
    #      name='json_pobalance'),  # 未完成FOB
    path('prd/jsonpobuy/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_pobuy, name='json_pobuy'),
    # 未完成FOB
    path('prd/multi_files/', views.mulfiles, name='multi_files'),
    path('prd/upload_temp_image/', views.upload_temp_image, name="upload_temp_images"),
    path('prd/resize_pic/', views.resize_pic, name='resize_pic'),
    path('prd/crosstable2/', views.StyleSizeMatrixView.as_view(), name='crosstable2'),
    # path('MC/mcpocketcapacity/', machines.mcpocket_capacity_list, name='mcpocketcapacity'),
    # path('MC/mcjsoncapacity/<start>/<end>/<int:showstyle>/', machines.json_mccapacity, name='jsonmccapacity'),
    # path('MC/mcplanlist/', machines.mcplan_list, name='mcplanlist'),
    # path('MC/mcplanlistjson/<start>/<end>/', machines.json_mcplanlist, name='json_mcplanlist'),
    # path('MC/mcplanlistjsonTTL/<start>/<end>/', machines.json_mcplanlistTTL, name='json_mcplanlistTTL'),
    path('MC/po_master/send/', machines.send_po_masters, name='send_po_masters'),  # 新增路由,这个顺序很重要
    path('MC/po_master/<typetext>/', machines.po_master_list, name='po_master_list'),
    path('MC/po_master/create/<typetext>/', machines.po_master_create, name='po_master_create'),
    path('MC/po_master/<int:pk>/update/', machines.po_master_update, name='po_master_update'),
    path('MC/po_master/<int:pk>/delete/', machines.po_master_delete, name='po_master_delete'),
    path('MC/reorder/', machines.reorder_detail, name='reorder_detail'),
    path('MC/mcpo_master/send/', view_machines.send_po_masters, name='send_mcpo_masters'),  # 新增路由,这个顺序很重要
    path('MC/mcpo_master/<typetext>/', view_machines.po_master_list, name='mcpo_master_list'),
    path('MC/mcpo_master/create/<typetext>/', view_machines.po_master_create, name='mcpo_master_create'),
    path('MC/mcpo_master/update/<int:pk>/', view_machines.po_master_update, name='mcpo_master_update'),
    path('MC/mcpo_master/delete/<int:master_id>/', view_machines.po_master_delete, name='mcpo_master_delete'),
    path('MC/mcpo_master_data/', view_machines.po_master_data, name='mcpo_master_data'),  # 已排的主表
    path('MC/json_mcmaster/<int:status>/', view_machines.json_mcmaster, name='json_mcmaster'),
    path('MC/mcplanlist/', view_machines.mcplan_list, name='mcplanlist'),
    path('MC/mcplanlistjson/<start>/<end>/', view_machines.json_mcplanlist, name='json_mcplanlist'),
    path('MC/mcplanlistjsonTTL/<start>/<end>/', view_machines.json_mcplanlistTTL, name='json_mcplanlistTTL'),
    path('MC/mcpo_plan_data/', view_machines.po_plan_data, name='mcpo_plan_data'),
    path('MC/mcmaster_sendback/<int:master_id>/', view_machines.mcpomaster_sendback, name='mcpomaster_sendback'),
    path('MC/plan/<typetext>/', machines.PLAN, name='mcplan'),  # 已排
    path('MC/mcpocketcapacity/', view_machines.mcpocket_capacity_list, name='mcpocketcapacity'),
    path('MC/mcjsoncapacity/<start>/<end>/<int:showstyle>/', view_machines.json_mccapacity, name='jsonmccapacity'),
    path('MC/po_master_data/', machines.po_master_data, name='po_master_data'),  # weekplan & mc 共用已排的主表
    # path('MC/po_plan_data/', machines.po_plan_data, name='po_plan_data'),
    # path('MC/delete_master/<int:master_id>/', machines.delete_master, name='delete_master'),
    # path('lean/nodeviewlite/', view_litegraph.node_editor_view, name='nodeviewlite'),
    # path('lean/nodesavelite/', view_litegraph.save_graph_data, name='nodesavelite'),
    path('lean/nodeview/', view_litegraph.node_view, name='nodeview'),
    path('lean/nodesave/', view_litegraph.node_save, name='nodesave'),
    path('lean/nodelist/', view_litegraph.node_list, name='nodelist'),
    path('lean/process_excel/', view_litegraph.node_excel, name='node_excel'),
    path("builder/layout-list-json/", view_litegraph.builder_layout_list_json, name="builder_layout_list_json", ),
    path("builder/layout-process-json/<int:layout_id>/", view_litegraph.builder_layout_process_json,
         name="builder_layout_process_json", ),
    path('lean/uploadexcelop/', view_litegraph.uploadexcelop, name='uploadexcelop'),
    path('lean/processopt/', view_litegraph.processopt, name='processopt'),
    path('builder/relationships/save/', view_litegraph.save_layout_relationship, name='save_layout_relationship', ),
    path('builder/relationships/load/', view_litegraph.load_layout_relationship, name='load_layout_relationship', ),
    path('builder/relationships/process-list/', view_litegraph.layout_relationship_process_json,
         name='layout_relationship_process_json', ), # 周計劃 ##########################################
    # 產生excel
    path('weekplan/weekplan_master/pc2plan/', view_weekplan.pc2plan, name='pc2plan'),  # 新增路由,这个顺序很重要
    path('weekplan/weeklyplaned/', view_weekplan.weeklyplaned, name='weeklyplaned'),
    path('weekplan/weekplan_master/', view_weekplan.weekplan_master_list, name='weekplan_master_list'),
    path('weekplan/weekplan_master/create/', view_weekplan.weekplan_master_create, name='weekplan_master_create'),
    path('weekplan/weekplan_master/update/<int:pk>/', view_weekplan.weekplan_master_update,
         name='weekplan_master_update'),
    # path('weekplan/weekplan_master/preview/<int:pk>/', view_weekplan.weeklyplan_preview,    #      name='weeklyplan_preview'),
    path('weekplan/json_pcmaster/<int:status>/', view_weekplan.json_pcmaster, name='json_pcmaster'),
    path('weekplan/json_wkplandetail/', view_weekplan.json_wkplandetail, name='weeklyplaned_detail'),
    path('weekplan/weekplan_master/delete/<int:master_id>/', view_weekplan.delete_pc, name='delete_pc'),
    path('weekplan/delete_weekplan/<int:master_id>/', view_weekplan.delete_weekplan, name='delete_weekplan'),
    path('weekplan/weeklyplanreport/', view_weekplan.weeklyplan_rpt, name='weeklyplan_rpt'),
    path('weekplan/weeklyplaned/', view_weekplan.weeklyplaned, name='weeklyplaned'),
    path('weekplan/weeklyplanexcel/', view_weekplan.weeklyplanexcel, name='weeklyplanexcel'),



    path('dailyplan/reschedule/',views_dailyplan.dailyplan_reschedule,name='dailyplan_reschedule'),
    path('dailyplan/update-cell/',views_dailyplan.dailyplan_update_cell,name='dailyplan_update_cell'),
    path('dailyplan/unlock-cell/',views_dailyplan.dailyplan_unlock_cell,name='dailyplan_unlock_cell'),
    path('dailyplan/',views_dailyplan.dailyplan_home,name='dailyplan_home'),
    path('dailyplan/plans/',views_dailyplan.dailyplan_plans,name='dailyplan_plans'),
    path('dailyplan/matrix/',views_dailyplan.dailyplan_matrix,name='dailyplan_matrix'),
    path('dailyplan/sort/',views_dailyplan.dailyplan_sort,name='dailyplan_sort'),
    path('dailyplan/workorders/',views_dailyplan.dailyplan_workorders,name='dailyplan_workorders'),
    path('dailyplan/preview/',views_dailyplan.dailyplan_preview,name='dailyplan_preview'),
    path('dailyplan/create-import/',views_dailyplan.dailyplan_create_import,name='dailyplan_create_import'),
    path('dailyplan/update-capacity/',views_dailyplan.dailyplan_update_capacity,name='dailyplan_update_capacity'),
    path('dailyplan/move-item/',views_dailyplan.dailyplan_move_item,name='dailyplan_move_item'),
    path('dailyplan/reorder-items/',views_dailyplan.dailyplan_reorder_items,name='dailyplan_reorder_items'),
    path('dailyplan/update-settings/',views_dailyplan.dailyplan_update_settings,name='dailyplan_update_settings'),
    path('dailyplan/delete/',views_dailyplan.dailyplan_delete,name='dailyplan_delete',),
    path('dailyplan/confirm/',views_dailyplan.dailyplan_confirm,name='dailyplan_confirm',),
    path('dailyplan/clear/',views_dailyplan.dailyplan_clear,name='dailyplan_clear'),
    path('dailyplan/report/',views_dailyplan.dailyplan_report,name='dailyplan_report',),
    path('api/dailyplan/report/',views_dailyplan.dailyplan_report_data,name='dailyplan_report_data',),

    ############################### pmp ##################################33
    path('pmp/', views_pmp.pmp_home, name='pmp_home'),
    path('pmp/api/sources/', views_pmp.pmp_sources, name='pmp_sources'),
    path('pmp/api/process-demand-report/', views_pmp.pmp_process_demand_report, name='pmp_process_demand_report'),
    path('pmp/api/plans/', views_pmp.pmp_plans, name='pmp_plans'),
path(
    'pmp/<int:plan_id>/settings/',
    views_pmp.pmp_update_settings,
    name='pmp_update_settings',
),
    path('pmp/<int:plan_id>/matrix/', views_pmp.pmp_matrix, name='pmp_matrix'),
    path('pmp/create/', views_pmp.pmp_create, name='pmp_create'),
    path('pmp/<int:plan_id>/delete/', views_pmp.pmp_delete_plan, name='pmp_delete_plan'),
    path('pmp/<int:plan_id>/import/', views_pmp.pmp_import, name='pmp_import'),
    path('pmp/<int:plan_id>/demands/', views_pmp.pmp_demand_data, name='pmp_demand_data'),
    path('pmp/<int:plan_id>/auto-allocate/', views_pmp.pmp_auto_allocate, name='pmp_auto_allocate'),
    path('pmp/<int:plan_id>/daily/', views_pmp.pmp_set_daily_qty, name='pmp_set_daily_qty'),
    path('pmp/<int:plan_id>/machine-preview/', views_pmp.pmp_machine_preview, name='pmp_machine_preview'),
    path('pmp/<int:plan_id>/machine-confirm/', views_pmp.pmp_machine_confirm, name='pmp_machine_confirm'),
    path('pmp/<int:plan_id>/machine-matrix/', views_pmp.pmp_machine_matrix, name='pmp_machine_matrix'),
    path('pmp/<int:plan_id>/machine-edit-preview/', views_pmp.pmp_machine_edit_preview, name='pmp_machine_edit_preview'),
    path('pmp/<int:plan_id>/machine-optimize/', views_pmp.pmp_machine_optimize, name='pmp_machine_optimize'),
    path('pmp/<int:plan_id>/earliest-start/', views_pmp.pmp_set_earliest_start, name='pmp_set_earliest_start'),
    path('pmp/<int:plan_id>/release/', views_pmp.pmp_release_plan, name='pmp_release_plan'),
path(
    'pmp/<int:plan_id>/confirm/',
    views_pmp.pmp_confirm_plan,
    name='pmp_confirm_plan',
),
    path('pmp/api/global-machine-load/',views_pmp_global.pmp_global_machine_load,name='pmp_global_machine_load',),
    path('pmp/api/global-aps-preview/',views_pmp_global.pmp_global_aps_preview,name='pmp_global_aps_preview',),
path(
    'pmp/api/global-daily-matrix/',
    views_pmp_global.pmp_global_daily_matrix,
    name='pmp_global_daily_matrix',
),

    path('pmp/api/machine-options/', views_pmp_global.pmp_machine_options, name='pmp_machine_options'),
    path('pmp/api/machine-date-locks/',views_pmp_global.pmp_machine_date_locks,name='pmp_machine_date_locks'),

    path('pmp/api/machine-date-lock-set/',views_pmp_global.pmp_machine_date_lock_set,name='pmp_machine_date_lock_set',),
# 全局排程預覽 API
    path('pmp/<int:plan_id>/global-reschedule-preview/',views_pmp_global.pmp_global_reschedule_preview,name='pmp_global_reschedule_preview',),
    path('pmp/machine-schedule/<int:schedule_id>/lock/',views_pmp.pmp_machine_schedule_lock_set,name='pmp_machine_schedule_lock_set', ),
    path('pmp/<int:plan_id>/global-reschedule-confirm/',views_pmp_global.pmp_global_reschedule_confirm,name='pmp_global_reschedule_confirm',),
path(
    'pmp/api/global-move-confirm/',
    views_pmp_global.pmp_global_move_confirm,
    name='pmp_global_move_confirm',
),
    path('pmp/api/global-move-preview/', views_pmp_global.pmp_global_move_preview, name='pmp_global_move_preview'),

    ####################################################################################3
    path('tools/pdflabel2dxf/', views_tools.pdflabel2dxf_index, name='pdflabel2dxfindex'),
    path('tools/pdflabel2dxfdl/', views_tools.pdflabel2dxf_view, name='pdflabel2dxf'),
    # path('prd/po_master/get_parts_details/', machines.get_parts_details, name='get_parts_details'),
    path('prd/work_order/list/', views.work_order_list_view, name='work_order_list'),
    path('prd/work_order/api/data/', views.get_work_order_data,name='get_work_order_data'),
    path('prd/work_order/api/update_status/', views.update_work_order_status,name='update_work_order_status'),

    path('prd/bt_ogac/list/', views.backto_ogac_view, name='backto_ogac_view'),
    path('prd/bt_ogac/api/data/', views.get_backto_ogac_data,name='get_backto_ogac_data'),
    path('prd/bt_ogac/api/update_status/', views.update_backto_ogac_status,name='update_backto_ogac_status'),
    path('prd/early_ship/list/', views.early_ship_view, name='early_ship_view'),
    path('prd/early_ship/api/data/', views.get_early_ship_data, name='get_early_ship_data'),
    path('prd/early_ship/api/update_status/', views.update_early_ship_status, name='update_early_ship_status'),

    path('prd/lean/planie_list/', views_lean.planie_list_view, name='planie_list'),
    path('prd/lean/get_planie_data/', views_lean.get_planie_data, name='get_planie_data'),
    path('layout_list/', views_lean.layout_list, name='layout_list'),
    path('layout_json/', views_lean.layout_json, name='layout_json'),
    path('delete_layout/<int:layout_id>/', views_lean.delete_layout, name='delete_layout'),
    path('create_layout/', views_lean.create_layout, name='create_layout'),
    path('save_layout/', views_lean.save_layout, name='save_layout'),
    path('save_as_layout/', views_lean.save_as_layout, name='save_as_layout'),
    # path('layout_create/', views_lean.layout_create, name='layout_create'),
    # path('upload/', views_lean.upload_operation),
    # path('copy_layout/', views_lean.copy_layout, name='copy_layout'),
    path('builder/<int:layout_id>/', views_lean.workstation_builder, name='builder'),
    path('release-layout/<int:layout_id>/', views_lean.release_layout, name='release_layout'),
    path('draft-layout/<int:layout_id>/', views_lean.draft_layout, name='draft_layout'),
    path('split-operation/', views_lean.split_operation, name='split_operation'),
    path('merge-operation/', views_lean.merge_operation, name='merge_operation'),
    path('create_workstation/', views_lean.create_workstation, name='create_workstation'),
    path('add_operation_to_group/', views_lean.add_operation_to_group, name='add_operation_to_group'),
    # path('remove_operation/', views_lean.remove_operation, name='remove_operation'),
    # path('move_operation/', views_lean.move_operation, name='move_operation'),
    path('update_sort_no/', views_lean.update_sort_no, name='update_sort_no'),
    # path('delete_workstation/', views_lean.delete_workstation, name='delete_workstation'),
    # path('station_summary/<layout_id>/<int:group_id>/', views_lean.station_summary, name='station_summary'),
    # path('section_summary/<int:layout_id>/', views_lean.section_summary, name='section_summary'),
    # path('update_group_name/', views_lean.update_group_name, name='update_group_name'),
    path('export_balance_excel/', views_lean.export_balance_excel, name='export_balance_excel'),
    # path('save_group/', views_lean.save_group),
    # path('rename_group/', views_lean.rename_group),
    ##################### json dashboard ##############################
    path('prd/hangingqty/', dailymanage.hanging_qty_json, name='hanging_qty_json'),
    path('prd/jsondashboard/', views_json.jsondashboard, name='jsondashboard'),
    path('prd/jsondashboard3f/', views_json.jsondashboard3f, name='jsondashboard3f'),
    path('prd/production_timeline/', views_plan.production_timeline, name='production_timeline'),
    path('prd/aps_timeline/', views_plan.aps_timeline, name='aps_timeline', ),
    path('prd/analysis/', views_analysis.analysis_list, name='analysis_list'), # VIDEO
    # path('prd/video/', views.IndexView.as_view(), name='videoindex'),
    # path('prd/video/search/', views.SearchListView.as_view(), name='search'),
    # path('prd/video/detail/<int:pk>/', views.VideoDetailView.as_view(), name='detail'),
    # path('prd/poprog/<fac>/<int:lt>/<searchfield>/', views.poprog2, name='poprog'),  # QC數，排程等進度
    # path('prd/add_event/', views.add_event, name='add_event'),  # 新增大促任务
    # path('prd/update_event/', views.add_event, name='update_event'),  # 修改
    # 包裝積壓
    # path('prd/poprog/<fac>/<int:lt>/<searchfield>/', views.poprogware, name='poprog'),  # 包裝積壓舊
    # path('prd/jsonfactarget/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_fac_target,
    #      name='json_fac_target'),  # 小排程目標
    # path('prd/jsonpounplansch/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_pounplan_sch,
    #      name='json_pounplan_sch'),  # 未排金額
    # path('prd/jsonplanedsch/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_planed_sch,
    #      name='json_planed_sch'),  # 已排金額
    # path('prd/jsonpoundone/<fac>/<halfyear>/<int:fobonly>/<showfac>/<showcst>/', views_json.json_poundone,
    #      name='json_poundone'),  # 未完成
    # path('prd/rptbuypic/', views.rpt_BUY_polistpic, name='rpt_BUY_polistpic'),  # 按BUY查圖片
    # path('prd/GenRpt_auto_plan/', views_reports.GenRpt_auto_plan, name='GenRpt_auto_plan'), #自動分配PO  PLAN
    # path('prd/GenRpt_auto_planAjax/', views_reports.GenRpt_auto_planAjax, name='GenRpt_auto_planAjax'),
    # path('prd/GenRpt_plan_xls/', views_reports.Gen_plan_xls, name='GenRpt_plan_xls'),  # 生產小排程
    # path('prd/', views.prdindex,name="prd"),
    # path('dailycmt/', views.dailycmt, name="cmt"),
    # path('prd/dailycmt/<fac>/',views.dailycmt, name="prd"),
    # path('prd/rptfcsplanpic/<mon1>/<mon2>/', views.rpt_fcs_planpic, name='rpt_fcs_planpic'),  # 中排程表圖片，先擇月份
    # path('prd/rptfcspolistpic/<mon1>/<mon2>/', views.rpt_fcs_polistpic, name='rpt_fcs_polistpic'),  # polist圖片，先擇月份
    # path('prd/prdplanno/<fac>/<mon>/', views.prdplanno, name='prdplanno'),  # 計劃號
    # path('prd/prdbyplanno/<planno>/', views.prdbyplanno, name='prdbyplanno'),  # 計劃號,用號碼新增
    # path('prd/prdschview/<fac>/', views.prdschview, name='prdschview'),  # 計劃號
    # path('prd/rptfcsmonplan/', views.fcsmonplan, name='rpt_fcsmonplan'),  # 中排程月數量對碰小排程
    # path('prd/dailycmt2/', views.dailycmt2, name='cmt2'),
    # path('prd/showstyle/<style>/', views.showstyle, name='show_style'),
    # path('prd/dailycmtsearch/', views.DailyFob_filter, name='DailyFob_filter'),
    # path('prd/ftystylesearch/', views.Style_fty_Search, name='Style_fty_Search'), #款式查詢檔
    # path('prd/ftystyledetail/<styleno>/<seano>/', views.ftystyle_detail, name='ftystyle_detail'),
    path('prd/dashbaorad26/', views.dashbaorad26, name='dashbaorad26'),
    path('prd/poster_studio/', views.poster_studio, name='poster_studio'),
    path("prd/styleno-scan/", views_search.styleno_scan, name="styleno-scan", ),
    path("prd/styleno-search/", views_search.styleno_search, name="styleno-search", ),
    path("prd/style-match/", views_search.style_match, name="style_match", ),
    path("voice-model-search/", views_search.voice_model_search, name="voice-model-search"),
    path("search/", views_search.search, name="search", ),
    path("voice-model-search/api/", views_search.voice_model_search_api, name="voice_model_search_api", ),
    path("aisearch/", global_search, name="global_search"),
    path("aisearch/api/", global_search_api, name="global_search_api"),

    path("jsonrpt/tnfoutput/", views_jsonrpt.json_tnfoutput, name="tnfoutput"),
    path("dxf-qr-generator/", views.dxf_qr_generator, name="dxf_qr_generator"),
    path( "dxf-qr-generator/rdworks/",    views.dxf_qr_generator_rdworks,    name="dxf_qr_generator_rdworks"),
    # path('prd/test/', views.UserTemplateView.as_view(), name='UserTemplateView'),
    # 还没有改完
    path('prd/test2/', views.UserTemplateView.as_view(), name='UserTemplateView'),  # 分析報表
    path('prd/testupdate/', views.update_test_qty, name='testupdate'),
    # path('prd/test/testjson/', views.testjson, name='testjson'),
    # path('ajax_add/', views.ajax_add),
    # path('ajax_demo1/', views.ajax_demo1),
    # path('prd/poprog_cal/<fac>/<int:lt>/<searchfield>/', views.poprog_cal, name='poprog_cal'),  # QC數等進度
    # path('prd/GenRpt_pcpo2/', views_reports.GenRpt_pcpo2, name='GenRpt_pcpo2'),  # 采購進度
    # path('prd/GenRpt_pcpo2Ajax/', views_reports.GenRpt_pcpo2Ajax, name='GenRpt_pcpo2Ajax'),
    # path('prd/GenRpt_tmykk/', views_reports.GenRpt_tmykk, name='GenRpt_tmykk'),  # 自動分配PO  PLAN
    # path('prd/GenRpt_tmykkAjax/', views_reports.GenRpt_tmykkAjax, name='GenRpt_tmykkAjax'),
    path('prd/Gen_pidate_xls/', views_reports.Gen_pidate_xls, name='Gen_pidate_xls'),  # pidate  #3/21 重開
    path('prd/Gen_pidate_xlsAjax/', views_reports.Gen_pidate_xlsAjax, name='Gen_pidate_xlsAjax'),  # 3/21 重開
    # path('prd/warepham/<fac>/<int:lt>/<searchfield>/', views.GenRpt_warepham, name='GenRpt_warepham'),  # 專門處理成品數
    # path('prd/poprogfcs/<fac>/<int:lt>/', views.poprogfcs, name='poprogfcs'),  # 中排的訂單進度
    # path('prd/fcsplanjons/<fac>/<int:lt>', views.get_poprog_fcs_df, name='get_poprog_fcs_df'),  # 訂單和目標日期
    # path('prd/updatejons/', views_dashboard.Update_json, name='Update_json'),  # 產生DASHBOARD的JSON
    # path('prd/checkbasedata/', views.check_basedata, name='check_basedata'),  # 檢查數據的完整性
]
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)  # 通过URL访问图片
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
