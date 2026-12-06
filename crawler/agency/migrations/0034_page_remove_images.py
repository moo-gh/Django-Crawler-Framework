from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("agency", "0033_page_formatter"),
    ]

    operations = [
        migrations.AddField(
            model_name="page",
            name="remove_images",
            field=models.BooleanField(
                default=True,
                help_text=(
                    "Block image loads in Firefox and remove listing-page img/eNAMAD nodes"
                ),
            ),
        ),
    ]