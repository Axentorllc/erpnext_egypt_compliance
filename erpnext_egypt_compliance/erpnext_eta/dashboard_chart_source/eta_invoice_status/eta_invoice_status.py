# Copyright (c) 2026, Axentor, LLC and contributors
# For license information, please see license.txt

import frappe
from frappe import _

# Fixed order: the chart's colours are matched by position, so every status is always returned.
STATUSES = ("Valid", "Submitted", "Invalid", "Rejected", "Cancelled")


@frappe.whitelist()
def get(filters: str | dict | None = None, **kwargs):
	company = (frappe.parse_json(filters) or {}).get("company") or frappe.defaults.get_user_default("Company")
	# get_list: only the invoices this user may read. Same rule as the cards: submitted invoices,
	# plus the ones cancelled at ETA that were then cancelled in ERPNext too.
	rows = frappe.get_list(
		"Sales Invoice",
		filters={"company": company, "docstatus": ["!=", 0], "eta_status": ["in", STATUSES]},
		or_filters={"docstatus": 1, "eta_status": "Cancelled"},
		fields=["eta_status", {"COUNT": "*", "as": "invoices"}],
		group_by="eta_status",
		order_by=None,
	)
	if not rows:
		return {"labels": [], "datasets": []}

	counts = {row.eta_status: row.invoices for row in rows}
	return {
		"labels": [_(status) for status in STATUSES],
		"datasets": [{"name": _("Sales Invoice"), "values": [counts.get(status, 0) for status in STATUSES]}],
	}
