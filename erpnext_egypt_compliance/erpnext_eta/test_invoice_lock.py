"""A document that is live at ETA cannot be cancelled only in ERPNext, and an amended one starts clean."""

import frappe
from frappe.translate import get_translations_from_csv

try:
	from frappe.tests import IntegrationTestCase  # Frappe 16
except ImportError:  # Frappe 15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import invoice_lock, main
from erpnext_egypt_compliance.erpnext_eta.invoice_lock import STATUS_FIELD


class TestInvoiceLock(IntegrationTestCase):
	def test_cancel_is_blocked_only_while_live_at_eta(self):
		for doctype, field in STATUS_FIELD.items():
			for status, blocked in {
				"Submitted": True,
				"Valid": True,
				"Invalid": False,
				"Rejected": False,
				"Cancelled": False,
				None: False,
			}.items():
				with self.subTest(doctype=doctype, status=status):
					doc = frappe.new_doc(doctype).update({"name": "ETA-TEST", field: status})
					# the function that hooks.py registers for the event
					for event in ("before_cancel", "on_cancel"):
						if blocked:
							self.assertRaises(frappe.ValidationError, self.run_app_hook, doc, event)
						else:
							self.run_app_hook(doc, event)

	def test_amended_document_drops_the_old_eta_result(self):
		for doctype, fields in invoice_lock.ETA_RESULT_FIELDS.items():
			with self.subTest(doctype=doctype):
				old = {field: "old" for field in fields}
				amended = frappe.new_doc(doctype).update({"amended_from": "ETA-TEST", **old})
				self.run_app_hook(amended, "before_insert")
				self.assertFalse([f for f in fields if amended.get(f)])
				self.assertEqual(amended.get(STATUS_FIELD[doctype]), "")

				not_amended = frappe.new_doc(doctype).update(old)
				self.run_app_hook(not_amended, "before_insert")
				self.assertEqual({f: not_amended.get(f) for f in fields}, old)

	def test_an_invoice_live_at_eta_is_not_sent_again(self):
		invoice = frappe.new_doc("Sales Invoice")
		invoice.update({"name": "ETA-TEST-RESEND", "eta_status": "Valid"})
		invoice.db_insert()
		with self.assertRaisesRegex(frappe.ValidationError, "already Valid at ETA"):
			main.submit_eta_invoice(invoice.name)
		main.autosubmit_eta_live_submission(invoice.name, None)  # returns before it builds the document
		frappe.db.rollback()

	def test_a_sales_invoice_receipt_is_told_to_use_a_return(self):
		company = frappe.new_doc("Company")
		company.update({"name": "_Test ETA Receipts", "company_name": "_Test ETA Receipts", "abbr": "_TER"})
		company.custom_enable_ereceipt = 1
		company.db_insert()
		receipt = frappe.new_doc("Sales Invoice")
		receipt.update({"name": "ETA-TEST", "company": company.name, "pos_profile": "POS", "eta_status": "Valid"})
		with self.assertRaisesRegex(frappe.ValidationError, "Create a return"):
			invoice_lock.block_cancel_if_live_at_eta(receipt)
		frappe.db.rollback()

	def test_every_eta_result_field_exists(self):
		for doctype, fields in invoice_lock.ETA_RESULT_FIELDS.items():
			self.assertFalse([f for f in fields if not frappe.get_meta(doctype).has_field(f)])

	def test_messages_have_an_arabic_translation(self):
		arabic = get_translations_from_csv("ar", "erpnext_egypt_compliance")
		self.assertIn("{0} is already {1} at ETA", arabic)
		for doctype, field in STATUS_FIELD.items():
			doc = frappe.new_doc(doctype).update({"name": "ETA-TEST", field: "Valid"})
			with self.assertRaises(frappe.ValidationError) as blocked:
				invoice_lock.block_cancel_if_live_at_eta(doc)
			sources = [s.format(frappe.bold("ETA-TEST"), frappe.bold("Valid")) for s in arabic]
			self.assertIn(str(blocked.exception), sources)

	@staticmethod
	def run_app_hook(doc, event):
		hooks = frappe.get_hooks("doc_events", app_name="erpnext_egypt_compliance")
		method = hooks[doc.doctype][event]
		frappe.get_attr(method[0] if isinstance(method, list) else method)(doc, event)
