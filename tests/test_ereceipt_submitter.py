import frappe

import erpnext_egypt_compliance.erpnext_eta.ereceipt_submitter as ereceipt_submitter
from erpnext_egypt_compliance.erpnext_eta.doctype.eta_log.eta_log import ETALog

ETA_RESPONSE = frappe._dict(
	submissionId="SUB-1",
	status_code=202,
	acceptedDocuments=[{"uuid": "U1", "longId": "L1", "hashKey": "H1", "receiptNumber": "RCPT-1"}],
	rejectedDocuments=[{"uuid": "U2", "receiptNumber": "RCPT-2", "error": {}}],
)


def test_submitter_hands_response_to_eta_log(monkeypatch):
	calls = []

	class FakeLog:
		def _process_response(self, eta_response):
			calls.append(eta_response)
			return eta_response

	monkeypatch.setattr(ereceipt_submitter, "create_eta_log", lambda **kwargs: FakeLog())
	submitter = ereceipt_submitter.EReceiptSubmitter(frappe._dict(pos_profile="POS-1"))
	ereceipts = {"receipts": [{"header": {"receiptNumber": "RCPT-1"}}, {"header": {"receiptNumber": "RCPT-2"}}]}

	assert submitter._process_response(ETA_RESPONSE, ereceipts, "POS Invoice") is ETA_RESPONSE
	assert calls == [ETA_RESPONSE]


class FakeETALog:
	def __init__(self, from_doctype):
		self.from_doctype = from_doctype
		self.documents = [frappe._dict(reference_document="RCPT-1"), frappe._dict(reference_document="RCPT-2")]
		self.updates = []

	def get(self, key, default=None):
		return getattr(self, key, default)

	def update_eta_fields(self, doc, docname, eta_response, submission_id, eta_status=None):
		self.updates.append((docname, eta_status))


def _process(from_doctype):
	log = FakeETALog(from_doctype)
	ETALog.process_documents(log, ETA_RESPONSE)
	return log.updates, log.documents


def test_receipts_update_pos_invoice():
	updates, rows = _process("POS Invoice")
	assert updates == [("RCPT-1", "Submitted"), ("RCPT-2", None)]
	assert rows[0].uuid == "U1" and rows[0].accepted is True
	assert rows[1].uuid == "U2" and rows[1].accepted is False


def test_receipts_from_sales_invoice_are_not_skipped():
	updates, _ = _process("Sales Invoice")
	assert updates == [("RCPT-1", "Submitted"), ("RCPT-2", None)]
