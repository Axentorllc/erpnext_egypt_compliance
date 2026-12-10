import frappe
from frappe.tests.utils import FrappeTestCase


class TestCompanyActivityCode(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def _company(self):
		company = frappe.get_all("Company", filters={"default_currency": ["is", "set"]}, pluck="name", limit=1)[0]
		frappe.db.set_value("Company", company, "eta_default_activity_code", None)
		return frappe.get_doc("Company", company)

	def test_fields_not_unconditionally_mandatory(self):
		for name in ("Company-eta_default_activity_code", "Sales Taxes and Charges-eta_tax_type",
			"Sales Taxes and Charges-eta_tax_sub_type"):
			self.assertFalse(frappe.db.get_value("Custom Field", name, "reqd"), name)

	def test_company_without_connector_saves(self):
		doc = self._company()
		frappe.db.delete("ETA Connector", {"company": doc.name})
		doc.save()

	def test_company_with_default_connector_requires_code(self):
		doc = self._company()
		real = frappe.db.exists
		def fake(dt, *a, **k):
			return "X" if dt == "ETA Connector" else real(dt, *a, **k)
		frappe.db.exists = fake
		try:
			self.assertRaises(frappe.ValidationError, doc.save)
		finally:
			frappe.db.exists = real
