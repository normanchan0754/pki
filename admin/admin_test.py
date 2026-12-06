from django.contrib import admin
from django.contrib.admin import widgets
from django.db import models
from ..models.models_test import Author,AuthorDetail,Publish,Book

class Authorline(admin.TabularInline):
    model = Author
    Book.authors.through
class BookInline(admin.TabularInline):
    model = Book
    # fk_name = 'publish'

    extra = 1

class PublishAdmin(admin.ModelAdmin):
    # 刪除動作
    # def get_actions(self, request):
    #     actions = super(PublishAdmin, self).get_actions(request)
    #     if 'delete_selected' in actions:
    #         del actions['delete_selected']
    #     return actions
    #禁止權限
    # def has_delete_permission(self, request, obj=None):
    #     return False



    inlines = [BookInline,]

class BookAdmin(admin.ModelAdmin):
    actions_on_bottom = False
    actions_on_top = True
    # raw_id_fields = ("publish",) #这是干什么，显示放大镜
    # fields  =(('title','publish',), 'price',)
    fieldsets = (
        (None, {
            'fields': (('title','publish',), 'price',),
        }),
        ('其它選項', {
            'classes': ('collapse',),
            'fields': ('publishDate', 'authors'),
        }),
    )
    # list_display = ['title',]
    filter_horizontal = ['authors',]
    # filter
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "publish":
            kwargs["queryset"] = Publish.objects.filter(name='PKI')
        return super(BookAdmin, self).formfield_for_foreignkey(db_field, request, **kwargs)


# admin.site.register(Author)
# admin.site.register(AuthorDetail)
# admin.site.register(Publish,PublishAdmin)
# admin.site.register(Book,BookAdmin)
