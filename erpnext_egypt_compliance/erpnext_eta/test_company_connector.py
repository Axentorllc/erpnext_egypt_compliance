"""Each company uses its own ETA Connector. Real records, no mocks, and no call to ETA."""

from datetime import datetime

import frappe
from frappe.utils import nowdate

try:
	from frappe.tests import IntegrationTestCase  # Frappe 16
except ImportError:  # Frappe 15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import main, utils
from erpnext_egypt_compliance.erpnext_eta.pre_validation import validate_eta_before_submit
from erpnext_egypt_compliance.erpnext_eta.report.eta_sales_invoices_status import eta_sales_invoices_status

ACCOUNTANT = "eta-accountant@example.com"
# the first company has no connector: it used to stop the hourly run for the others
NO_ETA, FIRST, SECOND = "_Test ETA 0 No Connector", "_Test ETA 1", "_Test ETA 2"


class TestCompanyConnector(IntegrationTestCase):
	def setUp(self):
		for company in (NO_ETA, FIRST, SECOND):
			# the jobs only read the company name: db_insert skips the chart of accounts
			doc = frappe.new_doc("Company")
			doc.update({"name": company, "company_name": company, "abbr": company[-3:]})
			doc.db_insert()
		self.connectors = {company: self.make_connector(company) for company in (FIRST, SECOND)}
		self.invoices = {company: self.make_invoice(company) for company in (NO_ETA, FIRST, SECOND)}
		if not frappe.db.exists("User", ACCOUNTANT):
			user = {"doctype": "User", "email": ACCOUNTANT, "first_name": "Accountant", "send_welcome_email": 0}
			frappe.get_doc(user).insert().add_roles("Accounts User")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def make_connector(self, company):
		doc = frappe.get_doc(
			{
				"doctype": "ETA Connector",
				"company": company,
				"environment": "Pre-Production",
				"client_id": "test",
				"client_secret": "test",
				"is_default": 1,
				"submission_mode": "Batch",
			}
		)
		return doc.insert(ignore_links=True).name

	def make_invoice(self, company):
		# the jobs need a signed, submitted row, not a valid invoice: db_insert skips validation
		doc = frappe.new_doc("Sales Invoice")
		doc.update({"company": company, "posting_date": nowdate(), "posting_time": "00:05:00"})
		doc.update({"docstatus": 1, "eta_signature": "c2ln"})
		doc.name = f"ETA-TEST-{company}"
		doc.db_insert()
		return doc.name

	def test_each_company_sends_only_its_own_invoices(self):
		for company in (FIRST, SECOND):
			self.assertEqual(main.get_invoices_to_submit(company, 10), [self.invoices[company]])

	def test_each_company_refreshes_only_its_own_invoices(self):
		for invoice in self.invoices.values():
			frappe.db.set_value("Sales Invoice", invoice, "eta_status", "Submitted")
		for company in (FIRST, SECOND):
			self.assertEqual(utils.get_invoices_awaiting_eta(company), [self.invoices[company]])

	def test_a_failing_company_does_not_stop_the_next_one(self):
		# Error Log rows survive a rollback, so clear this test's rows before and after
		log = {"method": ["like", "ETA auto submission failed for _Test ETA%"]}
		frappe.db.delete("Error Log", log)
		self.addCleanup(frappe.db.delete, "Error Log", log)
		# these companies have no branch, so building the ETA document fails before anything is sent
		for company in (NO_ETA, FIRST, SECOND):
			main.get_batch_invoices(company)
		for company, logged in {NO_ETA: 0, FIRST: 1, SECOND: 1}.items():
			title = f"ETA auto submission failed for {company}"
			self.assertEqual(frappe.db.count("Error Log", {"method": title}), logged, company)

	def test_status_fetch_skips_a_company_without_a_connector(self):
		frappe.db.set_value("Sales Invoice", self.invoices[NO_ETA], "eta_status", "Submitted")
		utils.autofetch_eta_status(NO_ETA)  # without the skip it would look for a connector and fail

	def test_accountant_gets_the_connector_of_the_invoice_company(self):
		self.assertFalse(frappe.has_permission("ETA Connector", "read", user=ACCOUNTANT))
		frappe.set_user(ACCOUNTANT)
		for company, connector in self.connectors.items():
			self.assertEqual(utils.get_company_eta_connector(company).name, connector)

	def test_submit_hook_checks_eta_data_only_with_a_connector(self):
		# a branch address without a street or a building number: ETA would refuse it
		address, branch = frappe.new_doc("Address"), frappe.new_doc("Branch")
		address.name = branch.name = branch.eta_branch_address = "_Test ETA Branch"
		address.db_insert()
		branch.db_insert()
		frappe.db.set_value("Company", FIRST, "eta_default_branch", branch.name)
		frappe.set_user(ACCOUNTANT)
		validate_eta_before_submit(frappe.get_doc("Sales Invoice", self.invoices[NO_ETA]))
		with self.assertRaisesRegex(frappe.ValidationError, "incomplete ETA Master Data"):
			validate_eta_before_submit(frappe.get_doc("Sales Invoice", self.invoices[FIRST]))

	def test_status_report_stays_closed_to_the_accountant(self):
		frappe.set_user(ACCOUNTANT)
		self.assertRaises(frappe.PermissionError, eta_sales_invoices_status.execute, {"company": FIRST})

	def test_accountant_can_save_a_new_token(self):
		frappe.set_user(ACCOUNTANT)
		utils.get_company_eta_connector(FIRST).store_token({"access_token": "new", "expires_in": 3600})
		saved = utils.get_company_eta_connector(FIRST)
		self.assertEqual(saved.get_password("access_token"), "new")
		self.assertGreater(saved.expires_in, datetime.now())  # the connector uses the server clock
