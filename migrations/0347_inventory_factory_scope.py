# Add factory scope to inventory forecast records. Existing rows are retained
# with an empty factory value and can be reviewed/migrated separately.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pki', '0346_invforecast_invopening'),
    ]

    operations = [
        migrations.AlterField(
            model_name='invopening',
            name='halfyear',
            field=models.CharField(max_length=10, verbose_name='起始半年度'),
        ),
        migrations.AddField(
            model_name='invopening',
            name='factory',
            field=models.CharField(blank=True, default='', max_length=8, verbose_name='工廠'),
        ),
        migrations.AlterUniqueTogether(
            name='invopening',
            unique_together={('factory', 'halfyear')},
        ),
        migrations.AlterField(
            model_name='invforecast',
            name='month',
            field=models.CharField(max_length=6, verbose_name='月份'),
        ),
        migrations.AddField(
            model_name='invforecast',
            name='factory',
            field=models.CharField(blank=True, default='', max_length=8, verbose_name='工廠'),
        ),
        migrations.AlterUniqueTogether(
            name='invforecast',
            unique_together={('factory', 'month')},
        ),
    ]
