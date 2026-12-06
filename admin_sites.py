from django.contrib.admin import AdminSite

class CoreAdminSite(AdminSite):
    site_header = '廠部管理後台'
    site_title = '主要管理'
    index_title = '主要管理首頁'

core_admin_site = CoreAdminSite(name='core_admin')

class CustomAdminSite(AdminSite):
    site_header = '特定功能管理'
    site_title = '特定管理'
    index_title = '特定管理首頁'

custom_admin_site = CustomAdminSite(name='custom_admin')