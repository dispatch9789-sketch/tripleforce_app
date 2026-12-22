"""Focused tests for public restroom cleaning requests and staff workflows."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser

TEST_DB = tempfile.NamedTemporaryFile(prefix="tripleforce-cleaning-", suffix=".db", delete=False)
TEST_DB.close()
os.environ["DATABASE_URL"] = "sqlite:///" + TEST_DB.name
os.environ["SECRET_KEY"] = "test-cleaning-secret"
os.environ["MAIL_USERNAME"] = ""

from app import create_app
from app.extensions import db
from app.models import Customer, RestroomCleaningRequest, User
from app.cleaning_services.pricing import calculate_cleaning_estimate


class CleaningTypeMarkupParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.prices = None
        self.cleaning_types = []
        self.in_cleaning_type_select = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "select" and attributes.get("id") == "cleaning-type-select":
            self.in_cleaning_type_select = True
            self.prices = json.loads(attributes["data-price-matrix"])
        elif tag == "option" and self.in_cleaning_type_select:
            self.cleaning_types.append(attributes.get("value"))

    def handle_endtag(self, tag):
        if tag == "select" and self.in_cleaning_type_select:
            self.in_cleaning_type_select = False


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
            "restroom_quantity": "1",
            "restroom_size": "small",
            "condition": "normal",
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
            "cleaning_type", "restroom_quantity", "restroom_size", "condition",
            "frequency", "preferred_date", "site_details",
        ):
            self.assertIn(f'name="{field}"', response.get_data(as_text=True))
        self.assertIn("csrf_token", response.get_data(as_text=True))
        page = response.get_data(as_text=True)
        for price in ("$75.00", "$150.00", "$200.00"):
            self.assertIn(price, page)
        self.assertIn("$90.00", page)
        self.assertIn("restroom count, size, condition, and cleaning frequency", page)
        self.assertIn("field.addEventListener(\"change\", updateEstimate)", page)

        for cleaning_type, expected_price in (
            ("standard", Decimal("75.00")),
            ("deep", Decimal("150.00")),
            ("sanitization", Decimal("200.00")),
        ):
            payload = self.request_payload()
            payload["cleaning_type"] = cleaning_type
            payload["restroom_size"] = "small"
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

    def test_quantity_size_rates_and_heavy_buildup_review_are_saved_server_side(self):
        response = self.client.post(
            "/cleaning-services/request",
            data={
                **self.request_payload(),
                "cleaning_type": "standard",
                "restroom_quantity": "3",
                "restroom_size": "medium",
                "condition": "heavy",
                "estimated_starting_price": "1.00",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Cleaning Request Received", response.get_data(as_text=True))
        with self.app.app_context():
            saved = RestroomCleaningRequest.query.one()
            self.assertEqual(saved.restroom_quantity, 3)
            self.assertEqual(saved.restroom_size, "medium")
            self.assertEqual(saved.condition, "heavy")
            self.assertTrue(saved.requires_staff_review)
            self.assertEqual(saved.frequency, "weekly")
            self.assertEqual(saved.estimated_starting_price, Decimal("200.00"))
            request_id = saved.id
        self.login("dispatcher")
        self.assertIn(
            "Staff review",
            self.client.get("/cleaning-services/").get_data(as_text=True),
        )
        self.assertIn(
            "Staff review required",
            self.client.get(f"/cleaning-services/{request_id}").get_data(as_text=True),
        )

    def test_frequency_does_not_discount_the_per_visit_estimate(self):
        for frequency in ("one-time", "weekly", "monthly"):
            response = self.client.post(
                "/cleaning-services/request",
                data={
                    **self.request_payload(),
                    "cleaning_type": "standard",
                    "restroom_quantity": "3",
                    "restroom_size": "medium",
                    "frequency": frequency,
                },
                follow_redirects=True,
            )
            self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            requests = RestroomCleaningRequest.query.order_by(
                RestroomCleaningRequest.id
            ).all()
            estimates = [request.estimated_starting_price for request in requests]
        self.assertEqual(
            estimates,
            [Decimal("200.00"), Decimal("200.00"), Decimal("200.00")],
        )

    def test_cleaning_estimate_rates_for_types_and_sizes(self):
        expected = {
            "standard": {"small": "75.00", "medium": "90.00", "large": "110.00"},
            "deep": {"small": "150.00", "medium": "165.00", "large": "185.00"},
            "sanitization": {"small": "200.00", "medium": "215.00", "large": "235.00"},
        }
        for cleaning_type, sizes in expected.items():
            for size, amount in sizes.items():
                with self.subTest(cleaning_type=cleaning_type, size=size):
                    self.assertEqual(
                        calculate_cleaning_estimate(cleaning_type, 1, size),
                        Decimal(amount),
                    )
        self.assertEqual(
            calculate_cleaning_estimate("standard", 3, "medium"),
            Decimal("200.00"),
        )
        self.assertEqual(
            calculate_cleaning_estimate("standard", 2, "small"),
            Decimal("115.00"),
        )
        self.assertEqual(
            calculate_cleaning_estimate("deep", 2, "small"),
            Decimal("225.00"),
        )
        self.assertEqual(
            calculate_cleaning_estimate("sanitization", 2, "small"),
            Decimal("300.00"),
        )
        self.assertEqual(
            calculate_cleaning_estimate("deep", 2, "large"),
            Decimal("295.00"),
        )

    def test_estimate_selector_html_has_escaped_price_map_and_all_options(self):
        response = self.client.get("/cleaning-services/request")
        self.assertEqual(response.status_code, 200)
        markup = CleaningTypeMarkupParser()
        markup.feed(response.get_data(as_text=True))
        self.assertEqual(
            markup.prices,
            {
                "standard": {
                    "first_restroom": "$75.00",
                    "additional_restroom": "$40.00",
                    "size_adjustments": {
                        "small": "$0.00", "medium": "$15.00", "large": "$35.00",
                    },
                },
                "deep": {
                    "first_restroom": "$150.00",
                    "additional_restroom": "$75.00",
                    "size_adjustments": {
                        "small": "$0.00", "medium": "$15.00", "large": "$35.00",
                    },
                },
                "sanitization": {
                    "first_restroom": "$200.00",
                    "additional_restroom": "$100.00",
                    "size_adjustments": {
                        "small": "$0.00", "medium": "$15.00", "large": "$35.00",
                    },
                },
            },
        )
        self.assertEqual(
            markup.cleaning_types,
            ["standard", "deep", "sanitization"],
        )

    @unittest.skipUnless(
        shutil.which("node"),
        "Node.js is required to execute the selector JavaScript",
    )
    def test_estimate_selector_updates_display_for_each_cleaning_type(self):
        response = self.client.get("/cleaning-services/request")
        page = response.get_data(as_text=True)
        markup = CleaningTypeMarkupParser()
        markup.feed(page)
        script = page.split("<script>", 1)[1].split("</script>", 1)[0]

        harness = """
            const vm = require("node:vm");
            const priceMatrix = %s;
            const listeners = new Map();
            function field(value) {
                const element = {
                    value,
                    addEventListener: (name, callback) => listeners.set(element, callback)
                };
                return element;
            };
            const cleaningType = field("standard");
            cleaningType.dataset = {priceMatrix: JSON.stringify(priceMatrix)};
            const quantity = field("3");
            const size = field("medium");
            const condition = field("normal");
            const fields = {
                "cleaning-type-select": cleaningType,
                "restroom-quantity": quantity,
                "restroom-size": size,
                "restroom-condition": condition
            };
            const amount = {textContent: ""};
            const review = {hidden: true};
            const document = {
                getElementById: (id) => fields[id]
                    || (id === "cleaning-estimate-amount" ? amount
                    : id === "heavy-buildup-review" ? review : null)
            };
            vm.runInNewContext(%s, {document});
            const cases = [
                ["standard", "3", "medium", "normal", "$200.00"],
                ["deep", "2", "large", "normal", "$295.00"],
                ["sanitization", "1", "small", "normal", "$200.00"],
                ["sanitization", "2", "small", "heavy", "$300.00"]
            ];
            for (const [type, count, sizeValue, conditionValue, expected] of cases) {
                cleaningType.value = type;
                quantity.value = count;
                size.value = sizeValue;
                condition.value = conditionValue;
                for (const element of [cleaningType, quantity, size, condition]) {
                    listeners.get(element)();
                }
                if (amount.textContent !== expected) {
                    throw new Error(`${type}/${count}/${sizeValue}: expected ${expected}, got ${amount.textContent}`);
                }
                if (review.hidden !== (conditionValue !== "heavy")) {
                    throw new Error(`Unexpected review notice state for ${conditionValue}`);
                }
            }
        """ % (json.dumps(markup.prices), json.dumps(script))
        result = subprocess.run(
            ["node", "-e", harness],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_quantity_and_select_values_are_rejected(self):
        for invalid in (
            {"restroom_quantity": "0"},
            {"restroom_quantity": "1.5"},
            {"restroom_size": "x-large"},
            {"condition": "unknown"},
        ):
            payload = self.request_payload()
            payload.update(invalid)
            with self.subTest(invalid=invalid):
                response = self.client.post("/cleaning-services/request", data=payload)
                self.assertEqual(response.status_code, 200)
                with self.app.app_context():
                    self.assertEqual(RestroomCleaningRequest.query.count(), 0)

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
