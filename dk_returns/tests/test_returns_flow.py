# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

try:
	from frappe.tests import IntegrationTestCase
except ImportError:
	# Frappe v15 exposes the same database-backed test base as FrappeTestCase.
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

import frappe
from frappe.utils import add_days, add_years, flt, getdate, nowdate

test_ignore = ["Batch", "Company", "Customer", "Delivery Note", "Item", "Return Reason", "Warehouse"]
IGNORE_TEST_RECORD_DEPENDENCIES = test_ignore


class TestReturnsFlow(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.data = create_test_data()

	def test_mixed_conditions_return(self):
		dn = create_test_delivery_note(
			self.data,
			[
				{"item_code": self.data["batch_item_1"], "qty": 2, "batch_no": self.data["batch_1"]},
				{"item_code": self.data["batch_item_2"], "qty": 2, "batch_no": self.data["batch_2"]},
				{"item_code": self.data["plain_item"], "qty": 2},
			],
		)
		entry = create_test_gate_entry(
			self.data,
			dn,
			[
				{"item_code": self.data["batch_item_1"], "batch_no": self.data["batch_1"], "qty": 1, "condition": "Good"},
				{"item_code": self.data["batch_item_2"], "batch_no": self.data["batch_2"], "qty": 1, "condition": "Damaged"},
				{"item_code": self.data["plain_item"], "qty": 1, "condition": "Expired"},
			],
		)

		entry.reload()
		self.assertEqual(entry.status, "Returned")
		return_dn = frappe.get_doc("Delivery Note", entry.return_document)
		self.assertEqual(return_dn.docstatus, 1)
		self.assertEqual(return_dn.is_return, 1)
		self.assertEqual(return_dn.return_against, dn.name)

		assert_return_ledger_row(
			self,
			return_dn.name,
			self.data["batch_item_1"],
			self.data["good_warehouse"],
			self.data["batch_1"],
			1,
		)
		assert_return_ledger_row(
			self,
			return_dn.name,
			self.data["batch_item_2"],
			self.data["damaged_warehouse"],
			self.data["batch_2"],
			1,
		)
		assert_return_ledger_row(
			self,
			return_dn.name,
			self.data["plain_item"],
			self.data["expired_warehouse"],
			None,
			1,
		)

		self.assertEqual(
			get_stock_qty_in_warehouse(
				self.data["batch_item_1"], self.data["good_warehouse"], self.data["batch_1"]
			),
			1,
		)
		self.assertEqual(
			get_stock_qty_in_warehouse(
				self.data["batch_item_2"], self.data["damaged_warehouse"], self.data["batch_2"]
			),
			1,
		)
		self.assertEqual(get_stock_qty_in_warehouse(self.data["plain_item"], self.data["expired_warehouse"]), 1)

	def test_over_return_refused(self):
		dn = create_test_delivery_note(
			self.data,
			[{"item_code": self.data["batch_item_1"], "qty": 5, "batch_no": self.data["batch_1"]}],
		)
		line_name = dn.items[0].name

		create_test_gate_entry(
			self.data,
			dn,
			[{"item_code": self.data["batch_item_1"], "batch_no": self.data["batch_1"], "qty": 1, "condition": "Good"}],
		)
		create_test_standard_return(dn, line_name, 1)

		entry = create_test_gate_entry(
			self.data,
			dn,
			[{"item_code": self.data["batch_item_1"], "batch_no": self.data["batch_1"], "qty": 3, "condition": "Good"}],
			submit=False,
		)
		entry.items[0].qty = 4
		with self.assertRaises(frappe.ValidationError):
			entry.submit()

	def test_wrong_batch_refused(self):
		dn = create_test_delivery_note(
			self.data,
			[{"item_code": self.data["batch_item_1"], "qty": 3, "batch_no": self.data["batch_1"]}],
		)
		entry = create_test_gate_entry(
			self.data,
			dn,
			[{"item_code": self.data["batch_item_1"], "batch_no": self.data["batch_1"], "qty": 1, "condition": "Good"}],
			submit=False,
		)
		entry.items[0].batch_no = self.data["undelivered_batch"]

		with self.assertRaises(frappe.ValidationError):
			entry.submit()

	def test_cancel_reverses_stock(self):
		dn = create_test_delivery_note(
			self.data,
			[{"item_code": self.data["batch_item_1"], "qty": 3, "batch_no": self.data["batch_1"]}],
		)
		stock_before = get_stock_qty_in_warehouse(
			self.data["batch_item_1"], self.data["good_warehouse"], self.data["batch_1"]
		)
		entry = create_test_gate_entry(
			self.data,
			dn,
			[{"item_code": self.data["batch_item_1"], "batch_no": self.data["batch_1"], "qty": 1, "condition": "Good"}],
		)
		self.assertEqual(
			get_stock_qty_in_warehouse(
				self.data["batch_item_1"], self.data["good_warehouse"], self.data["batch_1"]
			),
			stock_before + 1,
		)

		entry.cancel()
		entry.reload()
		self.assertEqual(entry.status, "Cancelled")
		self.assertEqual(
			get_stock_qty_in_warehouse(
				self.data["batch_item_1"], self.data["good_warehouse"], self.data["batch_1"]
			),
			stock_before,
		)
		self.assertEqual(frappe.db.get_value("Delivery Note", entry.return_document, "docstatus"), 2)


def create_test_data():
	suffix = frappe.generate_hash(length=8).upper()
	company_name = f"_Test Returns Company {suffix}"
	company_abbr = f"TR{suffix[:5]}"
	ensure_fiscal_year()

	frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": company_name,
			"abbr": company_abbr,
			"default_currency": "INR",
			"country": "India",
			"enable_perpetual_inventory": 1,
			"create_chart_of_accounts_based_on": "Standard Template",
			"chart_of_accounts": "Standard",
		}
	).insert()

	warehouses = {}
	for key, label in (
		("source_warehouse", "Main Store"),
		("good_warehouse", "QC Hold"),
		("damaged_warehouse", "Damaged"),
		("expired_warehouse", "Expired"),
	):
		warehouse_name = f"_Test {label} {suffix}"
		frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": warehouse_name, "company": company_name}
		).insert()
		warehouses[key] = f"{warehouse_name} - {company_abbr}"

	item_group = create_test_leaf_group(
		"Item Group", "item_group_name", "parent_item_group", "All Item Groups", f"_Test Item Group {suffix}"
	)
	customer_group = create_test_leaf_group(
		"Customer Group",
		"customer_group_name",
		"parent_customer_group",
		"All Customer Groups",
		f"_Test Customer Group {suffix}",
	)
	territory = create_test_leaf_group(
		"Territory", "territory_name", "parent_territory", "All Territories", f"_Test Territory {suffix}"
	)
	customer_name = f"_Test Returns Customer {suffix}"
	frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": customer_name,
			"customer_group": customer_group,
			"territory": territory,
		}
	).insert()

	price_list_name = f"_Test Returns Selling {suffix}"
	frappe.get_doc(
		{
			"doctype": "Price List",
			"price_list_name": price_list_name,
			"selling": 1,
			"buying": 0,
			"currency": "INR",
			"enabled": 1,
		}
	).insert()

	batch_item_1 = f"_Test Returns Batch Item 1 {suffix}"
	batch_item_2 = f"_Test Returns Batch Item 2 {suffix}"
	plain_item = f"_Test Returns Plain Item {suffix}"
	hsn_code = get_test_hsn_code()
	for item_code, has_batch in ((batch_item_1, 1), (batch_item_2, 1), (plain_item, 0)):
		values = {
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_code,
			"item_group": item_group,
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"has_batch_no": has_batch,
			"has_expiry_date": has_batch,
			"shelf_life_in_days": 365 if has_batch else 0,
		}
		if hsn_code:
			values["gst_hsn_code"] = hsn_code
		frappe.get_doc(values).insert()

	batch_1 = f"_Test-Returns-B1-{suffix}"
	batch_2 = f"_Test-Returns-B2-{suffix}"
	undelivered_batch = f"_Test-Returns-B3-{suffix}"
	for item_code, batch_no in (
		(batch_item_1, batch_1),
		(batch_item_2, batch_2),
		(batch_item_1, undelivered_batch),
	):
		frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": batch_no,
				"item": item_code,
				"expiry_date": add_days(nowdate(), 90),
			}
		).insert()

	reason = f"_Test Returns Reason {suffix}"
	frappe.get_doc(
		{
			"doctype": "Return Reason",
			"reason_name": reason,
			"return_type": "Customer Return",
			"active": 1,
		}
	).insert()

	settings = frappe.get_single("Returns Settings")
	settings.update(
		{
			"good_warehouse": warehouses["good_warehouse"],
			"damaged_warehouse": warehouses["damaged_warehouse"],
			"expired_warehouse": warehouses["expired_warehouse"],
			"wrong_item_warehouse": warehouses["good_warehouse"],
		}
	)
	settings.save()
	frappe.clear_document_cache("Returns Settings", "Returns Settings")

	frappe.db.set_single_value("Stock Settings", "use_serial_batch_fields", 1)
	frappe.db.set_single_value("Stock Settings", "auto_create_serial_and_batch_bundle_for_outward", 1)
	frappe.db.set_single_value("Stock Settings", "pick_serial_and_batch_based_on", "Expiry")

	return {
		**warehouses,
		"company": company_name,
		"customer": customer_name,
		"price_list": price_list_name,
		"return_reason": reason,
		"batch_item_1": batch_item_1,
		"batch_item_2": batch_item_2,
		"plain_item": plain_item,
		"batch_1": batch_1,
		"batch_2": batch_2,
		"undelivered_batch": undelivered_batch,
	}


