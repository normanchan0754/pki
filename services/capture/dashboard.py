from playwright.sync_api import sync_playwright


class DashboardCapture:

    def __init__(self):
        self.playwright = None
        self.browser = None
        self.page = None

    def open(self, url, width=1920, height=1080):
        try:
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch(headless=True)

            self.page = self.browser.new_page(
                viewport={
                    "width": width,
                    "height": height,
                }
            )

            self.page.set_default_timeout(30000)

            self.page.goto(url)
            self.page.wait_for_load_state("networkidle")

            # self.page.goto(
            #     url,
            #     wait_until="domcontentloaded",
            #     timeout=30000,
            # )

        except Exception as e:
            raise RuntimeError(f"Open '{url}' failed: {e}") from e
    def capture(self, selector, filename, wait=1000):
        try:
            print(f"Waiting selector: {selector}")
            self.page.wait_for_selector(selector,timeout=10000)
            print("Selector found")
            self.page.wait_for_timeout(wait)

            self.page.locator(selector).screenshot(
                path=filename
            )
        except TimeoutError:
            raise RuntimeError(f"Selector not found: {selector}")

    def close(self):

        if self.page:
            self.page.close()

        if self.browser:
            self.browser.close()

        if self.playwright:
            self.playwright.stop()