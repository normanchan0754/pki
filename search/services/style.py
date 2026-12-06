# pki/search/services/style.py

from django.db.models import Sum, Avg
from pki.models import Style_fty, DialyFob
from datetime import date as date_class
from django.db.models import Q

def get_style_info(style):
    if not style:
        return None

    obj = (
        Style_fty.objects
        .filter(style_text__iexact=style)
        .select_related(
            "season_text",
            "factoryname_text",
            "customer_text",
            "style_type_text",
        )
        .first()
    )

    if not obj:
        obj = (
            Style_fty.objects
            .filter(style_text__icontains=style)
            .select_related(
                "season_text",
                "factoryname_text",
                "customer_text",
                "style_type_text",
            )
            .first()
        )

    if not obj:
        return {
            "found": False,
            "style": style,
        }

    return {
        "found": True,
        "style": obj.style_text,
        "base": obj.basestyle_text,
        "similar": obj.Similar_text,
        "series": obj.series_text,
        "season": (
            obj.season_text.name
            if obj.season_text
            else None
        ),
        "factory": (
            obj.factoryname_text.name
            if obj.factoryname_text
            else None
        ),
        "customer": (
            obj.customer_text.name
            if obj.customer_text
            else None
        ),
        "style_type": (
            obj.style_type_text.name
            if obj.style_type_text
            else None
        ),
        "process_type": obj.proctype_text,
        "is_new_style": obj.isnewstyle_bool,
        "photo": obj.photo.url if obj.photo else None,
        "photo_large": (
            obj.photolarge.url
            if obj.photolarge
            else None
        ),
    }


def get_style_production(style, target_date=None):
    qs = DialyFob.objects.filter(
        Q(style_text__icontains=style)
        | Q(erpstyle_text__icontains=style)
        | Q(ftystyle_text__icontains=style)
    ).order_by("-prod_date")

    rows = list(
        qs.values(
            "prod_date",
            "fty_text",
            "group_text",
            "style_text",
            "erpstyle_text",
            "ftystyle_text",
            "qty_int",
            "hour_int",
            "sewingworker_int",
        )[:5]
    )

    if not rows:
        return {
            "found": False,
            "style": style,
            "is_producing_today": False,
            "current": None,
            "latest": None,
            "history": [],
        }

    today = target_date or date_class.today()

    current_rows = [
        row for row in rows
        if row["prod_date"] == today
    ]

    current = None

    if current_rows:
        current = {
            "date": today,
            "lines": [
                {
                    "line": row["group_text"],
                    "factory": row["fty_text"],
                    "qty": row["qty_int"],
                }
                for row in current_rows
            ],
        }

    latest = rows[0]
    if current_rows:
        status = "PRODUCING"
    else:
        status = "NOT_PRODUCING"

    return {
        "found": True,
        "style": style,
        "status": status,
        "is_producing_today": bool(current_rows),
        "current": current,
        "latest": {
            "date": latest["prod_date"],
            "line": latest["group_text"],
            "factory": latest["fty_text"],
            "qty": latest["qty_int"],
        },
        "history": [
            {
                "date": row["prod_date"],
                "line": row["group_text"],
                "factory": row["fty_text"],
                "qty": row["qty_int"],
            }
            for row in rows
        ],
    }