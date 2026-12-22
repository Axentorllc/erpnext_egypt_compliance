# Copyright (c) 2026, Axentor, LLC and contributors
# For license information, please see license.txt

import frappe
from frappe.permissions import add_user_permission
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta.utils import create_eta_log
from erpnext_egypt_compliance.patches.set_company_on_eta_logs import execute

OURS, OTHER = "ETA Log Ours", "ETA Log Other"
USER = "eta-log-company@example.com"


class TestETALogCompany(IntegrationTestCase):
	def setUp(self):
		for company in (OURS, OTHER):
			doc = frappe.new_doc("Company")
			doc.update({"name": company, "company_name": company, "abbr": company[-3:], "default_currency": "EGP"})
			doc.db_insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_cache(user="Administrator")  # a test may have set a default company

	def make_invoice(self, company=OURS):
		doc = frappe.new_doc("Sales Invoice")
		doc.update({"name": frappe.generate_hash(length=10), "company": company, "docstatus": 1})
		doc.db_insert()
		return doc.name

	def submit(self, *invoices, accepted=()):
		log = create_eta_log(
			from_doctype="Sales Invoice",
			documents=[{"reference_doctype": "Sales Invoice", "reference_document": name} for name in invoices],
		)
		log._process_response(
			{
				"submissionId": "SUB",
				"acceptedDocuments": [{"internalId": name, "uuid": name} for name in accepted],
				"rejectedDocuments": [{"internalId": name, "error": {}} for name in invoices if name not in accepted],
			}
		)
		return log.name

	def resolved(self, log):
		return frappe.db.get_value("ETA Log", log, "resolved")

	def test_a_failure_is_resolved_only_when_all_its_documents_are_accepted(self):
		first, second = self.make_invoice(), self.make_invoice()
		failed = self.submit(first, second)

		self.submit(first, accepted=[first])
		self.assertFalse(self.resolved(failed))

		self.submit(second)
		self.assertFalse(self.resolved(failed))

		self.submit(second, accepted=[second])
		self.assertTrue(self.resolved(failed))

	def test_a_user_limited_to_one_company_sees_only_its_logs(self):
		ours, other = self.submit(self.make_invoice(OURS)), self.submit(self.make_invoice(OTHER))
		user = frappe.new_doc("User")
		user.update({"email": USER, "first_name": "ETA", "send_welcome_email": 0})
		user.append("roles", {"role": "ETA Manager"})
		user.insert(ignore_permissions=True)
		add_user_permission("Company", OURS, USER, ignore_permissions=True)

		with self.set_user(USER):
			names = frappe.get_list("ETA Log", pluck="name")
			self.assertFalse(frappe.has_permission("ETA Log", "read", other))
		self.assertIn(ours, names)
		self.assertNotIn(other, names)

	def test_the_company_comes_from_the_invoice_not_from_the_default_company(self):
		frappe.defaults.set_user_default("company", OTHER)
		self.assertEqual(frappe.new_doc("ETA Log").company, OTHER)
		self.assertEqual(frappe.db.get_value("ETA Log", self.submit(self.make_invoice(OURS)), "company"), OURS)

	def test_patch_fills_the_company_of_old_logs(self):
		log = self.submit(self.make_invoice())
		frappe.db.set_value("ETA Log", log, "company", None)
		execute()
		self.assertEqual(frappe.db.get_value("ETA Log", log, "company"), OURS)
