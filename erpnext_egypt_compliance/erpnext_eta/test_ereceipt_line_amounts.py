"""Tests for the amounts of an e-receipt line, against ETA's calculation rules 11 and 13:
https://sdk.invoicing.eta.gov.eg/main-calculations/
"""

import frappe
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema
from erpnext_egypt_compliance.erpnext_eta.ereceipt_schema import _get_item_metrics


class TestEReceiptLineAmounts(IntegrationTestCase):
    def setUp(self):
        ereceipt_schema.POS_INVOICE_RAW_DATA = {}  # no taxes

    def get_line(self, **item):
        return _get_item_metrics(frappe._dict({"discount_amount": 0, **item}))

    def test_line_discount(self):
        # 3 units of 100, with a discount of 10 on each unit
        line = self.get_line(qty=3, net_rate=90, net_amount=270, discount_amount=10)

        self.assertEqual((line["unit_price"], line["total_sale"], line["net_sale"]), (90, 270, 270))

    def test_many_units_with_a_rounded_rate(self):
        # 1000 units of 0.99 with 14% included: ERPNext rounds the net rate to 0.87
        line = self.get_line(qty=1000, net_rate=0.87, net_amount=868.42)

        self.assertAlmostEqual(line["unit_price"] * 1000, line["total_sale"], places=2)
        self.assertEqual(line["net_sale"], 868.42)

    def test_line_without_a_discount(self):
        line = self.get_line(qty=2, net_rate=50, net_amount=100)

        self.assertEqual((line["unit_price"], line["total_sale"], line["net_sale"]), (50, 100, 100))
