"""Keep ERPNext and ETA in step: a document that is live at ETA cannot be cancelled only in ERPNext."""

import frappe
from frappe import _

LIVE_AT_ETA = ("Submitted", "Valid")
STATUS_FIELD = {"Sales Invoice": "eta_status", "POS Invoice": "custom_eta_status"}
UUID_FIELD = {"Sales Invoice": "eta_uuid", "POS Invoice": "custom_eta_uuid"}

# What ETA returned for one document, plus its signature. eta_exchange_rate is user input, so it stays.
ETA_RESULT_FIELDS = {
	"Sales Invoice": (
		"eta_status",
		"eta_cancellation_reason",
		"eta_submission_id",
		"eta_uuid",
		"eta_hash_key",
		"eta_long_key",
		"eta_signature",
	),
	"POS Invoice": (
		"custom_eta_status",
		"custom_eta_submission_id",
		"custom_eta_uuid",
		"custom_eta_long_id",
		"custom_eta_hash_key",
	),
}


def block_cancel_if_live_at_eta(doc, method=None):
	status = doc.get(STATUS_FIELD[doc.doctype])
	if status not in LIVE_AT_ETA:
		return

	if is_ereceipt(doc) and doc.get("is_return"):
		message = _(
			"The return receipt for {0} is {1} at ETA, so it cannot be cancelled here. "
			"A return cannot be returned, so ask your accountant how to correct it."
		)
	elif is_ereceipt(doc):
		message = _("The e-receipt for {0} is {1} at ETA, so it cannot be cancelled here. Create a return against it instead.")
	else:
		message = _(
			"{0} is {1} at ETA, so it cannot be cancelled only in ERPNext."
			"<br><br>1. Use ETA > Fetch ETA Status to get the latest status."
			"<br>2. If it is still live, use ETA > Cancel ETA Invoice, then cancel it here."
			"<br>3. If ETA no longer accepts the cancellation, keep it and issue a credit note."
		)
	frappe.throw(message.format(frappe.bold(doc.name), frappe.bold(_(status))), title=_("Live at ETA"))


def is_ereceipt(doc):
	# same rule as pre_validation.validate_eta_before_submit
	return doc.doctype == "POS Invoice" or bool(
		doc.get("pos_profile") and frappe.db.get_value("Company", doc.company, "custom_enable_ereceipt")
	)


def clear_eta_result_on_amend(doc, method=None):
	"""Amend copies no_copy fields too, so a new invoice would look like it was already sent to ETA."""
	if doc.get("amended_from"):
		doc.update({field: None for field in ETA_RESULT_FIELDS[doc.doctype]})
		doc.set(STATUS_FIELD[doc.doctype], "")  # as on a new invoice: the status report looks for "", not NULL
