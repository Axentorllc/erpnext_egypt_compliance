import frappe
from frappe.utils import create_batch


def execute():
	log, row = frappe.qb.DocType("ETA Log"), frappe.qb.DocType("ETA Log Documents")
	for doctype in ("Sales Invoice", "POS Invoice"):
		source = frappe.qb.DocType(doctype)
		logs = (
			frappe.qb.from_(log)
			.join(row)
			.on(row.parent == log.name)
			.join(source)
			.on(source.name == row.reference_document)
			.select(source.company, log.name)
			.distinct()
			.where((row.reference_doctype == doctype) & (log.company.isnull() | (log.company == "")))
		).run()
		by_company = {}
		for company, name in logs:
			by_company.setdefault(company, []).append(name)
		for company, names in by_company.items():
			# in batches: one update with hundreds of thousands of names can hang the migrate
			for batch in create_batch(names, 10_000):
				frappe.db.set_value("ETA Log", {"name": ["in", batch]}, "company", company, update_modified=False)
