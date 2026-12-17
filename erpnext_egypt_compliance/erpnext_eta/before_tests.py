import frappe
from erpnext.setup.utils import set_defaults_for_tests
from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
from frappe.utils import now_datetime


def before_tests():
	"""Complete the setup wizard on a site without a company, like ERPNext's and HRMS's before_tests.

	The test runner makes records such as _Test Company, which need what the wizard creates
	(warehouse types, fiscal year, defaults). Unlike ERPNext's hook, this does not delete Item Prices,
	so running the tests on a dev site leaves its data alone.
	"""
	if not frappe.db.a_row_exists("Company"):
		year = now_datetime().year
		setup_complete(
			{
				"currency": "USD",
				"full_name": "Test User",
				"company_name": "Wind Power LLC",
				"timezone": "America/New_York",
				"company_abbr": "WP",
				"industry": "Manufacturing",
				"country": "United States",
				"fy_start_date": f"{year}-01-01",
				"fy_end_date": f"{year}-12-31",
				"language": "english",
				"company_tagline": "Testing",
				"email": "test@erpnext.com",
				"password": "test",
				"chart_of_accounts": "Standard",
			}
		)

	set_defaults_for_tests()
	# the test runner reads these records in later transactions
	frappe.db.commit()  # nosemgrep

	# Don't build ERPNext's sample records (_Test Company and friends), as v16 already doesn't.
	# Our always-required ETA fields block them; turn this off once those fields are optional.
	frappe.flags.skip_test_records = True
