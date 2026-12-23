from django.db import migrations

NEW = "Time in missions (Warframe export)"


def rename(apps, _schema_editor):
    """Say what the Warframe number is, so it does not contradict play time."""
    records = apps.get_model("app", "GameRecord").objects.filter(kind="account")
    for record in records:
        rows = record.fields or []
        if not any(row[0] == "Mastery rank" for row in rows):
            continue
        record.fields = [
            [NEW, row[1]] if row[0] == "Time played" else row for row in rows
        ]
        record.save(update_fields=["fields"])


class Migration(migrations.Migration):
    dependencies = [("app", "0078_item_custom_title")]

    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]
