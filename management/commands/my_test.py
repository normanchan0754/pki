from pki.services.capture.dashboard import DashboardCapture

from pki.services.wechat.wechat_service import get_wechat
# reports = [
#     ("#wechat_hanginga", r"D:\Report\hanginga.png"),
#     ("#wechat_hangingb", r"D:\Report\hangingb.png"),
#     ("#wechat_hangingc", r"D:\Report\hangingc.png"),
# ]
# capture = DashboardCapture()
# capture.open("http://127.0.0.1:8000/pkiapp/prd/dashboard/")
#
# for selector, filename in reports:
#     capture.capture(selector, filename)
#
# capture.close()

get_wechat().send_image(
    "昱胜",
    r"D:\Report\hanging.png"
)
