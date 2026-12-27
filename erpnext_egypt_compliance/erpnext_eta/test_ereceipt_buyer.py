import frappe
from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import ereceipt_schema


class TestEReceiptBuyer(IntegrationTestCase):
    def tearDown(self):
        ereceipt_schema.POS_INVOICE_RAW_DATA = {}
        super().tearDown()

    def get_buyer(self, tax_id):
        # the buyer needs a saved customer, not a valid one: db_insert skips validation
        customer = frappe.new_doc("Customer")
        customer.name = customer.customer_name = f"ETA Test {frappe.generate_hash(length=10)}"
        customer.update({"eta_receiver_type": "P", "tax_id": tax_id})
        customer.db_insert()
        ereceipt_schema.POS_INVOICE_RAW_DATA = frappe._dict(
            customer=customer.name, customer_name=customer.name, grand_total=100
        )
        return ereceipt_schema.get_pos_receipt_buyer()

    def test_person_without_a_tax_id(self):
        # NULL is what a customer has when nobody ever filled in the field
        for tax_id in (None, ""):
            self.assertEqual(self.get_buyer(tax_id).id, "")

    def test_person_with_a_national_id(self):
        self.assertEqual(self.get_buyer("29001011234567").id, "29001011234567")
