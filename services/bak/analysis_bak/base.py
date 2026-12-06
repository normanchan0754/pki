from datetime import date
from pki.models import AnalysisResult


def save_analysis_results(results, analysis_date=None):
    if analysis_date is None:
        analysis_date = date.today()

    # 同一天、同一類型重新分析時，先清除舊結果
    categories = {
        result.category
        for result in results
    }

    if categories:
        AnalysisResult.objects.filter(
            analysis_date=analysis_date,
            category__in=categories,
        ).delete()

    objects = [
        AnalysisResult(
            category=result.category,
            level=result.level,
            score=result.score,
            title=result.title,
            message=result.message,
            reason=result.reason,
            suggestion=result.suggestion,
            factory=result.factory,
            style=result.style,
            buy=result.buy,
            data=result.data,
            analysis_date=analysis_date,
        )
        for result in results
    ]

    if objects:
        AnalysisResult.objects.bulk_create(objects)

    return len(objects)