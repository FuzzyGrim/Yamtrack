from django.db import migrations, models


def copy_digest_switch(apps, _schema_editor):
    """The catch-up digest used to follow the daily digest switch."""
    user = apps.get_model("users", "User")
    user.objects.filter(daily_digest_enabled=False).update(catch_up_enabled=False)


class Migration(migrations.Migration):
    dependencies = [("users", "0068_user_public_css")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="hidden_statuses",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="user",
            name="show_wants_in_menu",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="user",
            name="hide_guessed_addons",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="user",
            name="catch_up_enabled",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="user",
            name="catch_up_weekday",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="user",
            name="catch_up_days_back",
            field=models.PositiveSmallIntegerField(default=14),
        ),
        migrations.AddField(
            model_name="user",
            name="catch_up_days_ahead",
            field=models.PositiveSmallIntegerField(default=30),
        ),
        migrations.AddField(
            model_name="user",
            name="catch_up_kinds",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.RunPython(copy_digest_switch, migrations.RunPython.noop),
    ]
