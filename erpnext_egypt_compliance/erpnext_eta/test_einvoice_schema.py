"""Unit tests for the e-invoice schema helpers. No database needed: lookups are mocked."""

from unittest.mock import patch

import frappe

try:
	from frappe.tests import UnitTestCase  # Frappe 16
except ImportError:  # Frappe 15 has no UnitTestCase
	from unittest import TestCase as UnitTestCase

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


def invoice(data, show_discount=True):
	"""Set the invoice and discount setting that the schema helpers read."""
	return patch.multiple(einvoice_schema, INVOICE_RAW_DATA=data, SHOW_DISCOUNT=show_discount)


class TestEtaRound(UnitTestCase):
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
		with patch.object(frappe, "get_precision", return_value=2) as get_precision:
			self.assertEqual(eta_round(1.2345, 0), 1.23)
		get_precision.assert_called_once_with("Sales Invoice Item", "net_rate")


class TestItemCodeAndType(UnitTestCase):
	def test_item_code_and_type(self):
		values = {
			("ETA Settings", "ETA Settings", "eta_item_code"): "456",
			("Brand", None, "eta_item_code"): "Brand_code",
			("Brand", None, "eta_code_type"): "Brand_type",
			("Item Group", None, "eta_item_code"): "Item_group_code",
			("Item Group", None, "eta_code_type"): "Item_group_type",
		}
		item = {"eta_code_type": "EGS", "eta_inherit_brand": False, "eta_inherit_item_group": False}
		cases = [
			# the item's own code
			({**item, "eta_item_code": "123"}, ("123", "EGS")),
			# no item code: the ETA Settings default
			({**item, "eta_item_code": None}, ("456", "EGS")),
			({**item, "eta_item_code": "123", "eta_inherit_brand": True}, ("Brand_code", "Brand_type")),
			(
				{**item, "eta_item_code": "123", "eta_inherit_item_group": True},
				("Item_group_code", "Item_group_type"),
			),
		]
		with patch.object(frappe, "get_value", side_effect=lambda *args, **kwargs: values.get(args)):
			for item_data, expected in cases:
				with self.subTest(item_data=item_data):
					self.assertEqual(_get_item_code_and_type(item_data), expected)


class TestItemUnitValue(UnitTestCase):
	def test_discount_shown(self):
		cases = [
			# EGP, item has a price list rate (discount case): amountEGP is the pre-discount price
			(
				{"currency": "EGP"},
				{"net_rate": 90.0, "base_price_list_rate": 100.0},
				Value(currencySold="EGP", amountEGP=100.0),
			),
			# EGP, no price list rate (manual price, no discount): falls back to net_rate
			(
				{"currency": "EGP"},
				{"net_rate": 100.0, "base_price_list_rate": 0.0},
				Value(currencySold="EGP", amountEGP=100.0),
			),
			# foreign currency with a price list rate: amountEGP uses base_price_list_rate
			(
				{"currency": "USD", "conversion_rate": 30.0},
				{"net_rate": 3.0, "rate": 3.0, "price_list_rate": 3.5, "base_price_list_rate": 105.0},
				Value(currencySold="USD", amountEGP=105.0, amountSold=3.5, currencyExchangeRate=30.0),
			),
			# foreign currency, no price list rate: net_rate * conversion_rate
			(
				{"currency": "USD", "conversion_rate": 30.0},
				{"net_rate": 3.0, "rate": 3.0, "price_list_rate": 0.0, "base_price_list_rate": 0.0},
				Value(currencySold="USD", amountEGP=90.0, amountSold=3.0, currencyExchangeRate=30.0),
			),
		]
		for invoice_data, item_data, expected in cases:
			with self.subTest(invoice=invoice_data, item=item_data), invoice(invoice_data):
				self.assertEqual(_get_item_unit_value(item_data), expected)

	def test_discount_hidden(self):
		"""The price list rate is ignored; net_rate and rate are used instead."""
		cases = [
			(
				{"currency": "EGP"},
				{"net_rate": 90.0, "base_price_list_rate": 100.0},
				Value(currencySold="EGP", amountEGP=90.0),
			),
			(
				{"currency": "USD", "conversion_rate": 30.0},
				{"net_rate": 3.0, "rate": 3.0, "price_list_rate": 3.5, "base_price_list_rate": 105.0},
				Value(currencySold="USD", amountEGP=90.0, amountSold=3.0, currencyExchangeRate=30.0),
			),
		]
		for invoice_data, item_data, expected in cases:
			with (
				self.subTest(invoice=invoice_data, item=item_data),
				invoice(invoice_data, show_discount=False),
			):
				self.assertEqual(_get_item_unit_value(item_data), expected)


