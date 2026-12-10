import frappe
from frappe import _


def validate_eta_activity_code(doc, method=None):
	"""The activity code is only required for companies that use ETA (have a default ETA Connector)."""
	if doc.get("eta_default_activity_code") or not doc.name:
		return
	if frappe.db.exists("ETA Connector", {"company": doc.name, "is_default": 1}):
		frappe.throw(
			_("ETA Default Activity Code is required because {0} has a default ETA Connector.").format(doc.name),
			title=_("Missing ETA Activity Code"),
		)
