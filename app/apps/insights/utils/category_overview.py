from decimal import Decimal

from django.db import models
from django.db.models import Sum, Case, When, Value, DecimalField
from django.db.models.functions import Coalesce

from apps.transactions.models import Transaction
from apps.currencies.models import Currency
from apps.currencies.utils.convert import convert


_AMOUNT_FIELDS = [
    "expense_current",
    "expense_projected",
    "income_current",
    "income_projected",
    "total_income",
    "total_expense",
    "total_current",
    "total_projected",
    "total_final",
]

_AMOUNT_ANNOTATION = dict(
    expense_current=Coalesce(
        Sum(
            Case(
                When(type=Transaction.Type.EXPENSE, is_paid=True, then="amount"),
                default=Value(0),
                output_field=models.DecimalField(),
            )
        ),
        Decimal("0"),
    ),
    expense_projected=Coalesce(
        Sum(
            Case(
                When(type=Transaction.Type.EXPENSE, is_paid=False, then="amount"),
                default=Value(0),
                output_field=models.DecimalField(),
            )
        ),
        Decimal("0"),
    ),
    income_current=Coalesce(
        Sum(
            Case(
                When(type=Transaction.Type.INCOME, is_paid=True, then="amount"),
                default=Value(0),
                output_field=models.DecimalField(),
            )
        ),
        Decimal("0"),
    ),
    income_projected=Coalesce(
        Sum(
            Case(
                When(type=Transaction.Type.INCOME, is_paid=False, then="amount"),
                default=Value(0),
                output_field=models.DecimalField(),
            )
        ),
        Decimal("0"),
    ),
)


def _derived_totals(m):
    income_c = m["income_current"]
    income_p = m["income_projected"]
    expense_c = m["expense_current"]
    expense_p = m["expense_projected"]
    total_current = income_c - expense_c
    total_projected = income_p - expense_p
    return {
        "expense_current": expense_c,
        "expense_projected": expense_p,
        "income_current": income_c,
        "income_projected": income_p,
        "total_expense": expense_c + expense_p,
        "total_income": income_c + income_p,
        "total_current": total_current,
        "total_projected": total_projected,
        "total_final": total_current + total_projected,
    }


def _zero_amounts():
    return {f: Decimal("0") for f in _AMOUNT_FIELDS}


def _build_currency_data(metric, amounts):
    data = {
        "currency": {
            "code": metric["account__currency__code"],
            "name": metric["account__currency__name"],
            "decimal_places": metric["account__currency__decimal_places"],
            "prefix": metric["account__currency__prefix"],
            "suffix": metric["account__currency__suffix"],
        },
        **amounts,
    }

    if metric["account__currency__exchange_currency"]:
        currency_id = metric["account__currency"]
        from_currency = Currency.objects.get(id=currency_id)
        exchange_currency = Currency.objects.get(
            id=metric["account__currency__exchange_currency"]
        )
        exchanged = {}
        for field in _AMOUNT_FIELDS:
            amount, prefix, suffix, decimal_places = convert(
                amount=amounts[field],
                from_currency=from_currency,
                to_currency=exchange_currency,
            )
            if amount is not None:
                exchanged[field] = amount
                if "currency" not in exchanged:
                    exchanged["currency"] = {
                        "prefix": prefix,
                        "suffix": suffix,
                        "decimal_places": decimal_places,
                        "code": exchange_currency.code,
                        "name": exchange_currency.name,
                    }
        if exchanged:
            data["exchanged"] = exchanged

    return data


def _add_to_parent_currencies(parent_currencies, currency_id, currency_data):
    """Add currency amounts from a subcategory into the parent's rolled-up totals."""
    if currency_id not in parent_currencies:
        parent_currencies[currency_id] = {
            "currency": currency_data["currency"],
            **_zero_amounts(),
        }
    for field in _AMOUNT_FIELDS:
        parent_currencies[currency_id][field] += currency_data[field]


