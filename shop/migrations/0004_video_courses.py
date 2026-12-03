from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0003_product_categories")]
    operations = [
        migrations.AlterField(
            model_name="product",
            name="category",
            field=models.CharField(
                choices=[("courses", "Видеокурсы"), ("documents", "Документы"), ("projects", "Проекты"), ("checklists", "Чек-листы"), ("library", "Библиотека")],
                default="documents",
                max_length=20,
            ),
        ),
    ]
