"""Estimate event-service requests using the published solo-operator rates."""
from decimal import Decimal, ROUND_HALF_UP


MINIMUM_BOOKING = Decimal("100.00")
TRANSPORT_LEG_BASE = Decimal("100.00")
INCLUDED_MILES_PER_LEG = Decimal("10")
ADDITIONAL_MILE_RATE = Decimal("2.50")
ASSISTANCE_HOURLY_RATE = Decimal("40.00")


def calculate_event_estimate(
    *, event_delivery, equipment_pickup, return_visit,
    setup_hours, breakdown_hours, mileage,
):
    """Return (estimate, transport leg count) without trusting client pricing."""
    transport_legs = int(bool(event_delivery)) + int(bool(equipment_pickup))
    if transport_legs:
        transport_legs += int(bool(return_visit))

    estimate = TRANSPORT_LEG_BASE * transport_legs
    if mileage is not None and transport_legs:
        extra_miles = max(Decimal("0"), Decimal(str(mileage)) - INCLUDED_MILES_PER_LEG)
        estimate += extra_miles * ADDITIONAL_MILE_RATE * transport_legs

    estimate += (
        Decimal(str(setup_hours or 0)) + Decimal(str(breakdown_hours or 0))
    ) * ASSISTANCE_HOURLY_RATE
    estimate = max(estimate, MINIMUM_BOOKING)
    return estimate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), transport_legs