def get_categories_totals(
    transactions_queryset, ignore_empty=False, show_entities=False
):
    # Query 1: category + currency aggregations (with parent info)
    category_currency_metrics = (
        transactions_queryset.values(
            "category",
            "category__name",
            "category__parent",
            "category__parent__name",
            "account__currency",
            "account__currency__code",
            "account__currency__name",
            "account__currency__decimal_places",
            "account__currency__prefix",
            "account__currency__suffix",
            "account__currency__exchange_currency",
        )
        .annotate(**_AMOUNT_ANNOTATION)
        .order_by("category__parent__name", "category__name")
    )

    # Query 2: tag aggregations (with parent info for routing)
    tag_metrics = transactions_queryset.values(
        "category",
        "category__parent",
        "tags",
        "tags__name",
        "account__currency",
        "account__currency__code",
        "account__currency__name",
        "account__currency__decimal_places",
        "account__currency__prefix",
        "account__currency__suffix",
        "account__currency__exchange_currency",
    ).annotate(**_AMOUNT_ANNOTATION)

    # --- Pass 1: flat dict of all category+currency metrics ---
    # flat_cats[cat_id] = {name, parent_id, parent_name, currencies: {cur_id: data}}
    flat_cats = {}

    for metric in category_currency_metrics:
        category_id = metric["category"]
        parent_id = metric["category__parent"]
        currency_id = metric["account__currency"]

        amounts = _derived_totals(metric)

        if ignore_empty and all(amounts[f] == Decimal("0") for f in _AMOUNT_FIELDS):
            continue

        if category_id not in flat_cats:
            flat_cats[category_id] = {
                "name": metric["category__name"],
                "parent_id": parent_id,
                "parent_name": metric["category__parent__name"],
                "currencies": {},
                "tags": {},
                "subcategories": {},
            }

        flat_cats[category_id]["currencies"][currency_id] = _build_currency_data(
            metric, amounts
        )

    # --- Pass 2: build hierarchical result ---
    # result contains only root categories; subcategories are nested inside
    result = {}

    for cat_id, cat_data in flat_cats.items():
        parent_id = cat_data["parent_id"]

        if parent_id is None:
            # Root category
            if cat_id not in result:
                result[cat_id] = cat_data
            else:
                # Was created as a placeholder; merge currencies
                result[cat_id]["name"] = cat_data["name"]
                for cur_id, cur_data in cat_data["currencies"].items():
                    _add_to_parent_currencies(
                        result[cat_id]["currencies"], cur_id, cur_data
                    )
        else:
            # Subcategory — ensure parent exists in result
            if parent_id not in result:
                result[parent_id] = {
                    "name": cat_data["parent_name"],
                    "parent_id": None,
                    "parent_name": None,
                    "currencies": {},
                    "tags": {},
                    "subcategories": {},
                }

            # Nest under parent's subcategories
            result[parent_id]["subcategories"][cat_id] = {
                "name": cat_data["name"],
                "currencies": cat_data["currencies"],
                "tags": {},
            }

            # Roll up amounts into parent's currencies
            for cur_id, cur_data in cat_data["currencies"].items():
                _add_to_parent_currencies(
                    result[parent_id]["currencies"], cur_id, cur_data
                )

    # --- Pass 3: tag processing ---
    for tag_metric in tag_metrics:
        category_id = tag_metric["category"]
        parent_id = tag_metric["category__parent"]
        tag_id = tag_metric["tags"]
        currency_id = tag_metric["account__currency"]

        amounts = _derived_totals(tag_metric)
        tag_key = tag_id if tag_id is not None else "untagged"
        tag_name = tag_metric["tags__name"] if tag_id is not None else None

        if parent_id is None:
            # Tag belongs to a root category
            if category_id not in result:
                continue
            container = result[category_id]["tags"]
        else:
            # Tag belongs to a subcategory
            if parent_id not in result:
                continue
            if category_id not in result[parent_id]["subcategories"]:
                continue
            container = result[parent_id]["subcategories"][category_id]["tags"]

        if tag_key not in container:
            container[tag_key] = {
                "name": tag_name,
                "currencies": {},
                "entities": {},
            }

        container[tag_key]["currencies"][currency_id] = _build_currency_data(
            tag_metric, amounts
        )

    # --- Pass 4: entity processing ---
    if show_entities:
        entity_metrics = transactions_queryset.values(
            "category",
            "category__parent",
            "tags",
            "entities",
            "entities__name",
            "account__currency",
            "account__currency__code",
            "account__currency__name",
            "account__currency__decimal_places",
            "account__currency__prefix",
            "account__currency__suffix",
            "account__currency__exchange_currency",
        ).annotate(**_AMOUNT_ANNOTATION)

        for entity_metric in entity_metrics:
            category_id = entity_metric["category"]
            parent_id = entity_metric["category__parent"]
            tag_id = entity_metric["tags"]
            entity_id = entity_metric["entities"]
            currency_id = entity_metric["account__currency"]

            amounts = _derived_totals(entity_metric)
            tag_key = tag_id if tag_id is not None else "untagged"

            if parent_id is None:
                if category_id not in result:
                    continue
                cat_tags = result[category_id]["tags"]
            else:
                if parent_id not in result:
                    continue
                if category_id not in result[parent_id]["subcategories"]:
                    continue
                cat_tags = result[parent_id]["subcategories"][category_id]["tags"]

            if tag_key not in cat_tags:
                continue

            entity_key = entity_id if entity_id is not None else "no_entity"
            entity_name = (
                entity_metric["entities__name"] if entity_id is not None else None
            )

            if "entities" not in cat_tags[tag_key]:
                cat_tags[tag_key]["entities"] = {}

            if entity_key not in cat_tags[tag_key]["entities"]:
                cat_tags[tag_key]["entities"][entity_key] = {
                    "name": entity_name,
                    "currencies": {},
                }

            cat_tags[tag_key]["entities"][entity_key]["currencies"][
                currency_id
            ] = _build_currency_data(entity_metric, amounts)

    return result
