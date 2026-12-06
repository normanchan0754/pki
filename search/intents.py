# search/intents.py
# search/intents.py

INTENT_CONFIG = {

    # =========================================================
    # LINE
    # =========================================================

    "LINE_DAILY_STATUS": {
        "description": "查詢某條生產線某一天的綜合狀態",
        "entities": ["line", "date"],
        "required_entities": ["line"],
        "examples": [
            "A03 今天怎麼樣",
            "A03 今天的狀況",
            "A03 今天生產如何",
            "幫我看一下 A03",
            "A03 今天的生產、效率和出勤",
        ],
    },

    "LINE_EFFICIENCY": {
        "description": "查詢指定某一條生產線的生產效率。只能用於使用者明確指定單一生產線時。",
        "entities": ["line", "date"],
        "required_entities": ["line"],
        "examples": [
            "A03 今天效率多少",
            "A03 的效率",
            "A03 今天效率怎麼樣",
            "查看 A03 效率",
            "A03 生產效率",
            "A03 昨天效率多少",
            "A03 最近效率如何",
        ],
    },

    "LINE_OUTPUT": {
        "description": "查詢某條生產線的生產數量或產量",
        "entities": ["line", "date"],
        "required_entities": ["line"],
        "examples": [
            "A03 今天生產多少",
            "A03 今天產量",
            "A03 生產了多少",
            "查看 A03 今天產量",
            "A03 今天做了多少",
        ],
    },

    "LINE_ATTENDANCE": {
        "description": "查詢某條生產線的出勤或人員狀況",
        "entities": ["line", "date"],
        "required_entities": ["line"],
        "examples": [
            "A03 今天出勤如何",
            "A03 今天有多少人",
            "A03 出勤狀況",
            "查看 A03 今天人員",
            "A03 今天缺多少人",
        ],
    },

    # =========================================================
    # ORDER
    # =========================================================

    "DELIVERY_RISK": {
        "description": "查詢可能無法按時交貨的生產線或訂單",
        "entities": ["date"],
        "required_entities": [],
        "examples": [
            "哪些線快趕不上交期",
            "哪些生產線有交期風險",
            "今天有哪些線可能延誤",
            "哪些訂單快來不及",
            "幫我找交期有問題的線",
        ],
    },

    "ORDER_PROGRESS": {
        "description": "查詢指定訂單目前的生產進度",
        "entities": ["order", "date"],
        "required_entities": [],
        "examples": [
            "訂單進度",
            "查一下訂單進度",
            "這張訂單做到哪裡了",
            "訂單現在生產多少",
            "查看訂單目前進度",
        ],
    },

    # =========================================================
    # STYLE
    # =========================================================

    "STYLE_SEARCH": {
        "description": "查詢型號或款號的基本資料",
        "entities": ["style"],
        "required_entities": ["style"],
        "examples": [
            "874R",
            "874R 的型號資料",
            "查一下 874R",
            "874R 是什麼型號",
            "查看 874R",
        ],
    },

    "STYLE_PRODUCTION": {
        "description": "查詢某個型號目前或指定日期的生產狀況",
        "entities": ["style", "date"],
        "required_entities": ["style"],
        "examples": [
            "874R 現在哪條線生產",
            "正在生產 874R 的生產線",
            "874R 今天做到多少",
            "874R 今天生產多少",
            "874R 現在生產到哪裡",
        ],
    },

    # =========================================================
    # FACTORY MANAGEMENT
    # =========================================================

    "FACTORY_OVERVIEW": {
        "description": "查詢工廠整體生產、效率、計劃達成、出勤等管理指標",
        "entities": ["date"],
        "required_entities": [],
        "examples": [
            "今天工廠怎麼樣",
            "今天工廠整體狀況",
            "今天工廠生產如何",
            "查看今天工廠 KPI",
            "今天工廠的整體表現",
            "今天工廠有什麼問題",
        ],
    },

    "LINE_EXCEPTION": {
        "description": "查詢多條生產線之間的效率排名，找出效率最低、效率最差或需要注意的生產線。當使用者沒有指定單一生產線，而是詢問哪些線、最低、最差、排名或 Top N 時使用。",
        "entities": ["date"],
        "required_entities": [],
        "examples": [
            "哪些生產線有問題",
            "哪些線目前異常",
            "今天哪些線效率比較差",
            "找出有問題的生產線",
            "哪些線需要注意",
            "今天有哪些生產線異常",

            "哪些線效率最低",
            "哪些線效率最差",
            "哪些生產線效率最低",
            "哪些生產線效率最差",
            "效率最低的10條線",
            "效率最差的10條線",
            "生產效率最低的10條線",
            "找出效率最低的生產線",
            "找出效率最差的生產線",
            "效率排名最低的生產線",
            "效率排名最後的10條線",
            "效率倒數10名",
        ],
    },

    "CAPACITY_STATUS": {
        "description": "查詢工廠或生產線的產能、負荷及未來產能是否足夠",
        "entities": ["date"],
        "required_entities": [],
        "examples": [
            "未來產能夠不夠",
            "目前工廠產能如何",
            "未來七天產能夠嗎",
            "哪些生產線產能不足",
            "工廠目前負荷多少",
            "未來產能有沒有問題",
        ],
    },

    "SCHEDULE_STATUS": {
        "description": "查詢生產排程執行情況、排程負荷及排程異常",
        "entities": ["date"],
        "required_entities": [],
        "examples": [
            "今天排程執行得怎麼樣",
            "查看今天排程",
            "目前排程有什麼問題",
            "哪些線排程有問題",
            "未來幾天排程如何",
            "今天生產排程",
        ],
    },

    "STYLE_PERFORMANCE": {
        "description": "查詢型號的生產效率、產量、不良率及生產表現",
        "entities": ["style", "date"],
        "required_entities": ["style"],
        "examples": [
            "874R 生產效率如何",
            "874R 生產表現",
            "874R 效率多少",
            "874R 不良率多少",
            "874R 今天生產表現",
            "哪些型號效率比較差",
        ],
    },
}