class TestSalesAndNetTotals(UnitTestCase):
	def test_discount_shown(self):
		cases = [
			# EGP with a discount: salesTotal (pre-discount) differs from netTotal
			(
				{"currency": "EGP"},
				{"base_amount": 90.0, "net_amount": 90.0, "qty": 1.0, "base_price_list_rate": 100.0},
				(100.0, 90.0),
			),
			# EGP, no price list rate: salesTotal falls back to netTotal
			(
				{"currency": "EGP"},
				{"base_amount": 100.0, "net_amount": 100.0, "qty": 1.0, "base_price_list_rate": 0.0},
				(100.0, 100.0),
			),
			# foreign currency with a discount
			(
				{"currency": "USD", "conversion_rate": 30.0},
				{"base_amount": 2700.0, "net_amount": 90.0, "qty": 1.0, "base_price_list_rate": 3300.0},
				(3300.0, 2700.0),
			),
			# foreign currency, no price list rate: net_amount * conversion_rate
			(
				{"currency": "USD", "conversion_rate": 30.0},
				{"base_amount": 3000.0, "net_amount": 100.0, "qty": 1.0, "base_price_list_rate": 0.0},
				(3000.0, 3000.0),
			),
		]
		for invoice_data, item_data, expected in cases:
			with self.subTest(invoice=invoice_data, item=item_data), invoice(invoice_data):
				self.assertEqual(_get_sales_and_net_totals(item_data), expected)

	def test_discount_hidden(self):
		"""salesTotal equals netTotal whatever the price list rate."""
		cases = [
			(
				{"currency": "EGP"},
				{"base_amount": 90.0, "net_amount": 90.0, "qty": 1.0, "base_price_list_rate": 100.0},
				(90.0, 90.0),
			),
			(
				{"currency": "USD", "conversion_rate": 30.0},
				{"base_amount": 2700.0, "net_amount": 90.0, "qty": 1.0, "base_price_list_rate": 3300.0},
				(2700.0, 2700.0),
			),
		]
		for invoice_data, item_data, expected in cases:
			with (
				self.subTest(invoice=invoice_data, item=item_data),
				invoice(invoice_data, show_discount=False),
			):
				self.assertEqual(_get_sales_and_net_totals(item_data), expected)


class TestDiscount(UnitTestCase):
	def test_discount_from_sales_and_net_totals(self):
		"""The discount comes from the salesTotal/netTotal split, as _get_item_data builds it."""
		# list price 100, sold at 80
		discount_amount = eta_round(100.0 - 80.0)
		discount = Discount(rate=round(discount_amount / 100.0 * 100, 5), amount=discount_amount)
		self.assertEqual((discount.rate, discount.amount), (20.0, 20.0))

		# no discount: nothing to send
		self.assertEqual(eta_round(100.0 - 100.0), 0)


class TestNetTotalAmount(UnitTestCase):
	def test_egp_invoice(self):
		"""EGP: the net total after invoice discounts, and the grand total."""
		data = {
			"currency": "EGP",
			"conversion_rate": 1,
			"base_total": 120,
			"net_total": 100,
			"base_grand_total": 114,
		}
		with invoice(data):
			self.assertEqual(get_net_total_amount(), (100, 114))

	def test_foreign_currency_invoice(self):
		"""Foreign currency: the company-currency (EGP) total, returned for both values."""
		data = {
			"currency": "USD",
			"conversion_rate": 50,
			"base_total": 5000,
			"net_total": 100,
			"base_grand_total": 5700,
		}
		with invoice(data):
			self.assertEqual(get_net_total_amount(), (5000, 5000))


class TestResolveShowDiscount(UnitTestCase):
	def test_company_or_price_list(self):
		"""Shown when the Company or the invoice's selling Price List turns it on."""
		cases = [
			# company flag, price list flag, selling price list, shown
			(1, 0, "Wholesale", True),
			(0, 1, "Retail", True),
			(0, 0, "Wholesale", False),
			(1, 1, "Retail", True),
			# no selling price list: the Company flag decides
			(1, 0, None, True),
			(0, 0, None, False),
		]
		for company_flag, price_list_flag, selling_price_list, expected in cases:
			with (
				self.subTest(
					company=company_flag, price_list=price_list_flag, selling_price_list=selling_price_list
				),
				patch.object(frappe, "get_value", return_value=price_list_flag),
			):
				company = {"show_discount_on_tax_invoice": company_flag}
				self.assertIs(_resolve_show_discount(company, selling_price_list), expected)
