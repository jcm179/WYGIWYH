import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("transactions", "0048_recurringtransaction_keep_at_most"),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="transactioncategory",
            unique_together=set(),
        ),
        migrations.AddField(
            model_name="transactioncategory",
            name="parent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="children",
                to="transactions.transactioncategory",
                verbose_name="Parent Category",
            ),
        ),
        migrations.AddConstraint(
            model_name="transactioncategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(parent__isnull=True),
                fields=["owner", "name"],
                name="unique_root_category",
            ),
        ),
        migrations.AddConstraint(
            model_name="transactioncategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(parent__isnull=False),
                fields=["owner", "parent", "name"],
                name="unique_subcategory",
            ),
        ),
    ]
