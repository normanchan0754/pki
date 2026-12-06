from __future__ import unicode_literals
from django.db import models


# Create your models here.
class Author(models.Model):
    nid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=32)
    age = models.IntegerField()

    # 与AuthorDetail建立一对一的关系
    authorDetail = models.OneToOneField(to='AuthorDetail', on_delete=models.CASCADE)
    def __str__(self):
        return self.name


class AuthorDetail(models.Model):
    nid = models.AutoField(primary_key=True)
    birthday = models.DateField()
    telephone = models.BigIntegerField()
    addr = models.CharField(max_length=64)


class Publish(models.Model):
    nid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=32,unique=True)
    city = models.CharField(max_length=32)
    email = models.EmailField()


    def __str__(self):
        return "(%s) %s" % (self.name, self.city)
    def __unicode__(self):
        return u'(%s) %s' % (self.name, self.city)


class Book(models.Model):
    nid = models.AutoField(primary_key=True)
    title = models.CharField(max_length=32)
    publishDate = models.DateField()
    # max_digits=None, 总长度    decimal_places=None,小数位长度
    price = models.DecimalField(max_digits=5, decimal_places=2)
    # author = models.ForeignKey(Author, on_delete=models.CASCADE)

    # 与publish建立一对多的关系，外键字段建立在多的一方
    publish = models.ForeignKey(Publish, to_field='name', blank=True,null=True,on_delete=models.CASCADE,verbose_name='出版社')

    # 与Author 建立多对多的关系，ManyToManyField可以建在两个模型中的任意一个，自动创建第三张表
    authors = models.ManyToManyField(Author, verbose_name='作者')