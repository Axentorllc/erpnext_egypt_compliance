from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase as BASE
from frappe.translate import get_translations_from_csv

from erpnext_egypt_compliance.erpnext_eta import utils
from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import submit_ereceipt
from erpnext_egypt_compliance.erpnext_eta.ereceipt_submitter import EReceiptSubmitter
from erpnext_egypt_compliance.erpnext_eta.eta_patches import submit_bulk_ereceipts

CASHIER = "eta-cashier@example.com"  # no System Manager, so no rights on ETA Log


def make_row(doctype, name):
    # the response step needs a row to write to, not a valid invoice: db_insert skips validation
    doc = frappe.new_doc(doctype)
    doc.name = name
    doc.db_insert()
    return name


class TestEReceiptResponse(BASE):
    """What happens after ETA answers an e-receipt submission, with a real ETA Log and no mocks.

    The HTTP call is not made: each test starts from the response ETA sends back.
    """

    def setUp(self):
        if not frappe.db.exists("User", CASHIER):
            frappe.get_doc(
                {"doctype": "User", "email": CASHIER, "first_name": "ETA Cashier", "send_welcome_email": 0}
            ).insert()
        self.submission_id = "SUB-" + frappe.generate_hash(length=10)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()
        frappe.db.rollback()

    def process(self, doctype, response, *receipts):
        ereceipts = {"receipts": [{"header": {"receiptNumber": r}} for r in receipts]}
        frappe.set_user(CASHIER)
        EReceiptSubmitter(frappe._dict(pos_profile=None))._process_response(response, ereceipts, doctype)
        frappe.set_user("Administrator")

    def get_log(self, receipt):
        return frappe.get_doc("ETA Log", frappe.db.get_value("ETA Log Documents", {"reference_document": receipt}, "parent"))

    def test_cashier_receipts_get_the_eta_result(self):
        accepted = make_row("POS Invoice", "ETA-TEST-RCPT-ACCEPTED")
        rejected = make_row("POS Invoice", "ETA-TEST-RCPT-REJECTED")
        response = frappe._dict(
            submissionId=self.submission_id,
            status_code=202,
            acceptedDocuments=[{"uuid": "U1", "longId": "L1", "hashKey": "H1", "receiptNumber": accepted}],
            rejectedDocuments=[{"uuid": "U2", "receiptNumber": rejected, "error": {"message": "Invalid"}}],
        )
        self.process("POS Invoice", response, accepted, rejected)

        fields = ["custom_eta_status", "custom_eta_uuid", "custom_eta_long_id", "custom_eta_hash_key", "custom_eta_submission_id"]
        self.assertEqual(
            frappe.db.get_value("POS Invoice", accepted, fields), ("Submitted", "U1", "L1", "H1", self.submission_id)
        )
        rejected_row = frappe.db.get_value("POS Invoice", rejected, fields, as_dict=True)
        self.assertFalse(rejected_row.custom_eta_status)
        self.assertEqual((rejected_row.custom_eta_uuid, rejected_row.custom_eta_submission_id), ("U2", self.submission_id))

        log = self.get_log(accepted)
        self.assertEqual((log.from_doctype, log.submission_status, log.submission_id), ("POS Invoice", "Partially Succeeded", self.submission_id))
        self.assertEqual({d.reference_document: (d.accepted, d.uuid) for d in log.documents}, {accepted: (1, "U1"), rejected: (0, "U2")})

    def test_receipt_from_a_sales_invoice_is_matched_by_receipt_number(self):
        invoice = make_row("Sales Invoice", "ETA-TEST-RCPT-SINV")
        response = frappe._dict(
            submissionId=self.submission_id,
            status_code=202,
            acceptedDocuments=[{"uuid": "U3", "longId": "L3", "hashKey": "H3", "receiptNumber": invoice}],
            rejectedDocuments=[],
        )
        self.process("Sales Invoice", response, invoice)

        self.assertEqual(
            frappe.db.get_value("Sales Invoice", invoice, ["eta_status", "eta_uuid", "eta_submission_id"]),
            ("Submitted", "U3", self.submission_id),
        )
        self.assertEqual(self.get_log(invoice).submission_status, "Completed")

    def test_error_response_marks_the_log_failed(self):
        receipt = make_row("POS Invoice", "ETA-TEST-RCPT-ERROR")
        self.process("POS Invoice", frappe._dict(status_code=400, error={"message": "Bad structure"}), receipt)

        self.assertEqual(self.get_log(receipt).submission_status, "Failed")
        self.assertFalse(frappe.db.get_value("POS Invoice", receipt, "custom_eta_uuid"))

    def test_only_a_submitted_invoice_is_sent(self):
        for doctype in ("POS Invoice", "Sales Invoice"):
            for docstatus in (0, 2):
                docname = make_row(doctype, f"ETA-TEST-DOCSTATUS-{docstatus}")
                frappe.db.set_value(doctype, docname, "docstatus", docstatus)
                with patch("erpnext_egypt_compliance.erpnext_eta.ereceipt_schema.build_erceipt_json") as build:
                    with self.assertRaisesRegex(frappe.ValidationError, "is not submitted"):
                        submit_ereceipt(docname, None, doctype)
                    submit_ereceipt(docname, None, doctype, raise_throw=False)
                build.assert_not_called()

            submitted = make_row(doctype, "ETA-TEST-DOCSTATUS-1")
            frappe.db.set_value(doctype, submitted, "docstatus", 1)
            with patch("erpnext_egypt_compliance.erpnext_eta.ereceipt_schema.build_erceipt_json") as build:
                submit_ereceipt(submitted, None, doctype, raise_throw=False)
            build.assert_called_once_with(submitted, doctype)

    def test_bulk_sending_reads_only_submitted_invoices(self):
        names = [make_row("POS Invoice", f"ETA-TEST-BULK-{docstatus}") for docstatus in (0, 1, 2)]
        for docstatus, name in enumerate(names):
            frappe.db.set_value("POS Invoice", name, "docstatus", docstatus)
        with patch("erpnext_egypt_compliance.erpnext_eta.eta_patches.submit_ereceipt") as submit:
            submit_bulk_ereceipts("POS Invoice", {"name": ["in", names]})
        self.assertEqual([call.args[0] for call in submit.call_args_list], [names[1]])

    def test_not_submitted_message_has_an_arabic_translation(self):
        arabic = get_translations_from_csv("ar", "erpnext_egypt_compliance")
        for text in ("{0} {1} is not submitted, so its e-receipt cannot be sent to ETA.", "Invoice Not Submitted"):
            self.assertIn(text, arabic)

    def test_update_receipts_status_writes_the_pos_receipt_status(self):
        receipt = make_row("POS Invoice", "ETA-TEST-RCPT-STATUS")
        response = frappe._dict(
            submissionId=self.submission_id,
            status_code=202,
            acceptedDocuments=[{"uuid": "U4", "longId": "L4", "hashKey": "H4", "receiptNumber": receipt}],
            rejectedDocuments=[],
        )
        self.process("POS Invoice", response, receipt)
        log = self.get_log(receipt)

        target = "erpnext_egypt_compliance.erpnext_eta.doctype.eta_log.eta_log.EReceiptSubmitter"
        with patch("frappe.get_doc"), patch(target) as submitter:
            submitter.return_value.get_receipt_status.return_value = {"receipt": {"status": "Valid"}}
            log.update_receipts_status()

        self.assertEqual(frappe.db.get_value("POS Invoice", receipt, "custom_eta_status"), "Valid")

    def test_a_receipt_already_at_eta_is_not_sent_again(self):
        for doctype, field in (("POS Invoice", "custom_eta_status"), ("Sales Invoice", "eta_status")):
            docname = make_row(doctype, f"ETA-TEST-SENT-{field}")
            frappe.db.set_value(doctype, docname, field, "Valid")
            with patch("erpnext_egypt_compliance.erpnext_eta.ereceipt_schema.build_erceipt_json") as build:
                self.assertRaises(frappe.ValidationError, submit_ereceipt, docname, None, doctype)
            build.assert_not_called()

    def test_hourly_status_fetch_skips_sales_invoice_receipts(self):
        receipt = make_row("Sales Invoice", "ETA-TEST-FETCH-RCPT")
        einvoice = make_row("Sales Invoice", "ETA-TEST-FETCH-EINV")
        for docname, pos_profile in ((receipt, "ETA-TEST-POS"), (einvoice, None)):
            frappe.db.set_value("Sales Invoice", docname, "eta_status", "Submitted")
            frappe.get_doc(
                {
                    "doctype": "ETA Log",
                    "from_doctype": "Sales Invoice",
                    "pos_profile": pos_profile,
                    "documents": [{"reference_doctype": "Sales Invoice", "reference_document": docname}],
                }
            ).insert(ignore_links=True)

        with (
            patch.object(utils, "get_company_eta_connector"),
            patch.object(utils, "update_eta_docstatus") as fetch,
            patch.object(frappe.db, "commit"),
        ):
            utils.autofetch_eta_status("any company")

        polled = {call.args[1] for call in fetch.call_args_list}
        self.assertIn(einvoice, polled)
        self.assertNotIn(receipt, polled)
