import unittest
from unittest.mock import MagicMock, patch

import frappe

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema, eta_signer, main

# every whitelisted method that takes a document name from the caller,
# with the permission that the method must check first
CALLS = [
    (main.download_eta_inv_json, ("SINV-1",), ("Sales Invoice", "read")),
    (main.get_eta_pdf, ("SINV-1",), ("Sales Invoice", "read")),
    (main.fetch_eta_status, ("SINV-1",), ("Sales Invoice", "read")),
    (main.check_existing_eta_logs, ("SINV-1",), ("Sales Invoice", "read")),
    (main.submit_eta_invoice, ("SINV-1",), ("Sales Invoice", "submit")),
    (main.cancel_eta_invoice, ("SINV-1", "reason"), ("Sales Invoice", "cancel")),
    (eta_signer.get_eta_invoice_for_signer, ("SINV-1",), ("Sales Invoice", "write")),
    (eta_signer.set_invoice_signature, ("SINV-1", "c2ln"), ("Sales Invoice", "write")),
    (ereceipt_schema.download_ereceipt_json, ("POS-1", "POS Invoice"), ("POS Invoice", "read")),
    (ereceipt_schema.submit_ereceipt, ("POS-1", "Profile", "POS Invoice", False), ("POS Invoice", "submit")),
    (ereceipt_schema.fetch_ereceipt_status, ("POS-1", False), ("POS Invoice", "read")),
]


class TestMethodPermissions(unittest.TestCase):
    def setUp(self):
        # anything past the permission check would hit one of these
        self.touched = MagicMock()
        for target, name in (
            (frappe, "get_doc"),
            (frappe, "get_value"),
            (frappe, "set_value"),
            (frappe, "get_list"),
            (frappe.db, "get_value"),
        ):
            self.start_patch(target, name, self.touched)
        self.start_patch(frappe, "log_error", MagicMock())

    def start_patch(self, target, name, new):
        patcher = patch.object(target, name, new)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_method_checks_its_permission_before_anything_else(self):
        for method, args, expected in CALLS:
            asked = []

            def deny(doctype, ptype="read", *args, throw=False, **kwargs):
                asked.append((doctype, ptype))
                if throw:
                    raise frappe.PermissionError
                return False

            with self.subTest(method=method.__name__), patch.object(frappe, "has_permission", deny):
                if method is eta_signer.get_eta_invoice_for_signer:
                    # the signer app reads failures from the response body
                    self.assertIn("error", method(*args))
                else:
                    self.assertRaises(frappe.PermissionError, method, *args)
                self.assertEqual(asked, [expected])
        self.touched.assert_not_called()

    def test_other_doctypes_are_refused(self):
        with patch.object(frappe, "has_permission", return_value=True) as has_permission:
            for method, args in (
                (eta_signer.set_invoice_signature, ("x", "c2ln", "User")),
                (ereceipt_schema.download_ereceipt_json, ("x", "User")),
                (ereceipt_schema.submit_ereceipt, ("x", "Profile", "User")),
            ):
                with self.subTest(method=method.__name__):
                    self.assertRaises(frappe.ValidationError, method, *args)
        has_permission.assert_not_called()
        self.touched.assert_not_called()

    def test_submit_ereceipt_takes_the_connector_from_the_invoice(self):
        self.touched.return_value = "Profile On Invoice"
        with (
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(ereceipt_schema, "build_erceipt_json"),
            patch.object(ereceipt_schema, "EReceiptSubmitter"),
        ):
            ereceipt_schema.submit_ereceipt("POS-1", "Profile From Caller", "POS Invoice")
        self.touched.assert_any_call("ETA POS Connector", "Profile On Invoice")
