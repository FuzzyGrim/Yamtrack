from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("social", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="sharedplan",
            name="personal",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="planitem",
            name="priority",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="planitem",
            name="planned_for",
            field=models.DateField(blank=True, null=True),
        ),
    ]
