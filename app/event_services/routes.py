from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.event_services.pricing import calculate_event_estimate
from app.extensions import db
from app.forms import (
    EventServiceExpenseForm,
    EventServicePaymentForm,
    EventServiceRequestForm,
    EventServiceStaffForm,
)
from app.models import EventServiceExpense, EventServicePayment, EventServiceRequest
from app.utils import dispatcher_or_above, get_driving_distance

event_services = Blueprint("event_services", __name__)


@event_services.route("/request", methods=["GET", "POST"])
def request_service():
    form = EventServiceRequestForm()
    if form.validate_on_submit():
        services_selected = any((
            form.event_delivery.data,
            form.setup_assistance.data,
            form.breakdown_assistance.data,
            form.equipment_pickup.data,
        ))
        if not services_selected:
            form.event_delivery.errors.append("Select at least one event service.")
        if form.setup_assistance.data != ((form.setup_hours.data or 0) > 0):
            form.setup_assistance.errors.append(
                "Select setup assistance and enter its hours, or leave both blank."
            )
        if form.breakdown_assistance.data != ((form.breakdown_hours.data or 0) > 0):
            form.breakdown_assistance.errors.append(
                "Select breakdown assistance and enter its hours, or leave both blank."
            )
        if form.return_visit.data and not (
            form.event_delivery.data or form.equipment_pickup.data
        ):
            form.return_visit.errors.append(
                "A return visit requires event delivery or equipment pickup."
            )

        if not form.errors:
            has_transport = form.event_delivery.data or form.equipment_pickup.data
            mileage = (
                get_driving_distance(
                    form.pickup_address.data.strip(), form.venue_address.data.strip()
                )
                if has_transport else None
            )
            estimated_price, _ = calculate_event_estimate(
                event_delivery=form.event_delivery.data,
                equipment_pickup=form.equipment_pickup.data,
                return_visit=form.return_visit.data,
                setup_hours=form.setup_hours.data,
                breakdown_hours=form.breakdown_hours.data,
                mileage=mileage,
            )
            event_request = EventServiceRequest(
                business_name=form.business_name.data.strip(),
                contact_name=form.contact_name.data.strip(),
                email=form.email.data.strip().lower(),
                phone=form.phone.data.strip(),
                pickup_address=form.pickup_address.data.strip(),
                venue_address=form.venue_address.data.strip(),
                event_datetime=form.event_datetime.data,
                return_visit=form.return_visit.data,
                setup_hours=form.setup_hours.data or 0,
                breakdown_hours=form.breakdown_hours.data or 0,
                event_delivery=form.event_delivery.data,
                setup_assistance=form.setup_assistance.data,
                breakdown_assistance=form.breakdown_assistance.data,
                equipment_pickup=form.equipment_pickup.data,
                instructions=(form.instructions.data or "").strip() or None,
                mileage=mileage,
                mileage_status=(
                    "available" if mileage is not None else
                    "unavailable" if has_transport else "not_required"
                ),
                estimated_price=estimated_price,
                requires_manual_review=has_transport and mileage is None,
            )
            db.session.add(event_request)
            db.session.commit()
            flash(
                "Your event-services request was received. It is not confirmed; "
                "we will contact you after reviewing the quote and schedule.",
                "success",
            )
            return redirect(url_for("event_services.request_service", submitted=1))

    return render_template(
        "event_services/request.html",
        form=form,
        submitted=request.method == "GET" and request.args.get("submitted") == "1",
    )


@event_services.route("/", methods=["GET"])
@login_required
@dispatcher_or_above
def dashboard():
    requests = EventServiceRequest.query.order_by(
        EventServiceRequest.created_at.desc()
    ).all()
    pending_count = EventServiceRequest.query.filter(
        EventServiceRequest.status == "new"
    ).count()
    total_payments = sum((event.total_payments for event in requests), 0)
    total_expenses = sum((event.total_expenses for event in requests), 0)
    return render_template(
        "event_services/index.html",
        requests=requests,
        pending_count=pending_count,
        total_payments=total_payments,
        total_expenses=total_expenses,
        remaining_revenue=total_payments - total_expenses,
    )


