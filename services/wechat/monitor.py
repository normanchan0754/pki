from pywinauto import Desktop


class WechatMonitor:
    '''
    from services.wechat.monitor import WechatMonitor
    monitor = WechatMonitor()
    status = monitor.get_status()
    print(status)
    '''

    WINDOW_TITLES = (
        "微信",
        "WeChat",
    )

    LOGIN_TEXT = (
        "登录",
        "Log in",
        "Login",
        "扫码",
        "Scan",
        "二维码",
    )

    OFFLINE_TEXT = (
        "重新登录",
        "重新登入",
        "Re-login",
        "手机已离线",
        "手机网络异常",
    )

    def _find_window(self):
        desktop = Desktop(backend="uia")

        for title in self.WINDOW_TITLES:
            wins = desktop.windows(title_re=f".*{title}.*")

            if wins:
                return wins[0]

        return None

    def is_running(self):

        return self._find_window() is not None

    def is_online(self):

        win = self._find_window()

        if win is None:
            return False

        wrapper = win.wrapper_object()

        texts = []

        try:
            for ctrl in wrapper.descendants():
                try:
                    text = ctrl.window_text()

                    if text:
                        texts.append(text)

                except Exception:
                    pass

        except Exception:
            return False

        page = "\n".join(texts)

        for text in self.LOGIN_TEXT:

            if text in page:
                return False

        for text in self.OFFLINE_TEXT:

            if text in page:
                return False

        return True

    def get_status(self):

        if not self.is_running():

            return "NOT_RUNNING"

        if not self.is_online():

            return "OFFLINE"

        return "ONLINE"