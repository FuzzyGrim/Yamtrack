from django.db import migrations

NAME_MAX_LENGTH = 255


def rename_duplicate_lists(apps, _schema_editor):
    """Add a number to the lists named like an older list of the same owner."""
    CustomList = apps.get_model("lists", "CustomList")

    names_by_owner = {}
    for owner_id, name in CustomList.objects.values_list("owner_id", "name"):
        names_by_owner.setdefault(owner_id, set()).add(name)

    kept = set()
    for custom_list in CustomList.objects.order_by("id"):
        key = (custom_list.owner_id, custom_list.name)
        if key not in kept:
            kept.add(key)
            continue

        # Skip the numbers already used by other lists of the owner
        names = names_by_owner[custom_list.owner_id]
        number = 2
        while (new_name := get_numbered_name(custom_list.name, number)) in names:
            number += 1

        names.add(new_name)
        custom_list.name = new_name
        custom_list.save(update_fields=["name"])


def get_numbered_name(name, number):
    """Return the name with a number, cut to fit in the field."""
    suffix = f" ({number})"
    return f"{name[: NAME_MAX_LENGTH - len(suffix)]}{suffix}"


class Migration(migrations.Migration):
    """Rename the duplicate lists, before their names are required to be unique."""

    dependencies = [
        ("lists", "0005_customlistitem_unique_list_item_id"),
    ]

    operations = [
        migrations.RunPython(
            code=rename_duplicate_lists,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
