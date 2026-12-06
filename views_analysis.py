from datetime import date

from django.shortcuts import render

from pki.models import AnalysisResult


def analysis_list(request):
    today = date.today()

    category = request.GET.get('category', 'ALL')
    level = request.GET.get('level', 'ALL')

    base_qs = AnalysisResult.objects.filter(
        analysis_date=today
    )

    results = base_qs

    if category != 'ALL':
        results = results.filter(category=category)

    if level != 'ALL':
        results = results.filter(level=level)

    context = {
        'results': results,
        'today': today,
        'category': category,
        'level': level,

        'high_count': base_qs.filter(level='HIGH').count(),
        'medium_count': base_qs.filter(level='MEDIUM').count(),
        'low_count': base_qs.filter(level='LOW').count(),
        'total_count': base_qs.count(),
    }

    return render(
        request,
        'analysis//analysis_list.html',
        context
    )