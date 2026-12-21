"""Focused tests for public restroom cleaning requests and staff workflows."""
import os
import tempfile
import unittest
from datetime import date
from decimal import Decimal

TEST_DB = tempfile.NamedTemporaryFile(prefix="tripleforce-cleaning-", suffix=".db", delete=False)
TEST_DB.close()
os.environ["DATABASE_URL"] = "sqlite:///" + TEST_DB.name
os.environ["SECRET_KEY"] = "test-cleaning-secret"
os.environ["MAIL_USERNAME"] = ""

from app import create_app
from app.extensions import db
from app.models import Customer, RestroomCleaningRequest, User


class CleaningServicesTests(unittest.TestCase):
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
                user.set_password("CleaningPass123!")
                db.session.add(user)
            db.session.commit()
        self.client = self.app.test_client()

    def login(self, role="admin"):
        return self.client.post(
            "/auth/login",
            data={"email": f"{role}@example.com", "password": "CleaningPass123!"},
            follow_redirects=True,
        )

    @staticmethod
    def request_payload():
        return {
            "business_name": "Northside Offices",
            "contact_name": "Jordan Lee",
            "email": "jordan@example.com",
            "phone": "555-010-2000",
            "service_address": "10 Main Street, Newark, NJ 07102",
            "cleaning_type": "deep",
            "frequency": "weekly",
            "preferred_date": "2026-12-27",
            "site_details": "Two restrooms; use rear entrance.",
        }

    def test_public_form_creates_cleaning_request(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        response = self.client.get("/cleaning-services/request")
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.assertEqual(response.status_code, 200)
        for field in (
            "business_name", "contact_name", "email", "phone", "service_address",
            "cleaning_type", "frequency", "preferred_date", "site_details",
        ):
            self.assertIn(f'name="{field}"', response.get_data(as_text=True))
        self.assertIn("csrf_token", response.get_data(as_text=True))
        page = response.get_data(as_text=True)
        for price in ("$75.00", "$150.00", "$200.00"):
            self.assertIn(price, page)
        self.assertIn("$75.00 per visit", page)
        self.assertIn("restroom count, size, condition, and cleaning frequency", page)
        self.assertIn("cleaningType.addEventListener(\"change\"", page)

        for cleaning_type, expected_price in (
            ("standard", Decimal("75.00")),
            ("deep", Decimal("150.00")),
            ("sanitization", Decimal("200.00")),
        ):
            payload = self.request_payload()
            payload["cleaning_type"] = cleaning_type
            # The submitted estimate is ignored; the server calculates it.
            payload["estimated_starting_price"] = "0.01"
            response = self.client.post(
                "/cleaning-services/request", data=payload, follow_redirects=True
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn("Cleaning Request Received", response.get_data(as_text=True))

        with self.app.app_context():
            requests = RestroomCleaningRequest.query.order_by(
                RestroomCleaningRequest.id
            ).all()
            self.assertEqual(
                [request.estimated_starting_price for request in requests],
                [Decimal("75.00"), Decimal("150.00"), Decimal("200.00")],
            )
            self.assertEqual(
                [request.cleaning_type for request in requests],
                ["standard", "deep", "sanitization"],
            )
            self.assertTrue(all(request.status == "new" for request in requests))

    def test_staff_can_quote_schedule_and_update_status(self):
        with self.app.app_context():
            payload = self.request_payload()
            payload["preferred_date"] = date(2026, 12, 27)
            cleaning_request = RestroomCleaningRequest(
                **payload,
            )
            db.session.add(cleaning_request)
            db.session.commit()
            request_id = cleaning_request.id

        self.login("dispatcher")
        response = self.client.get(f"/cleaning-services/{request_id}")
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            f"/cleaning-services/{request_id}",
            data={
                "quote_amount": "250.50",
                "quote_approved": "y",
                "quote_notes": "Includes weekly supply restocking.",
                "scheduled_date": "2026-12-29",
                "status": "scheduled",
                "staff_notes": "Confirm entry instructions before first visit.",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Cleaning request updated", response.get_data(as_text=True))
        with self.app.app_context():
            updated = db.session.get(RestroomCleaningRequest, request_id)
            self.assertEqual(updated.quote_amount, Decimal("250.50"))
            self.assertTrue(updated.quote_approved)
            self.assertEqual(updated.scheduled_date, date(2026, 12, 29))
            self.assertEqual(updated.status, "scheduled")

        response = self.client.post(
            f"/cleaning-services/{request_id}",
            data={"quote_amount": "-1", "status": "scheduled"},
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            unchanged = db.session.get(RestroomCleaningRequest, request_id)
            self.assertEqual(unchanged.quote_amount, Decimal("250.50"))
            self.assertTrue(unchanged.quote_approved)
            self.assertEqual(unchanged.scheduled_date, date(2026, 12, 29))
            self.assertEqual(unchanged.status, "scheduled")

        response = self.client.post(
            f"/cleaning-services/{request_id}",
            data={"quote_amount": "", "quote_approved": "y", "status": "new"},
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            unchanged = db.session.get(RestroomCleaningRequest, request_id)
            self.assertEqual(unchanged.quote_amount, Decimal("250.50"))
            self.assertTrue(unchanged.quote_approved)

    def test_staff_routes_enforce_roles_and_sidebar(self):
        self.assertIn("/auth/login", self.client.get("/cleaning-services/").headers["Location"])
        self.login("driver")
        self.assertEqual(self.client.get("/cleaning-services/").status_code, 403)
        self.client.get("/auth/logout")
        self.login("dispatcher")
        response = self.client.get("/cleaning-services/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Cleaning Services", response.get_data(as_text=True))

    def test_customer_can_use_public_form_but_not_staff_routes(self):
        with self.app.app_context():
            customer = Customer(
                business_name="Portal Customer",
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
            user.set_password("CleaningPass123!")
            db.session.add(user)
            db.session.commit()

        self.login("customer")
        response = self.client.get("/cleaning-services/request")
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            "/cleaning-services/request",
            data=self.request_payload(),
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Cleaning Request Received", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/cleaning-services/").status_code, 403)
        self.assertEqual(self.client.get("/cleaning-services/1").status_code, 403)

    def test_forms_reject_invalid_values_and_csrf_is_required(self):
        payload = self.request_payload()
        payload["cleaning_type"] = "not-a-cleaning-type"
        self.client.post("/cleaning-services/request", data=payload)
        with self.app.app_context():
            self.assertEqual(RestroomCleaningRequest.query.count(), 0)

        self.login()
        self.app.config["WTF_CSRF_ENABLED"] = True
        try:
            response = self.client.post(
                "/cleaning-services/request", data=self.request_payload()
            )
            self.assertEqual(response.status_code, 400)
            response = self.client.post(
                "/cleaning-services/1",
                data={"quote_amount": "20", "status": "completed"},
            )
            self.assertEqual(response.status_code, 400)
        finally:
            self.app.config["WTF_CSRF_ENABLED"] = False


if __name__ == "__main__":
    unittest.main()
