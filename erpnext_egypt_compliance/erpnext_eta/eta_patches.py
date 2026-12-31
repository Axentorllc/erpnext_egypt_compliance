
import frappe
from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import submit_ereceipt

def submit_bulk_ereceipts(doctype: str, filters: dict):
	# a draft or a cancelled invoice is never sent, so do not list it as processed
	args = frappe._dict(filters, docstatus=1)
	douments = frappe.db.get_all(
		doctype,
		filters=args,
		fields=["name", "pos_profile"]
	)
	for doc in douments:
		print(f"Proccess {doc.name}")
		submit_ereceipt(doc.name, doc.get("pos_profile"), doctype, False)
	print("Done :)")