from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.extensions import db
from app.forms import RestroomCleaningRequestForm, RestroomCleaningStaffForm
from app.models import RestroomCleaningRequest
from app.cleaning_services.pricing import CLEANING_STARTING_PRICES, get_cleaning_starting_price
from app.utils import dispatcher_or_above

cleaning_services = Blueprint("cleaning_services", __name__)


@cleaning_services.route("/request", methods=["GET", "POST"])
def request_service():
    form = RestroomCleaningRequestForm()
    if form.validate_on_submit():
        cleaning_request = RestroomCleaningRequest(
            business_name=form.business_name.data.strip(),
            contact_name=form.contact_name.data.strip(),
            email=form.email.data.strip().lower(),
            phone=form.phone.data.strip(),
            service_address=form.service_address.data.strip(),
            cleaning_type=form.cleaning_type.data,
            frequency=form.frequency.data,
            preferred_date=form.preferred_date.data,
            site_details=(form.site_details.data or "").strip() or None,
            estimated_starting_price=get_cleaning_starting_price(form.cleaning_type.data),
        )
        db.session.add(cleaning_request)
        db.session.commit()
        flash("Your restroom cleaning request has been received. Our team will contact you shortly.", "success")
        return redirect(url_for("cleaning_services.request_service", submitted=1))
    return render_template(
        "cleaning_services/request.html",
        form=form,
        submitted=request.method == "GET" and request.args.get("submitted") == "1",
        starting_prices={
            cleaning_type: "${:,.2f}".format(amount)
            for cleaning_type, amount in CLEANING_STARTING_PRICES.items()
        },
    )


@cleaning_services.route("/", methods=["GET"])
@login_required
@dispatcher_or_above
def dashboard():
    requests = RestroomCleaningRequest.query.order_by(
        RestroomCleaningRequest.created_at.desc()
    ).all()
    return render_template("cleaning_services/index.html", requests=requests)


@cleaning_services.route("/<int:request_id>", methods=["GET", "POST"])
@login_required
@dispatcher_or_above
def detail(request_id):
    cleaning_request = db.session.get(RestroomCleaningRequest, request_id)
    if cleaning_request is None:
        abort(404)

    form = RestroomCleaningStaffForm(obj=cleaning_request)
    if form.validate_on_submit():
        if form.quote_approved.data and not form.quote_amount.data:
            form.quote_approved.errors.append("Enter a final quote before approving it.")
        if form.status.data == "scheduled" and not form.scheduled_date.data:
            form.scheduled_date.errors.append(
                "Enter a scheduled cleaning date before marking this request as scheduled."
            )
        if not form.errors:
            cleaning_request.quote_amount = form.quote_amount.data
            cleaning_request.quote_approved = form.quote_approved.data
            cleaning_request.quote_notes = (form.quote_notes.data or "").strip() or None
            cleaning_request.scheduled_date = form.scheduled_date.data
            cleaning_request.status = form.status.data
            cleaning_request.staff_notes = (form.staff_notes.data or "").strip() or None
            cleaning_request.updated_at = datetime.utcnow()
            db.session.commit()
            flash("Cleaning request updated.", "success")
            return redirect(url_for("cleaning_services.detail", request_id=cleaning_request.id))

    return render_template(
        "cleaning_services/detail.html",
        cleaning_request=cleaning_request,
        form=form,
    )
