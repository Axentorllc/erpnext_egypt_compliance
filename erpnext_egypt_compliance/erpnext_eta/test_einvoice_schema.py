"""Tests for the e-invoice schema helpers, on real records: no mocks.

Each test rolls back what it created.
"""

import frappe
from frappe.utils.nestedset import get_root_of

try:
	from frappe.tests import IntegrationTestCase  # Frappe 16
except ImportError:  # Frappe 15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import einvoice_schema
from erpnext_egypt_compliance.erpnext_eta.einvoice_schema import (
	Discount,
	Value,
	_get_item_code_and_type,
	_get_item_unit_value,
	_get_sales_and_net_totals,
	_resolve_show_discount,
	get_net_total_amount,
)
from erpnext_egypt_compliance.erpnext_eta.utils import eta_round


def as_read(doctype, **values):
	"""A document as the e-invoice builder reads it: frappe.get_doc(...).as_dict()."""
	return frappe.new_doc(doctype).update(values).as_dict()


def use_invoice(show_discount=True, **values):
	"""Load an invoice the way set_global_raw_data does for a real one."""
	einvoice_schema.INVOICE_RAW_DATA = as_read("Sales Invoice", **values)
	einvoice_schema.SHOW_DISCOUNT = show_discount


def invoice_item(**values):
	return as_read("Sales Invoice Item", **values)


class EInvoiceTestCase(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()
		einvoice_schema.INVOICE_RAW_DATA = {}
		einvoice_schema.SHOW_DISCOUNT = True
		super().tearDown()


class TestEtaRound(EInvoiceTestCase):
	def test_default_is_five_decimals(self):
		self.assertEqual(eta_round(1.234567), 1.23457)

	def test_given_decimals(self):
		self.assertEqual(eta_round(1.2345, 3), 1.234)
		self.assertEqual(eta_round(1.2355, 3), 1.236)
		self.assertEqual(eta_round(1.2345, 4), 1.2345)
		self.assertEqual(eta_round(1.2355, 4), 1.2355)

	def test_never_more_than_five_decimals(self):
		self.assertEqual(eta_round(1.23456789, 8), 1.23457)

	def test_zero_decimals_uses_the_net_rate_precision(self):
		precision = frappe.get_precision("Sales Invoice Item", "net_rate") or 2
		self.assertEqual(eta_round(1.23456789, 0), round(1.23456789, min(precision, 5)))


class TestItemCodeAndType(EInvoiceTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("ETA Settings", "eta_item_code", "SETTINGS-CODE")
		self.brand = (
			frappe.get_doc(
				{
					"doctype": "Brand",
					"brand": "_Test ETA Brand",
					"eta_item_code": "BRAND-CODE",
					"eta_code_type": "GS1",
				}
			)
			.insert()
			.name
		)
		self.item_group = (
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": "_Test ETA Item Group",
					"parent_item_group": get_root_of("Item Group"),
					"eta_item_code": "GROUP-CODE",
					"eta_code_type": "GS1",
				}
			)
			.insert()
			.name
		)

	def item(self, **values):
		return as_read("Item", eta_code_type="EGS", brand=self.brand, item_group=self.item_group, **values)

	def test_the_item_own_code(self):
		self.assertEqual(_get_item_code_and_type(self.item(eta_item_code="ITEM-CODE")), ("ITEM-CODE", "EGS"))

	def test_no_item_code_uses_eta_settings(self):
		self.assertEqual(_get_item_code_and_type(self.item(eta_item_code=None)), ("SETTINGS-CODE", "EGS"))

	def test_inherit_from_brand(self):
		item = self.item(eta_item_code="ITEM-CODE", eta_inherit_brand=1)
		self.assertEqual(_get_item_code_and_type(item), ("BRAND-CODE", "GS1"))

	def test_inherit_from_item_group(self):
		item = self.item(eta_item_code="ITEM-CODE", eta_inherit_item_group=1)
		self.assertEqual(_get_item_code_and_type(item), ("GROUP-CODE", "GS1"))


class TestItemUnitValue(EInvoiceTestCase):
	def test_egp_with_price_list_rate(self):
		"""Discount case: amountEGP is the pre-discount price."""
		use_invoice(currency="EGP")
		item = invoice_item(net_rate=90.0, base_price_list_rate=100.0)
		self.assertEqual(_get_item_unit_value(item), Value(currencySold="EGP", amountEGP=100.0))

	def test_egp_without_price_list_rate(self):
		"""Manual price, no discount: falls back to net_rate."""
		use_invoice(currency="EGP")
		item = invoice_item(net_rate=100.0, base_price_list_rate=0.0)
		self.assertEqual(_get_item_unit_value(item), Value(currencySold="EGP", amountEGP=100.0))

	def test_foreign_currency_with_price_list_rate(self):
		use_invoice(currency="USD", conversion_rate=30.0)
		item = invoice_item(net_rate=3.0, rate=3.0, price_list_rate=3.5, base_price_list_rate=105.0)
		self.assertEqual(
			_get_item_unit_value(item),
			Value(currencySold="USD", amountEGP=105.0, amountSold=3.5, currencyExchangeRate=30.0),
		)

	def test_foreign_currency_without_price_list_rate(self):
		"""amountEGP is net_rate * conversion_rate."""
		use_invoice(currency="USD", conversion_rate=30.0)
		item = invoice_item(net_rate=3.0, rate=3.0, price_list_rate=0.0, base_price_list_rate=0.0)
		self.assertEqual(
			_get_item_unit_value(item),
			Value(currencySold="USD", amountEGP=90.0, amountSold=3.0, currencyExchangeRate=30.0),
		)

	def test_discount_hidden_ignores_the_price_list_rate(self):
		use_invoice(currency="EGP", show_discount=False)
		item = invoice_item(net_rate=90.0, base_price_list_rate=100.0)
		self.assertEqual(_get_item_unit_value(item), Value(currencySold="EGP", amountEGP=90.0))

		use_invoice(currency="USD", conversion_rate=30.0, show_discount=False)
		item = invoice_item(net_rate=3.0, rate=3.0, price_list_rate=3.5, base_price_list_rate=105.0)
		self.assertEqual(
			_get_item_unit_value(item),
			Value(currencySold="USD", amountEGP=90.0, amountSold=3.0, currencyExchangeRate=30.0),
		)


