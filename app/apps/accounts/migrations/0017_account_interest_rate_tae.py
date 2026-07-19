from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0016_account_untracked_by"),
    ]

    operations = [
        migrations.AddField(
            model_name="account",
            name="interest_rate_tae",
            field=models.DecimalField(
                blank=True,
                decimal_places=4,
                help_text="Annual interest rate in %. Leave empty if this is not a remunerated account.",
                max_digits=6,
                null=True,
                verbose_name="Interest Rate (TAE %)",
            ),
        ),
    ]
