from decimal import Decimal


CLEANING_STARTING_PRICES = {
    "standard": Decimal("75.00"),
    "deep": Decimal("150.00"),
    "sanitization": Decimal("200.00"),
}


def get_cleaning_starting_price(cleaning_type):
    """Return the server-owned per-visit starting price for a cleaning type."""
    try:
        return CLEANING_STARTING_PRICES[cleaning_type]
    except KeyError:
        raise ValueError("Unsupported restroom cleaning type.") from None