class TestSalesAndNetTotals(EInvoiceTestCase):
	def test_egp_with_discount(self):
		"""salesTotal (pre-discount) differs from netTotal."""
		use_invoice(currency="EGP")
		item = invoice_item(base_amount=90.0, net_amount=90.0, qty=1.0, base_price_list_rate=100.0)
		self.assertEqual(_get_sales_and_net_totals(item), (100.0, 90.0))

	def test_egp_without_price_list_rate(self):
		"""salesTotal falls back to netTotal."""
		use_invoice(currency="EGP")
		item = invoice_item(base_amount=100.0, net_amount=100.0, qty=1.0, base_price_list_rate=0.0)
		self.assertEqual(_get_sales_and_net_totals(item), (100.0, 100.0))

	def test_foreign_currency_with_discount(self):
		use_invoice(currency="USD", conversion_rate=30.0)
		item = invoice_item(base_amount=2700.0, net_amount=90.0, qty=1.0, base_price_list_rate=3300.0)
		self.assertEqual(_get_sales_and_net_totals(item), (3300.0, 2700.0))

	def test_foreign_currency_without_price_list_rate(self):
		"""netTotal is net_amount * conversion_rate."""
		use_invoice(currency="USD", conversion_rate=30.0)
		item = invoice_item(base_amount=3000.0, net_amount=100.0, qty=1.0, base_price_list_rate=0.0)
		self.assertEqual(_get_sales_and_net_totals(item), (3000.0, 3000.0))

	def test_discount_hidden_makes_sales_total_equal_net_total(self):
		use_invoice(currency="EGP", show_discount=False)
		item = invoice_item(base_amount=90.0, net_amount=90.0, qty=1.0, base_price_list_rate=100.0)
		self.assertEqual(_get_sales_and_net_totals(item), (90.0, 90.0))

		use_invoice(currency="USD", conversion_rate=30.0, show_discount=False)
		item = invoice_item(base_amount=2700.0, net_amount=90.0, qty=1.0, base_price_list_rate=3300.0)
		self.assertEqual(_get_sales_and_net_totals(item), (2700.0, 2700.0))


class TestDiscount(EInvoiceTestCase):
	def test_discount_from_sales_and_net_totals(self):
		"""The discount comes from the salesTotal/netTotal split, as _get_item_data builds it."""
		# list price 100, sold at 80
		discount_amount = eta_round(100.0 - 80.0)
		discount = Discount(rate=round(discount_amount / 100.0 * 100, 5), amount=discount_amount)
		self.assertEqual((discount.rate, discount.amount), (20.0, 20.0))

		# no discount: nothing to send
		self.assertEqual(eta_round(100.0 - 100.0), 0)


class TestNetTotalAmount(EInvoiceTestCase):
	def test_egp_invoice(self):
		"""EGP: the net total after invoice discounts, and the grand total."""
		use_invoice(currency="EGP", conversion_rate=1, base_total=120, net_total=100, base_grand_total=114)
		self.assertEqual(get_net_total_amount(), (100, 114))

	def test_foreign_currency_invoice(self):
		"""Foreign currency: the company-currency (EGP) total, returned for both values."""
		use_invoice(currency="USD", conversion_rate=50, base_total=5000, net_total=100, base_grand_total=5700)
		self.assertEqual(get_net_total_amount(), (5000, 5000))


class TestResolveShowDiscount(EInvoiceTestCase):
	"""Shown when the Company or the invoice's selling Price List turns it on."""

	def setUp(self):
		super().setUp()
		self.discount_on = self.make_price_list("_Test ETA Price List Discount On", 1)
		self.discount_off = self.make_price_list("_Test ETA Price List Discount Off", 0)

	@staticmethod
	def make_price_list(name, show_discount):
		return (
			frappe.get_doc(
				{
					"doctype": "Price List",
					"price_list_name": name,
					"currency": "EGP",
					"selling": 1,
					"show_discount_on_tax_invoice": show_discount,
				}
			)
			.insert()
			.name
		)

	def shown(self, company_flag, selling_price_list):
		company = as_read("Company", show_discount_on_tax_invoice=company_flag)
		return _resolve_show_discount(company, selling_price_list)

	def test_company_on(self):
		self.assertIs(self.shown(1, self.discount_off), True)
		self.assertIs(self.shown(1, self.discount_on), True)

	def test_price_list_turns_it_on(self):
		self.assertIs(self.shown(0, self.discount_on), True)

	def test_both_off(self):
		self.assertIs(self.shown(0, self.discount_off), False)

	def test_no_selling_price_list_uses_the_company(self):
		self.assertIs(self.shown(1, None), True)
		self.assertIs(self.shown(0, None), False)
