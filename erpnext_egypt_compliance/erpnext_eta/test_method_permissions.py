import unittest
from unittest.mock import MagicMock, patch

import frappe

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema, eta_signer, main

# every whitelisted method that takes a document name from the caller
CALLS = [
	(main.download_eta_inv_json, ("SINV-1",)),
	(main.get_eta_pdf, ("SINV-1",)),
	(main.fetch_eta_status, ("SINV-1",)),
	(main.submit_eta_invoice, ("SINV-1",)),
	(main.check_existing_eta_logs, ("SINV-1",)),
	(main.cancel_eta_invoice, ("SINV-1", "reason")),
	(eta_signer.get_eta_invoice_for_signer, ("SINV-1",)),
	(eta_signer.set_invoice_signature, ("SINV-1", "c2ln")),
	(ereceipt_schema.download_ereceipt_json, ("POS-1", "POS Invoice")),
	(ereceipt_schema.submit_ereceipt, ("POS-1", "Profile", "POS Invoice", False)),
	(ereceipt_schema.fetch_ereceipt_status, ("POS-1", False)),
]


def deny(*args, throw=False, **kwargs):
	if throw:
		raise frappe.PermissionError
	return False


class TestMethodPermissions(unittest.TestCase):
	def setUp(self):
		# anything past the permission check would hit one of these
		self.touched = MagicMock()
		for target, name in (
			(frappe, "get_doc"),
			(frappe, "get_value"),
			(frappe, "set_value"),
			(frappe, "get_all"),
			(frappe, "get_list"),
			(frappe.db, "get_value"),
		):
			patcher = patch.object(target, name, self.touched)
			patcher.start()
			self.addCleanup(patcher.stop)

	def test_no_permission_stops_before_any_read_write_or_eta_call(self):
		with patch.object(frappe, "has_permission", deny):
			for method, args in CALLS:
				with self.subTest(method=method.__name__):
					self.assertRaises(frappe.PermissionError, method, *args)
		self.touched.assert_not_called()

	def test_signature_only_on_sales_invoice(self):
		with patch.object(frappe, "has_permission", return_value=True):
			self.assertRaises(frappe.ValidationError, eta_signer.set_invoice_signature, "x", "c2ln", "User")
		self.touched.assert_not_called()
