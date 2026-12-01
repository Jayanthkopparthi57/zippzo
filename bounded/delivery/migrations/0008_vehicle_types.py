from django.db import migrations, models


def normalise_vehicles(apps, schema_editor):
    RiderProfile = apps.get_model('delivery', 'RiderProfile')
    RiderProfile.objects.filter(vehicle_type='SCOOTER').update(vehicle_type='SCOOTY')
    RiderProfile.objects.filter(vehicle_type__in=('CYCLE', 'MINI_VAN', 'CAR')).update(vehicle_type='BIKE')


class Migration(migrations.Migration):

    dependencies = [
        ('delivery', '0007_rider_payment_rule'),
    ]

    operations = [
        migrations.AlterField(
            model_name='riderprofile',
            name='vehicle_type',
            field=models.CharField(choices=[('BIKE', 'Bike'), ('SCOOTY', 'Scooty'), ('EV', 'EV')], max_length=20),
        ),
        migrations.RunPython(normalise_vehicles, migrations.RunPython.noop),
    ]
