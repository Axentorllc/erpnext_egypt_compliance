import frappe
from frappe.tests import IntegrationTestCase

USER = "eta-log-reader@example.com"


class TestETALogPermissions(IntegrationTestCase):
	def test_reading_a_log_does_not_allow_its_status_actions(self):
		user = frappe.new_doc("User")
		user.update({"email": USER, "first_name": "ETA Reader", "send_welcome_email": 0})
		user.append("roles", {"role": "ETA Manager"})
		user.insert(ignore_permissions=True)
		log = frappe.get_doc({"doctype": "ETA Log", "from_doctype": "Sales Invoice"}).insert()

		with self.set_user(USER):
			self.assertTrue(log.has_permission("read"))
			for method in ("get_submission_status", "update_receipts_status", "update_documents_status"):
				with self.subTest(method), self.assertRaises(frappe.PermissionError):
					getattr(log, method)()
