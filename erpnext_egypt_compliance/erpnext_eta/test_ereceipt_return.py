"""Tests for return receipts, against ETA's structure:
https://sdk.invoicing.eta.gov.eg/documents/return-receipt-v1-2/
"""

import frappe
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema
from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import (
    get_pos_ereceipt_header,
    get_pos_receipt_item_data,
    get_sale_receipt_uuid,
    set_global_raw_data,
    validate_and_generate_uuid,
)
from erpnext_egypt_compliance.erpnext_eta.pre_validation import _validate_ereceipt_before_submit

SALE_UUID = "a" * 64


class TestEReceiptReturn(IntegrationTestCase):
    def tearDown(self):
        ereceipt_schema.POS_INVOICE_RAW_DATA = {}
        super().tearDown()

    def make_invoice(self, doctype="Sales Invoice", qty=2, tax_rate=None, **values):
        """Save an invoice of 100 per unit the way ERPNext does: a return has a negative quantity and amounts."""
        # the receipt needs saved rows to read, not a valid invoice: db_insert skips validation
        invoice = frappe.new_doc(doctype)
        invoice.name = f"ETA-TEST-{frappe.generate_hash(length=10)}"
        invoice.update({"posting_date": "2026-12-27", "posting_time": "14:40:00", "currency": "EGP"})
        invoice.update({"company": self.get_company(), "conversion_rate": 1, "grand_total": qty * 100, **values})
        item = {"item_code": "ETA-RING", "item_name": "Ring", "uom": "Nos", "qty": qty}
        invoice.append("items", {**item, "net_rate": 100, "net_amount": qty * 100, "discount_amount": 0})
        if tax_rate is not None:
            tax = {"name": f"{invoice.name}-tax", "eta_tax_type": "T1", "eta_tax_sub_type": "V009"}
            invoice.append("taxes", tax)
            invoice.items[0].name = f"{invoice.name}-item"
            detail = {"item_row": invoice.items[0].name, "tax_row": tax["name"], "rate": tax_rate}
            invoice.append("item_wise_tax_details", {**detail, "amount": qty * tax_rate})
        invoice.db_insert()
        for row in invoice.get_all_children():
            row.parent = invoice.name
            row.db_insert()
        return invoice.name

    def get_company(self):
        return frappe.db.get_value("Company", {}) or self.make_company()

    def make_company(self):
        company = frappe.new_doc("Company")
        company.name = company.company_name = "ETA Test Company"
        company.db_insert()
        return company.name

    def make_sale(self, doctype="Sales Invoice", status="Valid"):
        prefix = "eta" if doctype == "Sales Invoice" else "custom_eta"
        return self.make_invoice(doctype, **{f"{prefix}_status": status, f"{prefix}_uuid": SALE_UUID})

    def get_header(self, docname, doctype="Sales Invoice"):
        set_global_raw_data(docname, doctype)
        return get_pos_ereceipt_header()

    def test_return_refers_to_the_sale_receipt(self):
        for doctype in ("Sales Invoice", "POS Invoice"):
            for status in ("Submitted", "Valid"):
                sale = self.make_sale(doctype, status)
                docname = self.make_invoice(doctype, qty=-1, is_return=1, return_against=sale)
                self.assertEqual(self.get_header(docname, doctype).model_dump()["referenceUUID"], SALE_UUID)

    def test_sale_has_no_reference(self):
        header = self.get_header(self.make_invoice())

        self.assertNotIn("referenceUUID", header.model_dump())
        self.assertNotIn("referenceUUID", header.model_dump_json())

    def test_reference_is_part_of_the_receipt_uuid(self):
        header = self.get_header(self.make_invoice(qty=-1, is_return=1, return_against=self.make_sale()))
        uuid = validate_and_generate_uuid({"header": header.model_dump()})
        header.referenceUUID = "b" * 64

        self.assertNotEqual(uuid, validate_and_generate_uuid({"header": header.model_dump()}))

    def test_return_amounts_are_above_zero(self):
        for doctype in ("Sales Invoice", "POS Invoice"):
            sale = self.make_sale(doctype)
            set_global_raw_data(self.make_invoice(doctype, qty=-2, is_return=1, return_against=sale), doctype)
            line = get_pos_receipt_item_data()[0]

            self.assertEqual((line.quantity, line.unitPrice, line.totalSale, line.netSale), (2, 100, 200, 200))
            self.assertGreater(line.total, 0)
            self.assertEqual(ereceipt_schema.POS_INVOICE_RAW_DATA["grand_total"], 200)

    def test_return_tax_is_above_zero(self):
        for rate, amount in ((14, "28.0"), (0, "0.0")):
            sale = self.make_sale()
            docname = self.make_invoice(qty=-2, tax_rate=rate, is_return=1, return_against=sale)
            set_global_raw_data(docname, "Sales Invoice")
            tax = get_pos_receipt_item_data()[0].taxableItems[0]

            # as text, because the receipt UUID is made from the text and -0.0 equals 0.0 as a number
            self.assertEqual(str(tax.amount), amount)

    def test_return_waits_for_the_sale_receipt(self):
        # ETA gives a rejected receipt a UUID too, but it cannot take a return against it
        for status in ("", "Invalid"):
            sale = self.make_sale(status=status)
            self.assertIsNone(get_sale_receipt_uuid("Sales Invoice", sale))
            docname = self.make_invoice(qty=-1, is_return=1, return_against=sale)
            with self.assertRaisesRegex(frappe.ValidationError, sale):
                self.get_header(docname)
            # the return can still be booked in ERPNext
            _validate_ereceipt_before_submit(frappe.get_doc("Sales Invoice", docname))

    def test_return_of_a_sale_that_does_not_exist(self):
        docname = self.make_invoice(qty=-1, is_return=1, return_against="ETA-TEST-MISSING")
        with self.assertRaisesRegex(frappe.ValidationError, "ETA-TEST-MISSING"):
            self.get_header(docname)

    def test_return_without_a_sale(self):
        with self.assertRaisesRegex(frappe.ValidationError, "Return Against"):
            self.get_header(self.make_invoice(qty=-1, is_return=1))