def create_test_leaf_group(doctype, name_field, parent_field, root_name, name):
	if not frappe.db.exists(doctype, root_name):
		frappe.get_doc(
			{"doctype": doctype, name_field: root_name, "is_group": 1}
		).insert()
	frappe.get_doc(
		{"doctype": doctype, name_field: name, parent_field: root_name, "is_group": 0}
	).insert()
	return name


def create_test_delivery_note(data, items):
	for item in items:
		stock_entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": data["company"],
				"items": [
					{
						"item_code": item["item_code"],
						"qty": item["qty"],
						"t_warehouse": data["source_warehouse"],
						"basic_rate": 100,
						"use_serial_batch_fields": 1,
						"batch_no": item.get("batch_no"),
						"uom": "Nos",
						"conversion_factor": 1,
					}
				],
			}
		).insert()
		stock_entry.submit()

	delivery_note = frappe.get_doc(
		{
			"doctype": "Delivery Note",
			"company": data["company"],
			"customer": data["customer"],
			"posting_date": nowdate(),
			"currency": "INR",
			"conversion_rate": 1,
			"selling_price_list": data["price_list"],
			"plc_conversion_rate": 1,
			"items": [
				{
					"item_code": item["item_code"],
					"qty": item["qty"],
					"rate": 250,
					"warehouse": data["source_warehouse"],
					"use_serial_batch_fields": 1,
					"batch_no": item.get("batch_no"),
					"uom": "Nos",
					"conversion_factor": 1,
				}
				for item in items
			],
		}
	).insert()
	delivery_note.submit()
	return delivery_note