# =============================================================
# INTENT NORMALIZATION
# =============================================================

def normalize_intent(intent):
    """
    將 AI 回傳的 intent 統一格式。

    例如：
        line efficiency
        LINE EFFICIENCY
        line_efficiency

    最後都會轉成：
        LINE_EFFICIENCY
    """

    if not intent:
        return None

    intent = str(intent).strip().upper()
    intent = intent.replace(" ", "_")
    intent = intent.replace("-", "_")

    if intent in INTENT_CONFIG:
        return intent

    return None


# =============================================================
# INTENT CONFIG
# =============================================================

def get_intent_config(intent):
    """
    取得指定 Intent 的設定。
    """

    intent = normalize_intent(intent)

    if not intent:
        return None

    return INTENT_CONFIG.get(intent)


def get_all_intents():
    """
    取得所有可用 Intent。
    """

    return list(INTENT_CONFIG.keys())


def is_valid_intent(intent):
    """
    判斷 Intent 是否存在。
    """

    return normalize_intent(intent) is not None


# =============================================================
# VALIDATION
# =============================================================

def validate_intent(data):
    """
    驗證 AI 回傳的 Intent JSON。

    預期格式：

    {
        "intent": "LINE_EFFICIENCY",

        "entities": {
            "line": "A03",
            "style": null,
            "po": null
        },

        "time": {
            "type": "today",
            "date": null,
            "start": null,
            "end": null
        },

        "options": {
            "limit": null,
            "sort": null
        }
    }
    """

    if not isinstance(data, dict):
        return False, "Intent must be an object"

    # ---------------------------------------------------------
    # Intent
    # ---------------------------------------------------------

    intent = normalize_intent(
        data.get("intent")
    )

    if not intent:
        return False, "Invalid intent"

    data["intent"] = intent

    # ---------------------------------------------------------
    # Entities
    # ---------------------------------------------------------

    entities = data.setdefault(
        "entities",
        {}
    )

    if not isinstance(entities, dict):
        return False, "Entities must be an object"

    # 保留目前 Global Search 使用的標準 entities
    entities.setdefault("line", None)
    entities.setdefault("style", None)
    entities.setdefault("po", None)

    # ---------------------------------------------------------
    # Time
    # ---------------------------------------------------------

    time_data = data.setdefault(
        "time",
        {}
    )

    if not isinstance(time_data, dict):
        return False, "Time must be an object"

    time_data.setdefault("type", "today")
    time_data.setdefault("date", None)
    time_data.setdefault("start", None)
    time_data.setdefault("end", None)

    # ---------------------------------------------------------
    # Options
    # ---------------------------------------------------------

    options = data.setdefault(
        "options",
        {}
    )

    if not isinstance(options, dict):
        return False, "Options must be an object"

    options.setdefault("limit", None)
    options.setdefault("sort", None)

    # ---------------------------------------------------------
    # Required entities
    # ---------------------------------------------------------

    config = INTENT_CONFIG[intent]

    required = config.get(
        "required_entities",
        []
    )

    for field in required:

        value = entities.get(field)

        if value is None:
            return False, f"Missing entity: {field}"

        if isinstance(value, str) and not value.strip():
            return False, f"Missing entity: {field}"

    return True, data