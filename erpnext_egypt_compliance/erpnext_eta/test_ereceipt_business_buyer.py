import frappe
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema


class TestEReceiptBusinessBuyer(IntegrationTestCase):
    """ETA rule 2: the ID of a business buyer has 9 digits. https://sdk.invoicing.eta.gov.eg/main-calculations/"""

    def tearDown(self):
        ereceipt_schema.POS_INVOICE_RAW_DATA = {}
        super().tearDown()

    def get_buyer_id(self, tax_id):
        # the buyer needs a saved customer, not a valid one: db_insert skips validation
        customer = frappe.new_doc("Customer")
        customer.name = customer.customer_name = f"ETA Test {frappe.generate_hash(length=10)}"
        customer.update({"eta_receiver_type": "B", "tax_id": tax_id})
        customer.db_insert()
        ereceipt_schema.POS_INVOICE_RAW_DATA = frappe._dict(
            customer=customer.name, customer_name=customer.name, grand_total=100
        )
        return ereceipt_schema.get_pos_receipt_buyer().id

    def test_nine_digits(self):
        for tax_id in ("123456789", "123-456-789", "123 456 789"):
            self.assertEqual(self.get_buyer_id(tax_id), "123456789")

    def test_any_other_length_is_refused(self):
        for tax_id in ("", "12345678", "12345678901234", "12345678A"):
            with self.assertRaisesRegex(frappe.ValidationError, "9-digit"):
                self.get_buyer_id(tax_id)
