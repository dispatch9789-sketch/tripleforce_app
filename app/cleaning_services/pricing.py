from decimal import Decimal


FIRST_RESTROOM_PRICES = {
    "standard": Decimal("75.00"),
    "deep": Decimal("150.00"),
    "sanitization": Decimal("200.00"),
}

ADDITIONAL_RESTROOM_PRICES = {
    "standard": Decimal("40.00"),
    "deep": Decimal("75.00"),
    "sanitization": Decimal("100.00"),
}

RESTROOM_SIZE_ADJUSTMENTS = {
    "small": Decimal("0.00"),
    "medium": Decimal("15.00"),
    "large": Decimal("35.00"),
}


def calculate_cleaning_estimate(cleaning_type, restroom_quantity, restroom_size):
    """Calculate an authoritative per-visit estimate from approved rates."""
    if cleaning_type not in FIRST_RESTROOM_PRICES:
        raise ValueError("Unsupported restroom cleaning type.")
    if restroom_size not in RESTROOM_SIZE_ADJUSTMENTS:
        raise ValueError("Unsupported restroom size.")
    if isinstance(restroom_quantity, bool) or not isinstance(restroom_quantity, int):
        raise ValueError("Restroom quantity must be a whole number.")
    if restroom_quantity < 1:
        raise ValueError("At least one restroom is required.")

    return (
        FIRST_RESTROOM_PRICES[cleaning_type]
        + ADDITIONAL_RESTROOM_PRICES[cleaning_type] * (restroom_quantity - 1)
        + RESTROOM_SIZE_ADJUSTMENTS[restroom_size] * restroom_quantity
    )


def get_cleaning_price_matrix():
    """Return display-ready rates for the public estimate selector."""
    size_adjustments = {
        size: "${:,.2f}".format(amount)
        for size, amount in RESTROOM_SIZE_ADJUSTMENTS.items()
    }
    matrix = {}
    for cleaning_type, first_price in FIRST_RESTROOM_PRICES.items():
        matrix[cleaning_type] = {
            "first_restroom": "${:,.2f}".format(first_price),
            "additional_restroom": "${:,.2f}".format(
                ADDITIONAL_RESTROOM_PRICES[cleaning_type]
            ),
            "size_adjustments": size_adjustments,
        }
    return matrix
