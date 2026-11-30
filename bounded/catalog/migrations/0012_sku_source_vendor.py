from django.db import migrations, models
import django.db.models.deletion


def backfill_vendor(apps, schema_editor):
    Sku = apps.get_model('catalog', 'Sku')
    Lot = apps.get_model('catalog', 'InventoryLot')
    Vendor = apps.get_model('supply', 'Vendor')
    pairs = (Lot.objects.exclude(source_vendor_id__isnull=True)
             .values_list('sku_id', 'source_vendor_id').distinct())
    by_sku = {}
    for sku_id, vendor_id in pairs:
        by_sku.setdefault(sku_id, vendor_id)
    valid = set(Vendor.objects.values_list('vendor_id', flat=True))
    for sku_id, vendor_id in by_sku.items():
        if vendor_id in valid:
            Sku.objects.filter(pk=sku_id, source_vendor__isnull=True).update(source_vendor_id=vendor_id)


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0011_prune_legacy_categories'),
        ('supply', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='sku',
            name='source_vendor',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='skus', to='supply.vendor'),
        ),
        migrations.RunPython(backfill_vendor, migrations.RunPython.noop),
    ]
