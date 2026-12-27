"""Tests for the tax and the total of an e-receipt line, against ETA's calculation rules:
https://sdk.invoicing.eta.gov.eg/main-calculations/
"""

import json

import frappe
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema
from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import _get_item_metrics, get_pos_receipt_tax_totals


class TestEReceiptTax(IntegrationTestCase):
    def tearDown(self):
        ereceipt_schema.POS_INVOICE_RAW_DATA = {}
        super().tearDown()

    def build_lines(self, net_amounts, taxes=(), conversion_rate=1):
        """Load an invoice the way set_global_raw_data does, and return its receipt lines.

        Each tax is (type, sub type, [(rate, amount) of each item]), as ERPNext saves them.
        None instead of (rate, amount): the Item Tax Template marks the tax as not applicable to the item.
        """
        invoice = frappe.new_doc("Sales Invoice")
        invoice.conversion_rate = conversion_rate
        for i, net in enumerate(net_amounts):
            invoice.append("items", {"name": f"item-{i}", "qty": 1, "net_rate": net, "net_amount": net, "discount_amount": 0})
        for t, (tax_type, sub_type, details) in enumerate(taxes):
            invoice.append("taxes", {"name": f"tax-{t}", "eta_tax_type": tax_type, "eta_tax_sub_type": sub_type})
            for i, detail in enumerate(details):
                if detail is None:
                    continue
                rate, amount = detail
                row = {"item_row": f"item-{i}", "tax_row": f"tax-{t}", "rate": rate, "amount": amount}
                invoice.append("item_wise_tax_details", row)

        ereceipt_schema.POS_INVOICE_RAW_DATA = invoice.as_dict()
        return [_get_item_metrics(item) for item in ereceipt_schema.POS_INVOICE_RAW_DATA["items"]]

    def get_taxes(self, line):
        return [(tax.taxType, tax.subType, tax.rate, tax.amount) for tax in line["taxable_items"]]

    def test_no_taxes_adds_nothing_to_the_total(self):
        line = self.build_lines([300])[0]

        self.assertEqual(line["item_total"], 300)
        self.assertEqual(line["taxable_items"], [])

    def test_exempt_row_keeps_its_sub_type_and_adds_nothing(self):
        line = self.build_lines([300], [("T1", "V003", [(0, 0)])])[0]

        self.assertEqual(line["item_total"], 300)
        self.assertEqual(self.get_taxes(line), [("T1", "V003", 0, 0)])

    def test_each_line_uses_its_own_rate(self):
        standard, reduced = self.build_lines([100, 200], [("T1", "V009", [(14, 14), (5, 10)])])

        self.assertEqual((standard["item_total"], reduced["item_total"]), (114, 210))
        totals = get_pos_receipt_tax_totals(standard["taxable_items"] + reduced["taxable_items"])
        self.assertEqual([(t.taxType, t.amount) for t in totals], [("T1", 24)])

    def test_item_tax_template_with_a_zero_rate(self):
        taxed, zero_rated = self.build_lines([300, 100], [("T1", "V009", [(14, 42), (0, 0)])])

        self.assertEqual((taxed["item_total"], zero_rated["item_total"]), (342, 100))
        self.assertEqual(self.get_taxes(zero_rated), [("T1", "V009", 0, 0)])

    def test_item_tax_template_picks_the_tax_row_of_each_line(self):
        taxes = [("T1", "V009", [(14, 42), None]), ("T1", "V003", [None, (0, 0)])]
        taxed, exempt = self.build_lines([300, 100], taxes)

        self.assertEqual((taxed["item_total"], exempt["item_total"]), (342, 100))
        self.assertEqual(self.get_taxes(taxed), [("T1", "V009", 14, 42)])
        self.assertEqual(self.get_taxes(exempt), [("T1", "V003", 0, 0)])

    def test_vat_on_top_of_table_tax(self):
        # ETA charges T1 on the net amount plus T2: 14% of 105
        line = self.build_lines([100], [("T2", "Tbl01", [(5, 5)]), ("T1", "V009", [(14, 14.7)])])[0]

        self.assertEqual(line["item_total"], 119.7)
        self.assertEqual(self.get_taxes(line), [("T2", "Tbl01", 5, 5), ("T1", "V009", 14, 14.7)])

    def test_withholding_tax_is_subtracted(self):
        line = self.build_lines([100], [("T1", "V009", [(14, 14)]), ("T4", "W010", [(-5, -5)])])[0]

        self.assertEqual(line["item_total"], 109)
        self.assertEqual(self.get_taxes(line), [("T1", "V009", 14, 14), ("T4", "W010", 5, 5)])

    def test_zero_withholding_tax_has_no_minus_sign(self):
        tax = self.build_lines([100], [("T4", "W010", [(0, 0)])])[0]["taxable_items"][0]

        # as text, because the receipt UUID is made from the text and -0.0 equals 0.0 as a number
        self.assertEqual((str(tax.rate), str(tax.amount)), ("0.0", "0.0"))

    def test_tax_is_in_the_currency_of_the_invoice(self):
        # ERPNext saves the amount in the company currency
        line = self.build_lines([10], [("T1", "V009", [(14, 70)])], conversion_rate=50)[0]

        self.assertEqual(line["item_total"], 11.4)
        self.assertEqual(self.get_taxes(line), [("T1", "V009", 14, 1.4)])

    def test_invoice_saved_before_v16(self):
        self.build_lines([100])
        invoice = ereceipt_schema.POS_INVOICE_RAW_DATA
        invoice["items"][0]["item_code"] = "ITEM"
        detail = json.dumps({"ITEM": [14, 14]})
        invoice["taxes"] = [
            frappe._dict(name="tax-0", eta_tax_type="T1", eta_tax_sub_type="V009", item_wise_tax_detail=detail)
        ]
        line = _get_item_metrics(invoice["items"][0])

        self.assertEqual(line["item_total"], 114)
        self.assertEqual(self.get_taxes(line), [("T1", "V009", 14, 14)])
