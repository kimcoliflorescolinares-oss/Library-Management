import apps.books.models
import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """Rename Book.cover -> Book.cover_image.

    RenameField preserves the existing column data, so no book records are
    dropped or reset.
    """

    dependencies = [
        ("books", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(
            model_name="book",
            old_name="cover",
            new_name="cover_image",
        ),
        migrations.AlterField(
            model_name="book",
            name="cover_image",
            field=models.ImageField(
                blank=True,
                null=True,
                upload_to=apps.books.models.book_cover_path,
                validators=[
                    django.core.validators.FileExtensionValidator(
                        allowed_extensions=["jpg", "jpeg", "png", "webp"]
                    ),
                    apps.books.models.validate_cover_size,
                ],
                verbose_name="book cover",
            ),
        ),
    ]
