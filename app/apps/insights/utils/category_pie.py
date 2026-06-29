from decimal import Decimal

from django.db import models
from django.db.models import Sum, Case, When, Value
from django.db.models.functions import Coalesce

from apps.transactions.models import Transaction, TransactionCategory
from apps.currencies.models import Currency


def get_category_pie_data(transactions_queryset, parent_id=None, currency_id=None):
    """
    Returns aggregated expense/income data for a pie/donut chart.

    If parent_id is given, returns children of that parent category.
    Otherwise returns root-level categories (parent=None).

    currency_id filters results to a single currency; if None, all currencies
    are included and the first found is used as default for the chart.
    """
    # Filter by currency if requested
    qs = transactions_queryset
    if currency_id:
        qs = qs.filter(account__currency_id=currency_id)

    # Filter by category level
    if parent_id is not None:
        qs = qs.filter(
            category__parent_id=parent_id,
            category__isnull=False,
        )
    else:
        qs = qs.filter(
            category__parent__isnull=True,
            category__isnull=False,
        )

    # Aggregate by category and currency
    metrics = (
        qs.values(
            "category__id",
            "category__name",
            "account__currency__id",
            "account__currency__code",
            "account__currency__name",
            "account__currency__decimal_places",
            "account__currency__prefix",
            "account__currency__suffix",
        )
        .annotate(
            expense_total=Coalesce(
                Sum(
                    Case(
                        When(type=Transaction.Type.EXPENSE, is_paid=True, then="amount"),
                        default=Value(0),
                        output_field=models.DecimalField(),
                    )
                ),
                Decimal("0"),
            ),
            income_total=Coalesce(
                Sum(
                    Case(
                        When(type=Transaction.Type.INCOME, is_paid=True, then="amount"),
                        default=Value(0),
                        output_field=models.DecimalField(),
                    )
                ),
                Decimal("0"),
            ),
        )
        .order_by("category__name")
    )

    # Collect all available currencies from the full (unfiltered-by-currency) queryset
    base_qs = transactions_queryset
    if parent_id is not None:
        base_qs = base_qs.filter(
            category__parent_id=parent_id, category__isnull=False
        )
    else:
        base_qs = base_qs.filter(
            category__parent__isnull=True, category__isnull=False
        )
    currencies_qs = (
        base_qs.values(
            "account__currency__id",
            "account__currency__code",
            "account__currency__name",
            "account__currency__decimal_places",
            "account__currency__prefix",
            "account__currency__suffix",
        )
        .distinct()
        .order_by("account__currency__code")
    )
    currencies = [
        {
            "id": c["account__currency__id"],
            "code": c["account__currency__code"],
            "name": c["account__currency__name"],
            "decimal_places": c["account__currency__decimal_places"],
            "prefix": c["account__currency__prefix"],
            "suffix": c["account__currency__suffix"],
        }
        for c in currencies_qs
        if c["account__currency__id"] is not None
    ]

    # Find which categories have children
    all_child_parents = set(
        TransactionCategory.objects.filter(parent__isnull=False).values_list(
            "parent_id", flat=True
        )
    )

    # Build per-category data (aggregated across currencies for the selected currency)
    categories_map = {}
    for m in metrics:
        cat_id = m["category__id"]
        cur_id = m["account__currency__id"]
        if cat_id is None or cur_id is None:
            continue

        if cat_id not in categories_map:
            categories_map[cat_id] = {
                "id": cat_id,
                "name": m["category__name"],
                "has_children": cat_id in all_child_parents,
                "by_currency": {},
            }

        categories_map[cat_id]["by_currency"][cur_id] = {
            "currency_id": cur_id,
            "currency_code": m["account__currency__code"],
            "currency_name": m["account__currency__name"],
            "decimal_places": m["account__currency__decimal_places"],
            "prefix": m["account__currency__prefix"],
            "suffix": m["account__currency__suffix"],
            "expense": float(m["expense_total"]),
            "income": float(m["income_total"]),
        }

    categories = list(categories_map.values())

    # Determine selected currency (first available, or the one requested)
    selected_currency = None
    if currencies:
        if currency_id:
            selected_currency = next(
                (c for c in currencies if c["id"] == int(currency_id)), currencies[0]
            )
        else:
            selected_currency = currencies[0]

    # Resolve parent info for the "back" button
    parent = None
    if parent_id is not None:
        try:
            parent_obj = TransactionCategory.objects.get(id=parent_id)
            parent = {"id": parent_obj.id, "name": parent_obj.name}
        except TransactionCategory.DoesNotExist:
            pass

    return {
        "categories": categories,
        "currencies": currencies,
        "selected_currency": selected_currency,
        "parent": parent,
    }
