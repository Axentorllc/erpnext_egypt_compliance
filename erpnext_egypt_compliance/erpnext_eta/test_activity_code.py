import frappe
from frappe.tests.utils import FrappeTestCase as BASE


class TestActivityCode(BASE):
    """The ETA activity code is required only for Egyptian companies, so other companies can be created."""

    def tearDown(self):
        frappe.db.rollback()

    def test_company_outside_egypt_saves_without_activity_code(self):
        # Jordan has no ERPNext regional setup, so the insert adds no custom fields and rolls back cleanly
        company = frappe.get_doc(
            {
                "doctype": "Company",
                "company_name": "_Test ETA Company Jordan",
                "abbr": "_TETJ",
                "country": "Jordan",
                "default_currency": "USD",
                "create_chart_of_accounts_based_on": "Standard Template",
                "chart_of_accounts": "Standard",
            }
        ).insert()

        self.assertFalse(company.eta_default_activity_code)
