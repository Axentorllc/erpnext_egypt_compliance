import frappe
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta.dashboard_chart_source.eta_invoice_status.eta_invoice_status import get

COMPANY, OTHER = "ETA Chart Test", "ETA Chart Other"


class TestETAStatusChart(IntegrationTestCase):
	def make_invoice(self, company, status, docstatus=1):
		doc = frappe.new_doc("Sales Invoice")
		doc.update({"company": company, "eta_status": status, "docstatus": docstatus})
		doc.name = frappe.generate_hash(length=10)
		doc.db_insert()

	def test_statuses_keep_their_order_and_leave_out_drafts_and_other_companies(self):
		for status in ("Invalid", "Invalid", "Valid", ""):
			self.make_invoice(COMPANY, status)
		self.make_invoice(COMPANY, "Valid", docstatus=0)
		self.make_invoice(OTHER, "Rejected")
		for status, docstatus in (("Cancelled", 1), ("Cancelled", 2), ("Valid", 2)):
			self.make_invoice(COMPANY, status, docstatus)

		self.assertEqual(get({"company": COMPANY})["datasets"][0]["values"], [1, 0, 2, 0, 2])

	def test_no_invoices_is_an_empty_chart(self):
		self.assertEqual(get({"company": "ETA Chart Nothing"})["labels"], [])
