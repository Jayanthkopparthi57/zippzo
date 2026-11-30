from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0013_sku_after_sale_policy'),
        ('network', '0005_employeecompensation'),
        ('orders', '0001_initial'),
        ('reverse', '0002_cancellation_putaway'),
    ]

    operations = [
        migrations.CreateModel(
            name='ReplacementOrder',
            fields=[
                ('replacement_id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('qty', models.PositiveIntegerField(default=1)),
                ('reason', models.TextField(blank=True)),
                ('status', models.CharField(choices=[('PENDING', 'Pending'), ('APPROVED', 'Approved'), ('ISSUED', 'Issued'), ('CANCELLED', 'Cancelled')], default='PENDING', max_length=20)),
                ('created_by', models.UUIDField(blank=True, null=True)),
                ('decided_by', models.UUIDField(blank=True, null=True)),
                ('issued_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='replacements', to='orders.customerorder')),
                ('site', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='replacement_orders', to='network.site')),
                ('sku', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='replacement_orders', to='catalog.sku')),
            ],
            options={'db_table': 'replacement_orders', 'ordering': ['-created_at']},
        ),
    ]
