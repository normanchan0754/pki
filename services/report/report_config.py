# pki/services/report/report_config.py

from dataclasses import dataclass
from dataclasses import dataclass, field


@dataclass
class ReportConfig:
    name: str
    group: str

    url: str
    url_name: str
    selector: str

    title: str

    filename: str
    url_kwargs: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)

    wait: int = 1000


# HOST = "http://172.22.80.222:8000/"  放在SERVICE里
REPORTS = {
    "TEST":
        ReportConfig(
            name="TEST",
            # group="PKI XV Report Center",
            group="documents",
            url="http://172.22.80.222:8000",
            url_name="pkiapp:jsondashboard",
            url_kwargs={
            }, #url 直接的參數
            query={
                "name": "worst",
                "report":"worst",
            },
            selector="#dynamic-tables",
            title="=== 🔴最后 10 名🔴===",
            filename="worst10.png",
        ),
    "TOP10":
        ReportConfig(
            name="WORST",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222:8000",
            url_name="pkiapp:jsondashboard",
            url_kwargs={
            },  # url 直接的參數
            query={
                "name": "worst", "top_n": "-10",
                "report": "worst",
            },
            selector="#dynamic-tables",
            title="=== 🚀TOP 10 名🚀===",
            filename="top10.png",
        ),
    "WORST": ReportConfig(name="WORST", # group="PKI XV Report Center",
        group="_PKI_XV_Reports", url="http://172.22.80.222:8000", url_name="pkiapp:jsondashboard", url_kwargs={},
        # url 直接的參數
        query={"name": "worst", "top_n": "10", "report": "worst", }, selector="#dynamic-tables",
        title="=== 🔴最后 10 名🔴===", filename="worst10.png", ),
    "DAILY_HELLO":
        ReportConfig(
            name="DAILY_HELLO",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222:8000",
            url_name="pkiapp:daily_health",
            url_kwargs={},
            query={},
            selector="#dailyhealth",
            title="=== DAILY_HEALTH ===",
            filename="dailyhealth.png",
        ),
    "NormalLineQTY":
        ReportConfig(
            name="NormalLineQTY",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222:8000/pkiapp/prd/dashboard/",
            url_name="pkiapp:jsondashboard3f",
            url_kwargs={
            },
            query={
                "name": "hanging_qty",
                "table_id": "hanging",
                "filtertype": "DAILY",
            },
            selector="#div3f",
            title="=== Line OUTPUT QTY ===",
            filename="lineoutput.png",
        ),
    "HANGING":
        ReportConfig(
            name="HANGING",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            # url="http://172.22.80.222:8000/pkiapp/prd/jsondashboard3f/?name=hanging_qty&table_id=hanging",
            url="http://172.22.80.222:8000/pkiapp/prd/dashboard/",
            url_name="pkiapp:dashboard",
            # url_name="pkiapp:jsondashboard3f",
            url_kwargs={
                # "name": "hanging_qty",
                # "table_id": "hanging",
            },
            query={
            },
            selector="#wechat_hanging",
            title="=== ⚙️ HANGING_LINE ===",
            filename="hanging.png",
        ),
    "DAILYKPI":
        ReportConfig(
            name="DAILYKPI",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222/:8000/pkiapp/prd/dashbaorad26/",
            url_name="pkiapp:dashbaorad26",
            url_kwargs={},
            query={
            },
            selector="#factory-cards",
            title="=== 🚀 DAILY_KPI 🚀===",
            filename="dailykpi.png",
        ),
    "HEATMAPA":
        ReportConfig(
            name="HEATMAPA",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222:8000/pkiapp/prd/cmtheatmap/A/",
            url_name="pkiapp:cmtheatmap",
            url_kwargs={
                "fac": "A",
            },
            query={
            },
            selector="#table_div",
            title="=== 🔵 HEATMAP_XA ===",
            filename="heatmapa.png",
        ),
    "HEATMAPB":
        ReportConfig(
            name="HEATMAPB",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222:8000/pkiapp/prd/cmtheatmap/B/",
            url_name="pkiapp:cmtheatmap",
            url_kwargs={
                "fac": "B",
            },
            query={
            },
            selector="#table_div",
            title="=== 🟢 HEATMAP_XB ===",
            filename="heatmapb.png",
        ),
    "HEATMAPC":
        ReportConfig(
            name="HEATMAPC",
            # group="PKI XV Report Center",
            group="_PKI_XV_Reports",
            url="http://172.22.80.222:8000/pkiapp/prd/cmtheatmap/C/",
            url_name="pkiapp:cmtheatmap",
            url_kwargs={
                "fac": "C",
            },
            query={
            },
            selector="#table_div",
            title="=== ⚪ HEATMAP_XC ===",
            filename="heatmapc.png",
        ),
}
