import calendar
import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.utils.translation import gettext_lazy as _

from procrastinate.contrib.django import app

from apps.accounts.models import Account
from apps.transactions.models import Transaction

logger = logging.getLogger(__name__)

WITHOLDING_TAX_RATE = Decimal("0.19")


def _balance_on_date(account: Account, on_date: date) -> Decimal:
    """Sum of all paid transactions for the account up to and including on_date."""
    qs = Transaction.objects.filter(
        account=account,
        is_paid=True,
        date__lte=on_date,
    )
    income = qs.filter(type=Transaction.Type.INCOME).aggregate(
        total=models.Sum("amount")
    )["total"] or Decimal("0")
    expense = qs.filter(type=Transaction.Type.EXPENSE).aggregate(
        total=models.Sum("amount")
    )["total"] or Decimal("0")
    return income - expense


def _calculate_monthly_interest(account: Account, year: int, month: int) -> Decimal:
    """Calculate gross interest for a remunerated account over a calendar month."""
    days_in_month = calendar.monthrange(year, month)[1]
    tae = account.interest_rate_tae / Decimal("100")
    total_interest = Decimal("0")

    for day in range(1, days_in_month + 1):
        day_date = date(year, month, day)
        balance = _balance_on_date(account, day_date)
        if balance > 0:
            total_interest += balance * tae / Decimal("365")

    return total_interest.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@app.periodic(cron="0 1 1 * *")  # 1:00 AM on the 1st of every month
@app.task(lock="calculate_remunerated_interest", name="calculate_remunerated_interest")
def calculate_remunerated_interest(timestamp=None):
    """Generate monthly interest and withholding tax transactions for remunerated accounts."""
    today = date.today()
    # Calculate for the previous month
    if today.month == 1:
        target_year = today.year - 1
        target_month = 12
    else:
        target_year = today.year
        target_month = today.month - 1

    last_day = date(target_year, target_month, calendar.monthrange(target_year, target_month)[1])

    accounts = Account.objects.filter(
        interest_rate_tae__isnull=False,
        interest_rate_tae__gt=0,
        is_archived=False,
    )

    for account in accounts:
        interest_id = f"interest_{account.id}_{target_year}_{target_month:02d}"
        tax_id = f"interest_tax_{account.id}_{target_year}_{target_month:02d}"

        # Skip if already generated
        if Transaction.all_objects.filter(internal_id=interest_id).exists():
            logger.info(f"Interest already generated for account {account.id} {target_year}-{target_month:02d}")
            continue

        gross_interest = _calculate_monthly_interest(account, target_year, target_month)

        if gross_interest <= 0:
            logger.info(f"No positive balance for account {account.id}, skipping")
            continue

        withholding = (gross_interest * WITHOLDING_TAX_RATE).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        try:
            # Income: gross interest
            Transaction.all_objects.create(
                account=account,
                type=Transaction.Type.INCOME,
                amount=gross_interest,
                date=last_day,
                reference_date=last_day,
                description=f"Intereses {account.name} {target_month:02d}/{target_year}",
                notes=f"TAE: {account.interest_rate_tae}% — Interés bruto mensual",
                is_paid=True,
                internal_id=interest_id,
            )

            # Expense: withholding tax
            Transaction.all_objects.create(
                account=account,
                type=Transaction.Type.EXPENSE,
                amount=withholding,
                date=last_day,
                reference_date=last_day,
                description=f"Retención IRPF {account.name} {target_month:02d}/{target_year}",
                notes=f"Retención 19% sobre intereses brutos de {gross_interest}",
                is_paid=True,
                internal_id=tax_id,
            )

            logger.info(
                f"Account {account.name}: gross={gross_interest}, withholding={withholding} "
                f"for {target_year}-{target_month:02d}"
            )
        except Exception as e:
            logger.error(f"Error creating interest transactions for account {account.id}", exc_info=e)
