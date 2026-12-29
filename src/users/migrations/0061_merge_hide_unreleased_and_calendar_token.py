from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0060_split_hide_unreleased_preferences"),
        ("users", "0060_user_calendar_token"),
    ]

    operations = []
