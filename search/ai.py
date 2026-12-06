import re

from django.conf import settings

from .intents import validate_intent


class AIProvider:
    """
    AI Provider 基類。

    所有 AI Provider 都必須實現 parse()。
    """

    name = "base"

    def parse(self, text):
        raise NotImplementedError


class MockAIProvider(AIProvider):
    """
    開發階段使用。

    不需要任何 API Key，
    不需要 OpenAI / Gemini / Claude SDK。
    """

    name = "mock"

    def parse(self, text):
        text = (text or "").strip()

        if not text:
            return self._result(
                intent="LINE_DAILY_STATUS"
            )

        upper_text = text.upper()
        lower_text = text.lower()

        # ============================================
        # 先解析 Entities
        # ============================================

        lines = self._find_lines(upper_text)

        line = lines[0] if lines else None
        style = self._find_style(upper_text)
        po = self._find_po(upper_text)

        # ============================================
        # 解析時間
        # ============================================

        time_type = self._find_time(text)

        # ============================================
        # 解析使用者要求的資料項目
        # ============================================

        metrics = self._find_metrics(text)

        # ============================================
        # FACTORY OVERVIEW
        #
        # 沒有指定生產線，而且查詢的是整個工廠
        #
        # 例如：
        #   今天工廠怎麼樣
        #   今天工廠整體狀況
        #   今天工廠生產如何
        #   今天工廠 KPI
        #   全廠今天怎麼樣
        # ============================================

        factory_keywords = [
            "工廠",
            "全廠",
            "整個工廠",
            "工廠整體",
            "全廠區",
        ]

        if (
                not lines
                and any(
            keyword in text
            for keyword in factory_keywords
        )
        ):
            return self._result(
                intent="FACTORY_OVERVIEW",
                line=None,
                lines=None,
                style=style,
                po=po,
                time_type=time_type,
                options={
                    "metrics": [
                        "production",
                        "efficiency",
                    ],
                },
            )

        # ============================================
        # MULTI LINE
        #
        # 例如：
        #
        # A03 和 A04 今天效率多少
        # A03、A04、A05 今天效率和產量多少
        #
        # 只要有多條 LINE，
        # 就先進入 LINE_DAILY_STATUS。
        # ============================================

        if len(lines) > 1:
            return self._result(
                intent="LINE_DAILY_STATUS",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
                options={
                    "metrics": metrics,
                },
            )

        # ============================================
        # MULTI METRICS
        #
        # 例如：
        #
        # A03 今天效率、產量
        # A03 今天效率和人數
        # A03 今天效率、產量、人數
        # ============================================

        if len(metrics) > 1:
            return self._result(
                intent="LINE_DAILY_STATUS",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
                options={
                    "metrics": metrics,
                },
            )

        # ============================================
        # STYLE PRODUCTION
        #
        # 例如：
        #
        # IF1143 現在哪條線生產
        # A3C8D 現在哪條線生產
        # 874R 現在哪條線生產
        # ============================================

        if style and any(
                keyword in lower_text
                for keyword in [
                    "哪條線",
                    "哪一條線",
                    "哪個線",
                    "生產線",
                    "在哪條線",
                    "正在生產",
                    "現在哪裡生產",
                    "做到多少",
                    "生產多少",
                    "產量",
                    "做到哪",
                ]
        ):
            return self._result(
                intent="STYLE_PRODUCTION",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # STYLE SEARCH
        #
        # 例如：
        #
        # 874R
        # IF1143 是什麼款
        # ============================================

        if style:
            return self._result(
                intent="STYLE_SEARCH",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # DELIVERY_RISK
        # ============================================

        if any(
                keyword in lower_text
                for keyword in [
                    "貨期最緊",
                    "貨期緊",
                    "趕貨",
                    "趕不上",
                    "貨期風險",
                    "交期風險",
                    "交期緊",
                    "延誤",
                ]
        ):
            return self._result(
                intent="DELIVERY_RISK",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # ATTENDANCE
        # ============================================

        if metrics == ["attendance"]:
            return self._result(
                intent="LINE_ATTENDANCE",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )
        # ============================================
        # LINE EXCEPTION
        #
        # 多條線效率排名 / 最低 / 最差 / Top N
        # ============================================

        exception_keywords = [
            "哪些線",
            "哪些生產線",
            "哪些線效率",
            "哪些生產線效率",
            "效率最低",
            "效率最差",
            "效率排名",
            "效率倒數",
            "最低的",
            "最差的",
            "倒數",
        ]

        is_exception = (
                metrics == ["efficiency"]
                and any(
            keyword in lower_text
            for keyword in exception_keywords
        )
        )

        if is_exception:
            limit = 10

            match = re.search(
                r"(?:最低|最差|倒數|前)\D*(\d+)",
                text,
            )

            if match:
                try:
                    limit = int(match.group(1))
                except (TypeError, ValueError):
                    limit = 10

            return self._result(
                intent="LINE_EXCEPTION",
                line=None,
                lines=None,
                style=style,
                po=po,
                time_type=time_type,
                options={
                    "limit": limit,
                    "sort": "efficiency_asc",
                },
            )
        # ============================================
        # EFFICIENCY
        # ============================================

        if metrics == ["efficiency"]:
            return self._result(
                intent="LINE_EFFICIENCY",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # OUTPUT
        # ============================================

        if metrics == ["production"]:
            return self._result(
                intent="LINE_OUTPUT",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # DELIVERY_RISK
        # ============================================

        delivery_keywords = [
            "快來不及",
            "來不及",
            "趕不上",
            "趕不及",
            "交期風險",
            "交期問題",
            "交期有問題",
            "交期緊",
            "快到交期",
            "可能延誤",
            "即將延誤",
            "會延誤",
            "延誤",
            "哪些訂單",
            "哪些po",
            "哪些 PO",
            "趕貨",
            "貨期風險",
            "貨期緊",
        ]

        if any(
                keyword.lower() in lower_text
                for keyword in delivery_keywords
        ):
            return self._result(
                intent="DELIVERY_RISK",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # ORDER PROGRESS
        # ============================================

        if any(
                keyword in lower_text
                for keyword in [
                    "訂單進度",
                    "查訂單",
                    "訂單做到哪",
                    "訂單現在生產多少",
                    "查看訂單目前進度",
                    "生產到哪",
                    "做到哪",
                ]
        ):
            return self._result(
                intent="ORDER_PROGRESS",
                line=line,
                lines=lines,
                style=style,
                po=po,
                time_type=time_type,
            )

        # ============================================
        # DEFAULT
        #
        # 沒有指定 metric：
        #
        # A03 今天怎麼樣
        #
        # 視為完整 Daily Status
        # ============================================

        if not metrics:
            metrics = [
                "production",
                "efficiency",
                # "attendance",
                # "delivery",
            ]

        return self._result(
            intent="LINE_DAILY_STATUS",
            line=line,
            lines=lines,
            style=style,
            po=po,
            time_type=time_type,
            options={
                "metrics": metrics,
            },
        )

    # ==================================================
    # Find Line
    # ==================================================

    @staticmethod
    def _find_line(text):
        """
        找生產線。

        生產線格式：

        A01
        A03
        A12
        B01
        B12
        C08

        規則：

        A / B / C 開頭
        後面兩位數字
        """

        match = re.search(
            r"\b[ABC]\d{2}\b",
            text.upper(),
        )

        if match:
            return match.group(0)

        return None

    @staticmethod
    def _find_lines(text):
        """
        找出問題中的所有生產線。

        支援：

            A03
            A03 A04
            A03、A04
            A03 和 A04
            A03、A04、A05

        生產線格式：

            A01
            A03
            B01
            B12
            C08
        """

        matches = re.findall(
            r"\b[ABC]\d{2}\b",
            text.upper(),
        )

        # 去重，同時保持原本出現順序
        lines = list(dict.fromkeys(matches))

        return lines

    # ==================================================
    # Find Style
    # ==================================================

    @staticmethod
    def _find_style(text):
        """
        找款號。

        生產線格式：

            A01
            A03
            B12
            C08

        生產線不能被當成 style。

        款號支援：

            874R
            IF1143
            A3C8D
            123ABC
            874
        """

        text_upper = text.upper()

        tokens = re.findall(
            r"\b[A-Z0-9]+\b",
            text_upper,
        )

        for token in tokens:

            # -----------------------------
            # 生產線：
            # A01 / B02 / C12
            # -----------------------------

            if re.fullmatch(
                    r"[ABC]\d{2}",
                    token,
            ):
                continue

            # -----------------------------
            # 純數字款號
            #
            # 例如：
            # 874
            # 12345
            # -----------------------------

            if re.fullmatch(
                    r"\d{3,}",
                    token,
            ):
                return token

            # -----------------------------
            # 874R / 123ABC
            # -----------------------------

            if re.fullmatch(
                    r"\d{3,}[A-Z]{1,4}",
                    token,
            ):
                return token

            # -----------------------------
            # IF1143 / A3C8D
            # -----------------------------

            if re.fullmatch(
                    r"[A-Z]+\d+[A-Z0-9]*",
                    token,
            ):
                return token

        return None

    # ==================================================
    # Find PO
    # ==================================================

    @staticmethod
    def _find_po(text):
        """
        支援：

        PO123456
        PO-123456
        PO123ABC
        """

        match = re.search(
            r"\bPO[\w-]+\b",
            text.upper(),
        )

        if match:
            return match.group(0)

        return None

    # ==================================================
    # Find Metrics
    # ==================================================

    @staticmethod
    def _find_metrics(text):
        """
        找使用者想查詢的資料項目。

        efficiency
            效率

        production
            產量

        attendance
            出勤 / 人數

        delivery
            貨期 / 交期

        一個問題可以同時存在多個 metrics。
        """

        text_lower = text.lower()

        metrics = []
        # ============================================================
        # FACTORY EFFICIENCY
        #
        # 例如：
        # 今天效率多少
        # 今天工廠效率多少
        # 全廠效率如何
        # ============================================================

        if (
                metrics == ["efficiency"]
                and not line
        ):
            return self._result(
                intent="FACTORY_OVERVIEW",
                line=None,
                lines=None,
                style=style,
                po=po,
                time_type=time_type,
                options={
                    "metrics": ["efficiency"],
                },
            )
        # -----------------------------
        # Efficiency
        # -----------------------------

        if any(
                keyword in text_lower
                for keyword in [
                    "效率",
                    "eff",
                    "efficiency",
                ]
        ):
            metrics.append("efficiency")

        # -----------------------------
        # Production
        # -----------------------------

        if any(
                keyword in text_lower
                for keyword in [
                    "產量",
                    "產出",
                    "做了多少",
                    "output",
                    "qty",
                    "數量",
                ]
        ):
            metrics.append("production")

        # -----------------------------
        # Attendance
        # -----------------------------

        if any(
                keyword in text
                for keyword in [
                    "出勤",
                    "人員",
                    "人數",
                    "缺人",
                    "人齊",
                    "人夠",
                ]
        ):
            metrics.append("attendance")

        # -----------------------------
        # Delivery
        # -----------------------------

        if any(
                keyword in text
                for keyword in [
                    "貨期",
                    "交期",
                    "交貨",
                    "趕貨",
                    "貨期風險",
                ]
        ):
            metrics.append("delivery")

        return metrics

    # ==================================================
    # Find Time
    # ==================================================

    @staticmethod
    def _find_time(text):
        """
        判斷使用者要求的日期。

        目前支援：

        今天
        昨天
        """

        if "昨天" in text:
            return "yesterday"

        return "today"

    # ==================================================
    # Result
    # ==================================================

    @staticmethod
    def _result(
            intent,
            line=None,
            lines=None,
            style=None,
            po=None,
            time_type="today",
            options=None,
    ):
        entities = {
            "line": line,
            "style": style,
            "po": po,
        }

        if lines and len(lines) > 1:
            entities["lines"] = lines
        return {
            "intent": intent,
            "entities": entities,
            "time": {
                "type": time_type,
            },
            "options": options or {},
        }


class OpenAIProvider(AIProvider):
    """
    OpenAI Provider。
    """

    name = "openai"

    def parse(self, text):
        raise NotImplementedError(
            "OpenAI provider is not configured yet."
        )


class GeminiProvider(AIProvider):
    """
    Google Gemini Provider。
    """

    name = "gemini"

    def parse(self, text):
        raise NotImplementedError(
            "Gemini provider is not configured yet."
        )


class ClaudeProvider(AIProvider):
    """
    Anthropic Claude Provider。
    """

    name = "claude"

    def parse(self, text):
        raise NotImplementedError(
            "Claude provider is not configured yet."
        )


def get_ai_provider():
    """
    根據 Django settings 選擇 AI Provider。

    settings.py:

        SMART_SEARCH_AI = "mock"

    可選：

        mock
        openai
        gemini
        claude
    """

    provider_name = getattr(
        settings,
        "SMART_SEARCH_AI",
        "mock",
    )

    provider_name = provider_name.lower().strip()

    providers = {
        "mock": MockAIProvider,
        "openai": OpenAIProvider,
        "gemini": GeminiProvider,
        "claude": ClaudeProvider,
    }

    provider_class = providers.get(provider_name)

    if not provider_class:
        raise ValueError(
            f"Unknown SMART_SEARCH_AI: {provider_name}"
        )

    return provider_class()


def parse_search(text):
    """
    Global Search 統一入口。

    views.py 不需要知道目前使用哪一個 AI。
    """

    provider = get_ai_provider()

    data = provider.parse(text)

    valid, result = validate_intent(data)

    if not valid:
        raise ValueError(result)

    return result
