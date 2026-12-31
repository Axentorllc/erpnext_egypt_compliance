import frappe
from frappe.tests.utils import FrappeTestCase

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema
from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import get_pos_receipt_item_data


class TestEReceiptLineTotal(FrappeTestCase):
    """ETA's rule: the total of a line is its net amount plus its taxes."""

    def tearDown(self):
        ereceipt_schema.POS_INVOICE_RAW_DATA = {}
        super().tearDown()

    def get_line(self, *rates):
        item = {"item_code": "ETA-RING", "item_name": "Ring", "uom": "Nos", "eta_item_code": "1", "qty": 3}
        item.update({"net_rate": 100, "net_amount": 300, "discount_amount": 0})
        taxes = [{"item_wise_tax_detail": frappe.as_json({"ETA-RING": [rate, 3 * rate]})} for rate in rates]
        ereceipt_schema.POS_INVOICE_RAW_DATA = {
            "items": [frappe._dict(item)],
            "taxes": [frappe._dict(tax) for tax in taxes],
        }
        return get_pos_receipt_item_data()[0]

    def test_total_uses_the_tax_rate_of_the_line(self):
        for rate, total in ((0, 300), (2.5, 307.5), (5, 315), (14, 342)):
            line = self.get_line(rate)
            self.assertEqual(line.total, total)
            self.assertEqual(line.total, line.netSale + sum(tax.amount for tax in line.taxableItems))

    def test_total_without_taxes(self):
        self.assertEqual(self.get_line().total, 300)
