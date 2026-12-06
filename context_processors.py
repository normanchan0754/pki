from django.conf import settings
def admin_environment(request):
    return {
        'ADMIN_ENV': getattr(settings, 'ADMIN_ENV', '')
    }