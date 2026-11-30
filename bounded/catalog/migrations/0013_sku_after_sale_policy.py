from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0012_sku_source_vendor'),
    ]

    operations = [
        migrations.AddField(model_name='sku', name='can_cancel', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='sku', name='can_return', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='sku', name='can_replace', field=models.BooleanField(default=False)),
        migrations.AddField(model_name='sku', name='policy_notes', field=models.CharField(blank=True, max_length=240)),
    ]
