"""Focused tests for public event-service requests and staff approval."""
import os
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

TEST_DB = tempfile.NamedTemporaryFile(prefix="tripleforce-events-", suffix=".db", delete=False)
TEST_DB.close()
os.environ["DATABASE_URL"] = "sqlite:///" + TEST_DB.name
os.environ["SECRET_KEY"] = "test-event-services-secret"
os.environ["MAIL_USERNAME"] = ""

from app import create_app
from app.extensions import db
from app.models import (
    Customer,
    EventServiceExpense,
    EventServicePayment,
    EventServiceRequest,
    User,
)
from app.event_services.pricing import calculate_event_estimate


class EventServicesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)

    @classmethod
    def tearDownClass(cls):
        try:
            os.remove(TEST_DB.name)
        except FileNotFoundError:
            pass

    def setUp(self):
        with self.app.app_context():
            db.drop_all()
            db.create_all()
            for email, role in (
                ("admin@example.com", "admin"),
                ("dispatcher@example.com", "dispatcher"),
                ("driver@example.com", "driver"),
            ):
                user = User(email=email, role=role, is_active_user=True)
                user.set_password("EventServices123!")
                db.session.add(user)
            customer = Customer(
                business_name="Customer Account",
                category="Other",
                status="active",
            )
            db.session.add(customer)
            db.session.flush()
            user = User(
                email="customer@example.com",
                role="customer",
                customer_id=customer.id,
                is_active_user=True,
            )
            user.set_password("EventServices123!")
            db.session.add(user)
            db.session.commit()
        self.client = self.app.test_client()

    def login(self, role="admin"):
        return self.client.post(
            "/auth/login",
            data={
                "email": f"{role}@example.com",
                "password": "EventServices123!",
            },
            follow_redirects=True,
        )

    @staticmethod
    def request_payload(**overrides):
        return {
            "business_name": "Northside Events",
            "contact_name": "Jordan Lee",
            "email": "Jordan@Example.com",
            "phone": "555-010-2000",
            "pickup_address": "10 Main Street, Newark, NJ",
            "venue_address": "100 Broad Street, Newark, NJ",
            "event_datetime": "2026-12-27T09:00",
            "event_delivery": "y",
            "setup_assistance": "y",
            "setup_hours": "2",
            "instructions": "Use the loading entrance.",
            **overrides,
        }

    def create_request(self, **overrides):
        with patch("app.event_services.routes.get_driving_distance", return_value=15):
            response = self.client.post(
                "/event-services/request",
                data=self.request_payload(**overrides),
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            return EventServiceRequest.query.order_by(
                EventServiceRequest.id.desc()
            ).first().id

    def test_public_homepage_has_separate_event_services_column(self):
        response = self.client.get("/")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Request a Pickup", page)
        self.assertIn("Request Cleaning Service", page)
        self.assertIn('id="event-services-heading"', page)
        self.assertIn("Event Services", page)
        self.assertIn("$2.50 per additional mile", self.client.get(
            "/event-services/request"
        ).get_data(as_text=True))

    def test_request_calculates_prices_server_side_and_requires_manual_mileage_review(self):
        request_id = self.create_request()
        with self.app.app_context():
            event = db.session.get(EventServiceRequest, request_id)
            self.assertEqual(event.email, "jordan@example.com")
            self.assertEqual(event.estimated_price, Decimal("192.50"))
            self.assertEqual(event.mileage, Decimal("15.00"))
            self.assertEqual(event.mileage_status, "available")
            self.assertFalse(event.requires_manual_review)
            self.assertEqual(event.status, "new")
            self.assertFalse(event.quote_approved)
            self.assertEqual(event.event_datetime, datetime(2026, 12, 27, 9, 0))

        with patch("app.event_services.routes.get_driving_distance", return_value=None):
            response = self.client.post(
                "/event-services/request",
                data=self.request_payload(setup_assistance="", setup_hours="0"),
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            event = EventServiceRequest.query.order_by(
                EventServiceRequest.id.desc()
            ).first()
            self.assertEqual(event.estimated_price, Decimal("100.00"))
            self.assertIsNone(event.mileage)
            self.assertEqual(event.mileage_status, "unavailable")
            self.assertTrue(event.requires_manual_review)

    def test_return_visit_and_minimum_booking_pricing(self):
        estimate, legs = calculate_event_estimate(
            event_delivery=True,
            equipment_pickup=True,
            return_visit=True,
            setup_hours=0,
            breakdown_hours=0,
            mileage=12,
        )
        self.assertEqual(legs, 3)
        self.assertEqual(estimate, Decimal("315.00"))
        estimate, legs = calculate_event_estimate(
            event_delivery=False,
            equipment_pickup=False,
            return_visit=False,
            setup_hours=1,
            breakdown_hours=0,
            mileage=None,
        )
        self.assertEqual(legs, 0)
        self.assertEqual(estimate, Decimal("100.00"))

    def test_public_form_rejects_missing_service_and_unmatched_assistance_hours(self):
        invalid_payloads = (
            self.request_payload(
                event_delivery="",
                setup_assistance="",
                setup_hours="0",
            ),
            self.request_payload(setup_assistance="", setup_hours="2"),
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post("/event-services/request", data=payload)
                self.assertEqual(response.status_code, 200)
                with self.app.app_context():
                    self.assertEqual(EventServiceRequest.query.count(), 0)

    def test_staff_approval_is_required_and_overlapping_schedule_warns(self):
        first_id = self.create_request()
        second_id = self.create_request(business_name="Second Events")
        self.login("dispatcher")

        response = self.client.post(
            f"/event-services/{first_id}",
            data={
                "quote_amount": "200",
                "quote_approved": "",
                "scheduled_start": "2026-12-27T09:00",
                "scheduled_end": "2026-12-27T11:00",
                "status": "scheduled",
            },
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            event = db.session.get(EventServiceRequest, first_id)
            self.assertEqual(event.status, "new")
            self.assertFalse(event.quote_approved)

        response = self.client.post(
            f"/event-services/{first_id}",
            data={
                "quote_amount": "200",
                "quote_approved": "y",
                "scheduled_start": "2026-12-27T09:00",
                "scheduled_end": "2026-12-27T11:00",
                "status": "scheduled",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            event = db.session.get(EventServiceRequest, first_id)
            self.assertTrue(event.quote_approved)
            self.assertEqual(event.status, "scheduled")

        response = self.client.post(
            f"/event-services/{second_id}",
            data={
                "quote_amount": "200",
                "quote_approved": "y",
                "scheduled_start": "2026-12-27T10:00",
                "scheduled_end": "2026-12-27T12:00",
                "status": "scheduled",
            },
            follow_redirects=True,
        )
        self.assertIn("Schedule overlap warning", response.get_data(as_text=True))
        self.assertIn("Schedule overlap", self.client.get(
            f"/event-services/{second_id}"
        ).get_data(as_text=True))

    def test_staff_quote_cannot_undercut_minimum_and_forms_require_csrf(self):
        request_id = self.create_request()
        self.login("dispatcher")
        response = self.client.post(
            f"/event-services/{request_id}",
            data={"quote_amount": "99.99", "status": "quoted"},
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertIsNone(db.session.get(EventServiceRequest, request_id).quote_amount)

        self.app.config["WTF_CSRF_ENABLED"] = True
        try:
            response = self.client.post(
                "/event-services/request",
                data=self.request_payload(),
            )
            self.assertEqual(response.status_code, 400)
            response = self.client.post(
                f"/event-services/{request_id}",
                data={"quote_amount": "200", "status": "quoted"},
            )
            self.assertEqual(response.status_code, 400)
        finally:
            self.app.config["WTF_CSRF_ENABLED"] = False

    def test_staff_can_record_payments_expenses_and_view_net_revenue(self):
        request_id = self.create_request()
        self.login("dispatcher")
        response = self.client.post(
            f"/event-services/{request_id}/payments",
            data={
                "amount": "250.00",
                "payment_date": "2026-12-27",
                "payment_method": "ACH",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            f"/event-services/{request_id}/expenses",
            data={
                "expense_date": "2026-12-27",
                "category": "Equipment",
                "description": "Packing supplies",
                "amount": "50.00",
                "vendor": "Supply Co.",
            },
            follow_redirects=True,
        )
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("$200.00", page)
        with self.app.app_context():
            event = db.session.get(EventServiceRequest, request_id)
            self.assertEqual(event.total_payments, Decimal("250.00"))
            self.assertEqual(event.total_expenses, Decimal("50.00"))
            self.assertEqual(event.remaining_revenue, Decimal("200.00"))
            self.assertEqual(EventServicePayment.query.count(), 1)
            self.assertEqual(EventServiceExpense.query.count(), 1)

    def test_staff_routes_are_protected_and_customer_can_only_submit_public_request(self):
        self.assertIn(
            "/auth/login",
            self.client.get("/event-services/").headers["Location"],
        )
        self.login("driver")
        self.assertEqual(self.client.get("/event-services/").status_code, 403)
        self.client.get("/auth/logout")
        self.login("customer")
        self.assertEqual(self.client.get("/event-services/request").status_code, 200)
        self.assertEqual(self.client.get("/event-services/").status_code, 403)
        self.assertEqual(self.client.get("/event-services/1").status_code, 403)
        self.assertEqual(
            self.client.post("/event-services/1/payments").status_code, 403
        )

    def test_staff_dashboard_shows_separate_event_services_column(self):
        self.create_request()
        self.login("admin")
        response = self.client.get("/dashboard")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Event Services", page)
        self.assertIn("Manage events", page)
        self.assertIn("Northside Events", page)
        self.assertIn("Cleaning Services", page)


if __name__ == "__main__":
    unittest.main()