@event_services.route("/<int:request_id>", methods=["GET", "POST"])
@login_required
@dispatcher_or_above
def detail(request_id):
    event_request = db.session.get(EventServiceRequest, request_id)
    if event_request is None:
        abort(404)

    form = EventServiceStaffForm(obj=event_request)
    if not form.is_submitted():
        form.status.data = event_request.status
    if form.validate_on_submit():
        if form.quote_amount.data is not None and form.quote_amount.data < 100:
            form.quote_amount.errors.append(
                "The final quote cannot be below the $100 minimum booking."
            )
        if form.quote_approved.data and not form.quote_amount.data:
            form.quote_amount.errors.append("Enter a final quote before approving it.")
        if form.status.data in ("scheduled", "completed"):
            if not form.quote_approved.data:
                form.quote_approved.errors.append(
                    "Approve the quote before confirming an event booking."
                )
            if not form.scheduled_start.data or not form.scheduled_end.data:
                form.scheduled_start.errors.append(
                    "Enter both schedule start and end times before confirming."
                )
            elif form.scheduled_start.data >= form.scheduled_end.data:
                form.scheduled_end.errors.append(
                    "Scheduled end must be after scheduled start."
                )

        if not form.errors:
            overlap = None
            if form.status.data == "scheduled":
                overlap = EventServiceRequest.query.filter(
                    EventServiceRequest.id != event_request.id,
                    EventServiceRequest.status == "scheduled",
                    EventServiceRequest.scheduled_start < form.scheduled_end.data,
                    EventServiceRequest.scheduled_end > form.scheduled_start.data,
                ).first()

            event_request.quote_amount = form.quote_amount.data
            event_request.quote_approved = form.quote_approved.data
            event_request.quote_notes = (form.quote_notes.data or "").strip() or None
            event_request.scheduled_start = form.scheduled_start.data
            event_request.scheduled_end = form.scheduled_end.data
            event_request.status = form.status.data
            event_request.staff_notes = (form.staff_notes.data or "").strip() or None
            event_request.updated_at = datetime.utcnow()
            db.session.commit()
            flash("Event-services request updated.", "success")
            if overlap:
                flash(
                    "Schedule overlap warning: this time conflicts with event "
                    f"request #{overlap.id}. Review the solo-operator schedule.",
                    "warning",
                )
            return redirect(
                url_for("event_services.detail", request_id=event_request.id)
            )

    overlaps = []
    if event_request.scheduled_start and event_request.scheduled_end:
        overlaps = EventServiceRequest.query.filter(
            EventServiceRequest.id != event_request.id,
            EventServiceRequest.status == "scheduled",
            EventServiceRequest.scheduled_start < event_request.scheduled_end,
            EventServiceRequest.scheduled_end > event_request.scheduled_start,
        ).order_by(EventServiceRequest.scheduled_start).all()

    payment_form = EventServicePaymentForm()
    expense_form = EventServiceExpenseForm()
    return render_template(
        "event_services/detail.html",
        event_request=event_request,
        form=form,
        payment_form=payment_form,
        expense_form=expense_form,
        overlaps=overlaps,
    )


@event_services.route("/<int:request_id>/payments", methods=["POST"])
@login_required
@dispatcher_or_above
def add_payment(request_id):
    event_request = db.session.get(EventServiceRequest, request_id)
    if event_request is None:
        abort(404)
    form = EventServicePaymentForm()
    if form.validate_on_submit():
        db.session.add(EventServicePayment(
            event_request=event_request,
            amount=form.amount.data,
            payment_date=form.payment_date.data,
            payment_method=form.payment_method.data,
            reference_number=(form.reference_number.data or "").strip() or None,
            notes=(form.notes.data or "").strip() or None,
        ))
        db.session.commit()
        flash("Event payment recorded.", "success")
    else:
        flash("Enter a valid payment amount and date.", "danger")
    return redirect(url_for("event_services.detail", request_id=request_id))


@event_services.route("/<int:request_id>/expenses", methods=["POST"])
@login_required
@dispatcher_or_above
def add_expense(request_id):
    event_request = db.session.get(EventServiceRequest, request_id)
    if event_request is None:
        abort(404)
    form = EventServiceExpenseForm()
    if form.validate_on_submit():
        db.session.add(EventServiceExpense(
            event_request=event_request,
            expense_date=form.expense_date.data,
            category=form.category.data,
            description=(form.description.data or "").strip() or None,
            amount=form.amount.data,
            vendor=(form.vendor.data or "").strip() or None,
        ))
        db.session.commit()
        flash("Event expense recorded.", "success")
    else:
        flash("Enter a valid expense amount and date.", "danger")
    return redirect(url_for("event_services.detail", request_id=request_id))