def create_test_gate_entry(data, delivery_note, items, submit=True):
	lines_by_item = {row.item_code: row.name for row in delivery_note.items}
	entry = frappe.get_doc(
		{
			"doctype": "Return Gate Entry",
			"company": data["company"],
			"awb_number": f"_Test-AWB-{frappe.generate_hash(length=12)}",
			"courier": "_Test Courier",
			"delivery_note": delivery_note.name,
			"return_reason": data["return_reason"],
			"items": [
				{
					"item_code": item["item_code"],
					"batch_no": item.get("batch_no"),
					"qty": item["qty"],
					"item_condition": item["condition"],
					"delivery_note_item": lines_by_item[item["item_code"]],
				}
				for item in items
			],
		}
	).insert()
	if submit:
		entry.submit()
	return entry


def get_stock_qty_in_warehouse(item_code, warehouse, batch_no=None):
	if batch_no:
		from erpnext.stock.doctype.batch.batch import get_batch_qty

		return flt(get_batch_qty(batch_no=batch_no, warehouse=warehouse, item_code=item_code))
	return flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))


def assert_return_ledger_row(test_case, return_dn, item_code, warehouse, expected_batch, expected_qty):
	entries = frappe.get_all(
		"Stock Ledger Entry",
		filters={
			"voucher_type": "Delivery Note",
			"voucher_no": return_dn,
			"item_code": item_code,
			"warehouse": warehouse,
			"actual_qty": (">", 0),
			"is_cancelled": 0,
		},
		fields=["actual_qty", "batch_no", "serial_and_batch_bundle"],
	)
	test_case.assertTrue(entries, f"No incoming Stock Ledger Entry for {item_code} in {warehouse}")
	test_case.assertEqual(sum(flt(row.actual_qty) for row in entries), expected_qty)

	batches = set()
	for entry in entries:
		if entry.batch_no:
			batches.add(entry.batch_no)
		if entry.serial_and_batch_bundle:
			batches.update(
				row.batch_no
				for row in frappe.get_all(
					"Serial and Batch Entry",
					filters={"parent": entry.serial_and_batch_bundle},
					fields=["batch_no"],
				)
				if row.batch_no
			)
	test_case.assertEqual(batches, {expected_batch} if expected_batch else set())


def create_test_standard_return(delivery_note, dn_item, qty):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	return_note = make_return_doc("Delivery Note", delivery_note.name)
	return_note.set("items", [row for row in return_note.items if row.dn_detail == dn_item])
	return_note.items[0].qty = -qty
	return_note.insert()
	return_note.submit()
	return return_note


def ensure_fiscal_year():
	today = getdate()
	if frappe.db.get_value("Fiscal Year", {"year_start_date": ("<=", today), "year_end_date": (">=", today)}):
		return
	start = getdate(f"{today.year if today.month >= 4 else today.year - 1}-04-01")
	frappe.get_doc(
		{
			"doctype": "Fiscal Year",
			"year": f"{start.year}-{start.year + 1}",
			"year_start_date": start,
			"year_end_date": add_days(add_years(start, 1), -1),
		}
	).insert()


def get_test_hsn_code():
	if not frappe.get_meta("Item").has_field("gst_hsn_code"):
		return None
	hsn_code = frappe.db.get_value("GST HSN Code", {"hsn_code": "30064000"}, "name")
	if not hsn_code:
		hsn_code = frappe.db.get_value("GST HSN Code", {}, "name")
	if not hsn_code:
		frappe.throw("An HSN/SAC record is required when GST HSN Code is installed.")
	return hsn_code
