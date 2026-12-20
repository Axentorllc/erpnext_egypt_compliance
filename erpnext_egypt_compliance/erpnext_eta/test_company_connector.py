"""Each company uses its own ETA Connector. Real records; only the HTTP calls to ETA are faked."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import add_to_date, now_datetime, nowdate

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

	def run_batch(self, submit=None):
		"""Run the hourly submission and return {connector: [invoices sent]}."""
		sent = {}

		def record(invoices, connector, submitted_by):
			sent.setdefault(connector.name, []).extend(i["internalID"] for i in invoices)
			if submit:
				submit(connector)

		with (
			patch.object(frappe, "get_all", wraps=self.only_test_companies(frappe.get_all)),
			patch.object(main, "get_invoice_asjson", lambda docname, as_dict: {"internalID": docname}),
			patch.object(main, "submit_einvoice_background_logger", record),
			patch.object(frappe.db, "commit") as commit,
		):
			main.autosubmit_eta_batch_process()
		self.assertEqual(commit.call_count, 3)  # once per company, so a later error cannot undo it
		return sent

	@staticmethod
	def only_test_companies(get_all):
		def wrapped(doctype, *args, **kwargs):
			if doctype == "Company":
				return [NO_ETA, FIRST, SECOND]
			return get_all(doctype, *args, **kwargs)

		return wrapped

	def test_each_connector_sends_only_its_own_invoices(self):
		self.assertEqual(
			self.run_batch(), {self.connectors[c]: [self.invoices[c]] for c in (FIRST, SECOND)}
		)

	def test_a_failing_company_does_not_stop_the_next_one(self):
		def fail_first(connector):
			if connector.company == FIRST:
				raise Exception("ETA is down")

		self.assertIn(self.connectors[SECOND], self.run_batch(submit=fail_first))
		error = frappe.db.get_value("Error Log", {"method": ["like", f"%{FIRST}%"]}, "error")
		self.assertIn("ETA is down", error)

	def test_status_fetch_uses_the_connector_of_the_invoice_company(self):
		for invoice in self.invoices.values():
			frappe.db.set_value("Sales Invoice", invoice, "eta_status", "Submitted")
		with (
			patch.object(frappe, "get_all", wraps=self.only_test_companies(frappe.get_all)),
			patch.object(utils, "update_eta_docstatus") as fetch,
			patch.object(frappe.db, "commit"),
		):
			utils.autofetch_eta_status_process()
		polled = {(call.args[0].name, call.args[1]) for call in fetch.call_args_list}
		self.assertEqual(polled, {(self.connectors[c], self.invoices[c]) for c in (FIRST, SECOND)})

	def test_accountant_passes_the_submit_hook(self):
		self.assertFalse(frappe.has_permission("ETA Connector", "read", user=ACCOUNTANT))
		frappe.set_user(ACCOUNTANT)
		validate_eta_before_submit(frappe.get_doc("Sales Invoice", self.invoices[NO_ETA]))
		with patch("erpnext_egypt_compliance.erpnext_eta.pre_validation.get_invoice_asjson") as build:
			validate_eta_before_submit(frappe.get_doc("Sales Invoice", self.invoices[FIRST]))
		build.assert_called_once()

	def test_status_report_stays_closed_to_the_accountant(self):
		frappe.set_user(ACCOUNTANT)
		self.assertRaises(frappe.PermissionError, eta_sales_invoices_status.execute, {"company": FIRST})

	def test_accountant_can_refresh_an_expired_token(self):
		name = self.connectors[FIRST]
		frappe.db.set_value("ETA Connector", name, "expires_in", add_to_date(now_datetime(), hours=-1))
		frappe.set_user(ACCOUNTANT)
		connector = utils.get_company_eta_connector(FIRST)
		connector.session = MagicMock()
		connector.session.post.return_value.status_code = 200
		connector.session.post.return_value.json.return_value = {"access_token": "new", "expires_in": 3600}
		with patch.object(frappe.db, "commit"):
			self.assertEqual(connector.get_headers()["Authorization"], "Bearer new")
