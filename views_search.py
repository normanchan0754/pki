from django.http import JsonResponse
from django.shortcuts import render
from .models.models_pki01 import Style_fty

def search(request):
    return render(
        request,
        "search\\search.html",
    )

def voice_model_search(request):
    return render(
        request,
        "search\\voice_model_search.html"
    )
def voice_model_search_api(request):

    query = request.GET.get("q", "").strip()

    if not query:
        return JsonResponse({
            "success": False,
            "message": "请输入型号",
        })

    # 第一版先直接使用输入
    model = query.upper().replace(" ", "")

    # TODO:
    # 这里下一步接你的 Global Search
    #
    # results = global_search(model)

    links = [
        {
            "title": f"{model} 型号资料",
            "url": f"/pkiapp/model/{model}/",
            "description": "查看型号基本资料",
        },
        {
            "title": f"{model} 生产记录",
            "url": f"/pkiapp/production/?model={model}",
            "description": "查看生产记录",
        },
        {
            "title": f"{model} 生产线",
            "url": f"/pkiapp/lines/?model={model}",
            "description": "查看正在生产该型号的生产线",
        },
        {
            "title": f"{model} 效率",
            "url": f"/pkiapp/efficiency/?model={model}",
            "description": "查看生产效率",
        },
    ]

    return JsonResponse({
        "success": True,
        "model": model,
        "links": links,
    })
def normalize_style(value):
    return (
        str(value)
        .upper()
        .strip()
        .replace(" ", "")
        .replace("-", "")
        .replace("_", "")
    )

def styleno_scan(request):
    return render(request, "search\\styleno_scan.html")
def styleno_search(request):
    keyword = request.GET.get("keyword", "").strip()
    if not keyword:
        return JsonResponse({
            "total": 0,
            "rows": [],
        })

    keyword = keyword.replace(" ", "")
    qs = (
        Style_fty.objects
        .filter(style_text__icontains=keyword)
        .values(
            "style_text",
            "photo",
            "Similar_text",
        )[:1]
    )

    return JsonResponse({
        "total": qs.count(),
        "rows": list(qs),
    })
def style_match(request):
    if request.method == "POST":

        data = json.loads(
            request.body
        )

        print('==========',data)

        texts = data.get(
            "texts",
            []
        )

    else:
        q = request.GET.get(
            "q",
            ""
        )

        texts = [q]

    texts = [
        x.strip()
        for x in texts
        if x
    ]

    if not texts:
        return JsonResponse({
            "results": []
        })

    styles = list(
        Style.objects
        .values_list(
            "name",
            flat=True
        )
    )

    style_map = {}

    for style in styles:

        normalized = normalize_style(
            style
        )

        if normalized:
            style_map[
                normalized
            ] = style

    candidate_scores = {}

    for text in texts:

        query = normalize_style(
            text
        )

        matches = process.extract(
            query,
            style_map.keys(),
            scorer=fuzz.ratio,
            limit=10,
        )

        for normalized, score, _ in matches:
            old = candidate_scores.get(
                normalized,
                0
            )

            candidate_scores[
                normalized
            ] = max(
                old,
                score
            )

    results = []

    for normalized, score in sorted(
            candidate_scores.items(),
            key=lambda x: x[1],
            reverse=True
    ):

        if score < 55:
            continue

        results.append({

            "name":
                style_map[normalized],

            "score":
                round(
                    score,
                    1
                )

        })

        if len(results) >= 8:
            break

    return JsonResponse({
        "results": results
    })