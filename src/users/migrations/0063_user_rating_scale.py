from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("users", "0062_user_avatar_user_parent_user_theme")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="rating_scale",
            field=models.CharField(
                choices=[
                    ("5", "5 stars, with halves"),
                    ("10", "0 to 10, whole numbers"),
                    ("10d", "0 to 10, one decimal"),
                    ("100", "0 to 100"),
                    ("thumbs", "Down, up, double up"),
                ],
                default="5",
                max_length=8,
            ),
        ),
    ]
