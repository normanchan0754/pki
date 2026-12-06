# pki/search/views.py

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .ai import get_ai_provider
from .router import execute_search
from django.shortcuts import render

@require_GET
def global_search(request):
    text = request.GET.get("q", "").strip()

    if not text:
        return render(
            request,
            "search/global_search.html",
            {
                "query": "",
                "result": None,
                "error": None,
            },
        )

    try:
        provider = get_ai_provider()

        intent = provider.parse(text)

        result = execute_search(intent)

        print("========== AI SEARCH ==========")
        print("QUERY =", text)
        print("INTENT =", intent)
        print("RESULT =", result)

        return render(
            request,
            "search/global_search.html",
            {
                "query": text,
                "provider": provider.name,
                "intent": intent,
                "result": result,
                "error": None,
            },
        )

    except Exception as e:
        return render(
            request,
            "search/global_search.html",
            {
                "query": text,
                "result": None,
                "error": str(e),
            },
            status=500,
        )

@require_GET
def global_search_api(request):
    text = request.GET.get("q", "").strip()

    if not text:
        return JsonResponse({
            "success": False,
            "error": "Query is required",
        }, status=400)

    try:
        provider = get_ai_provider()

        intent = provider.parse(text)

        result = execute_search(intent)

        return JsonResponse({
            "success": True,
            "query": text,
            "provider": provider.name,
            "intent": intent,
            "result": result,
        })

    except Exception as e:
        return JsonResponse({
            "success": False,
            "query": text,
            "error": str(e),
        }, status=500)