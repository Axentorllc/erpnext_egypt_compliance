import frappe
from frappe.permissions import add_permission
from frappe.tests.utils import FrappeTestCase as BASE

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema, eta_signer, main

NO_ROLE_USER = "eta-no-role@example.com"
READER = "eta-reader@example.com"
READER_ROLE = "ETA Test Reader"
ETA_FIELDS = ["eta_signature", "eta_status"]


def make_user(email, *roles):
    if frappe.db.exists("User", email):
        return
    user = frappe.get_doc({"doctype": "User", "email": email, "first_name": email, "send_welcome_email": 0})
    user.insert()
    user.add_roles(*roles)


class TestMethodPermissions(BASE):
    """The whitelisted ETA methods on a Sales Invoice, with the permission engine of Frappe and no mocks."""

    def setUp(self):
        make_user(NO_ROLE_USER)
        if not frappe.db.exists("Role", READER_ROLE):
            frappe.get_doc({"doctype": "Role", "role_name": READER_ROLE}).insert()
            add_permission("Sales Invoice", READER_ROLE)  # read only
        make_user(READER, READER_ROLE)
        # the permission checks need a Sales Invoice row, not a valid invoice: db_insert skips
        # validation, so the test needs no company, customer or item
        invoice = frappe.new_doc("Sales Invoice")
        invoice.name = "ETA-PERMISSION-TEST"
        invoice.db_insert()
        self.invoice = invoice.name

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()
        frappe.db.rollback()
        frappe.clear_cache(doctype="Sales Invoice")

    def assert_refused(self, *calls):
        for method, *args in calls:
            with self.subTest(method=method.__name__):
                self.assertRaises(frappe.PermissionError, method, *args)

    def assert_invoice_untouched(self):
        values = frappe.db.get_value("Sales Invoice", self.invoice, ETA_FIELDS, as_dict=True)
        self.assertFalse(any(values.values()), values)

    def test_user_without_read_is_refused_by_each_method(self):
        frappe.set_user(NO_ROLE_USER)
        self.assert_refused(
            (main.download_eta_inv_json, self.invoice),
            (main.get_eta_pdf, self.invoice),
            (main.fetch_eta_status, self.invoice),
            (main.check_existing_eta_logs, self.invoice),
            (main.submit_eta_invoice, self.invoice),
            (main.cancel_eta_invoice, self.invoice, "test"),
            (eta_signer.set_invoice_signature, self.invoice, "c2ln"),
            (ereceipt_schema.download_ereceipt_json, self.invoice, "Sales Invoice"),
            (ereceipt_schema.submit_ereceipt, self.invoice, None, "Sales Invoice"),
        )
        # the signer app reads failures from the response body
        self.assertIn("error", eta_signer.get_eta_invoice_for_signer(self.invoice))
        self.assert_invoice_untouched()

    def test_reader_can_read_but_cannot_sign_submit_or_cancel(self):
        frappe.set_user(READER)
        self.assertEqual(main.check_existing_eta_logs(self.invoice), {"has_existing_logs": False})
        self.assert_refused(
            (main.submit_eta_invoice, self.invoice),
            (main.cancel_eta_invoice, self.invoice, "test"),
            (eta_signer.set_invoice_signature, self.invoice, "c2ln"),
            (ereceipt_schema.submit_ereceipt, self.invoice, None, "Sales Invoice"),
        )
        self.assertIn("error", eta_signer.get_eta_invoice_for_signer(self.invoice))
        self.assert_invoice_untouched()

    def test_other_doctypes_are_refused(self):
        for method, *args in (
            (eta_signer.set_invoice_signature, self.invoice, "c2ln", "User"),
            (ereceipt_schema.download_ereceipt_json, "Administrator", "User"),
            (ereceipt_schema.submit_ereceipt, "Administrator", None, "User"),
        ):
            with self.subTest(method=method.__name__):
                self.assertRaises(frappe.ValidationError, method, *args)
