from unittest.mock import patch

import frappe
import orjson
from frappe import _
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import (
    ReceiptBuyer,
    ReceiptSeller,
    fetch_ereceipt_status,
    submit_ereceipt,
)

BUILD = "erpnext_egypt_compliance.erpnext_eta.ereceipt_schema.build_erceipt_json"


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
        with patch(BUILD, side_effect=ValueError("the reason")):
            self.assertIn("the reason", self.get_messages(submit_ereceipt, self.invoice, None, "POS Invoice"))

    def test_fetch_status(self):
        # the invoice has no POS Profile, so there is no connector
        self.assertIn("ETA POS Connector", self.get_messages(fetch_ereceipt_status, self.invoice))

    def test_a_reason_is_shown_once(self):
        with patch(BUILD, side_effect=lambda *args: frappe.throw(_("the reason"), title=_("The Title"))):
            messages = self.get_messages(submit_ereceipt, self.invoice, None, "POS Invoice")
        self.assertEqual(messages.count("the reason"), 1)
        self.assertIn("The Title", messages)

    def test_a_missing_record_is_shown_once_and_is_not_a_404(self):
        with self.assertRaises(frappe.ValidationError) as error:
            fetch_ereceipt_status(self.invoice)
        self.assertNotIsInstance(error.exception, frappe.DoesNotExistError)
        self.assertEqual(self.get_messages(fetch_ereceipt_status, self.invoice).count("not found"), 1)

    def test_an_empty_field_has_a_clear_name(self):
        for model, field, name in ((ReceiptSeller, "rin", "Company ETA Tax ID"), (ReceiptBuyer, "id", "Customer Tax ID")):
            with patch(BUILD, side_effect=lambda *args, model=model, field=field: model(**{field: None})):
                messages = self.get_messages(submit_ereceipt, self.invoice, None, "POS Invoice")
            self.assertIn(f"Required field '{name}' is missing", messages)
            self.assertNotIn("validation error", messages)
