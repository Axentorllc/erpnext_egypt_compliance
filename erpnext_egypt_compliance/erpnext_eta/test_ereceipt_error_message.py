from unittest.mock import patch

import frappe
import orjson
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import fetch_ereceipt_status, submit_ereceipt


class TestEReceiptErrorMessage(IntegrationTestCase):
    """When a receipt cannot be sent, the reason must reach the browser."""

    def setUp(self):
        # the methods need a row to read, not a valid invoice: db_insert skips validation
        invoice = frappe.new_doc("POS Invoice")
        invoice.update({"name": f"ETA-TEST-{frappe.generate_hash(length=10)}", "docstatus": 1, "custom_eta_uuid": "U1"})
        invoice.db_insert()
        self.invoice = invoice.name

    def get_messages(self, method, *args):
        frappe.clear_messages()
        self.assertRaises(frappe.ValidationError, method, *args)
        # Frappe does this at the end of each request, and it fails if a message is not text
        return orjson.dumps(frappe.local.message_log).decode()

    def test_submit(self):
        build = "erpnext_egypt_compliance.erpnext_eta.ereceipt_schema.build_erceipt_json"
        with patch(build, side_effect=ValueError("the reason")):
            self.assertIn("the reason", self.get_messages(submit_ereceipt, self.invoice, None, "POS Invoice"))

    def test_fetch_status(self):
        # the invoice has no POS Profile, so there is no connector
        self.assertIn("ETA POS Connector", self.get_messages(fetch_ereceipt_status, self.invoice))
