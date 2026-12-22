# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_years, flt, getdate, nowdate

from dk_returns.api.scan import scan_item
from dk_returns.utils.returns import get_line_batches, get_returned_qty_map

# The tests build all their own data; don't let Frappe auto-create test records for links.
test_ignore = ["Delivery Note", "Item", "Batch", "Customer", "Warehouse", "Company", "Return Reason"]
IGNORE_TEST_RECORD_DEPENDENCIES = test_ignore

COMPANY = "_DK Test Company"
ABBR = "DKTC"
BATCH_ITEM = "_DK Test Batch Item"
PLAIN_ITEM = "_DK Test Plain Item"
OTHER_ITEM = "_DK Test Other Item"
CUSTOMER = "_DK Test Customer"
REASON = "_DK Test Reason"
WH = {name: f"{name} - {ABBR}" for name in ("DK Main Store", "DK QC Hold", "DK Damaged", "DK Expired")}
BATCH_1, BATCH_2 = "_DK-B1", "_DK-B2"


class TestReturnGateEntry(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		make_test_masters()
		frappe.db.set_single_value("Stock Settings", "use_serial_batch_fields", 1)
		frappe.db.set_single_value("Stock Settings", "auto_create_serial_and_batch_bundle_for_outward", 1)
		frappe.db.set_single_value("Stock Settings", "pick_serial_and_batch_based_on", "Expiry")
		settings = frappe.get_single("Returns Settings")
		settings.update(
			{
				"good_warehouse": WH["DK QC Hold"],
				"damaged_warehouse": WH["DK Damaged"],
				"expired_warehouse": WH["DK Expired"],
				"wrong_item_warehouse": WH["DK QC Hold"],
			}
		)
		settings.save()
		frappe.clear_document_cache("Returns Settings", "Returns Settings")

	def setUp(self):
		make_stock(BATCH_ITEM, 10, BATCH_1)
		make_stock(BATCH_ITEM, 10, BATCH_2)
		make_stock(PLAIN_ITEM, 10)
		self.dn = make_delivery_note([(BATCH_ITEM, 5, BATCH_1), (PLAIN_ITEM, 3, None)])

	# 1
	def test_mixed_conditions_go_to_right_warehouses_and_batches(self):
		before = snapshot()
		entry = make_gate_entry(
			self.dn,
			[
				(BATCH_ITEM, BATCH_1, 2, "Good"),
				(BATCH_ITEM, BATCH_1, 1, "Damaged"),
				(BATCH_ITEM, BATCH_1, 1, "Expired"),
				(PLAIN_ITEM, None, 2, "Good"),
			],
		)
		entry.reload()
		self.assertEqual(entry.status, "Returned")
		return_dn = frappe.get_doc("Delivery Note", entry.return_document)
		self.assertEqual(return_dn.docstatus, 1)
		self.assertEqual(return_dn.is_return, 1)
		self.assertEqual(return_dn.return_against, self.dn.name)

		after = snapshot()
		self.assertEqual(after[("batch", WH["DK QC Hold"])] - before[("batch", WH["DK QC Hold"])], 2)
		self.assertEqual(after[("batch", WH["DK Damaged"])] - before[("batch", WH["DK Damaged"])], 1)
		self.assertEqual(after[("batch", WH["DK Expired"])] - before[("batch", WH["DK Expired"])], 1)
		self.assertEqual(after[("plain", WH["DK QC Hold"])] - before[("plain", WH["DK QC Hold"])], 2)
		# Nothing went back to sellable stock.
		self.assertEqual(after[("batch", WH["DK Main Store"])], before[("batch", WH["DK Main Store"])])

		if frappe.get_meta("Delivery Note").has_field("dk_returned_qty"):
			self.assertEqual(flt(frappe.db.get_value("Delivery Note", self.dn.name, "dk_returned_qty")), 6)

	# 2
	def test_over_return_is_refused(self):
		make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 4, "Good")])
		with self.assertRaises(frappe.ValidationError):
			make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 2, "Good")])
		# Within one entry, rows for the same line are summed.
		with self.assertRaises(frappe.ValidationError):
			make_gate_entry(self.dn, [(PLAIN_ITEM, None, 2, "Good"), (PLAIN_ITEM, None, 2, "Damaged")])

	# 3
	def test_wrong_batch_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_2, 1, "Good")])

	def test_batch_over_return_is_refused_even_when_line_quantity_remains(self):
		dn = make_delivery_note([(BATCH_ITEM, 8, None)])
		line = dn.items[0]
		delivered_batches = get_line_batches(line)
		self.assertEqual(set(delivered_batches), {BATCH_1, BATCH_2})
		self.assertLess(delivered_batches[BATCH_1], line.qty)

		with self.assertRaises(frappe.ValidationError):
			make_gate_entry(
				dn,
				[(BATCH_ITEM, BATCH_1, delivered_batches[BATCH_1] + 1, "Good")],
			)

	def test_standard_return_reduces_gate_entry_available_quantity(self):
		line = next(row for row in self.dn.items if row.item_code == BATCH_ITEM)
		make_standard_return(self.dn, line.name, 3)
		self.assertEqual(get_returned_qty_map([line.name])[line.name], 3)

		with self.assertRaises(frappe.ValidationError):
			make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 3, "Good")])

	# 4
	def test_cancel_reverses_stock(self):
		before = snapshot()
		entry = make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 2, "Good"), (BATCH_ITEM, BATCH_1, 1, "Damaged")])
		entry.reload()
		entry.cancel()
		entry.reload()
		self.assertEqual(entry.status, "Cancelled")
		self.assertEqual(frappe.db.get_value("Delivery Note", entry.return_document, "docstatus"), 2)
		self.assertEqual(snapshot(), before)

	def test_failed_submit_rolls_back_created_return_document(self):
		entry = make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 1, "Good")], submit=False)
		created_return_docs = []
		original = type(entry).make_return_delivery_note

		def create_then_fail(doc):
			return_doc = original(doc)
			created_return_docs.append(return_doc.name)
			frappe.throw("Injected failure after return Delivery Note submission.")

		savepoint = "return_gate_submit_rollback"
		frappe.db.savepoint(savepoint)
		try:
			with patch.object(type(entry), "make_return_delivery_note", create_then_fail):
				with self.assertRaises(frappe.ValidationError):
					entry.submit()
		finally:
			frappe.db.rollback(save_point=savepoint)

		entry.reload()
		self.assertEqual(entry.docstatus, 0)
		self.assertEqual(len(created_return_docs), 1)
		self.assertFalse(frappe.db.exists("Delivery Note", created_return_docs[0]))

	def test_duplicate_awb_is_refused(self):
		make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 1, "Good")], awb="AWB-DUP-1")
		with self.assertRaises(frappe.ValidationError):
			make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 1, "Good")], awb="AWB-DUP-1")

	def test_original_dn_cannot_be_cancelled_while_gate_entry_submitted(self):
		make_gate_entry(self.dn, [(BATCH_ITEM, BATCH_1, 1, "Good")])
		self.dn.reload()
		with self.assertRaises(frappe.ValidationError):
			self.dn.cancel()

	def test_scan(self):
		result = scan_item("8901234500017", self.dn.name)
		self.assertEqual(result["item_code"], BATCH_ITEM)
		self.assertEqual(result["batch_no"], BATCH_1)
		self.assertEqual(result["remaining_qty"], 5)
		with self.assertRaises(frappe.ValidationError):
			scan_item("8901234500031", self.dn.name)  # OTHER_ITEM: not on this delivery


# ---------------------------------------------------------------------- helpers
def make_gate_entry(dn, rows, awb=None, submit=True):
	lines = {d.item_code: d.name for d in dn.items}
	entry = frappe.get_doc(
		{
			"doctype": "Return Gate Entry",
			"company": COMPANY,
			"awb_number": awb or "AWB-" + frappe.generate_hash(length=10),
			"courier": "Test Courier",
			"delivery_note": dn.name,
			"return_reason": REASON,
			"items": [
				{
					"item_code": item_code,
					"batch_no": batch,
					"qty": qty,
					"item_condition": condition,
					"delivery_note_item": lines[item_code],
				}
				for item_code, batch, qty, condition in rows
			],
		}
	).insert()
	if submit:
		entry.submit()
	return entry


def snapshot():
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	data = {}
	for wh in WH.values():
		data[("batch", wh)] = flt(get_batch_qty(batch_no=BATCH_1, warehouse=wh, item_code=BATCH_ITEM))
		data[("plain", wh)] = flt(frappe.db.get_value("Bin", {"item_code": PLAIN_ITEM, "warehouse": wh}, "actual_qty"))
	return data


def make_stock(item_code, qty, batch=None):
	se = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": COMPANY,
			"items": [
				{
					"item_code": item_code,
					"qty": qty,
					"t_warehouse": WH["DK Main Store"],
					"basic_rate": 100,
					"use_serial_batch_fields": 1,
					"batch_no": batch,
					"uom": "Nos",
					"conversion_factor": 1,
				}
			],
		}
	)
	se.insert()
	se.submit()


def make_delivery_note(rows):
	dn = frappe.get_doc(
		{
			"doctype": "Delivery Note",
			"company": COMPANY,
			"customer": CUSTOMER,
			"posting_date": nowdate(),
			"currency": "INR",
			"conversion_rate": 1,
			"selling_price_list": get_price_list(),
			"plc_conversion_rate": 1,
			"items": [
				{
					"item_code": item_code,
					"qty": qty,
					"rate": 250,
					"warehouse": WH["DK Main Store"],
					"use_serial_batch_fields": 1,
					"batch_no": batch,
					"uom": "Nos",
					"conversion_factor": 1,
				}
				for item_code, qty, batch in rows
			],
		}
	)
	dn.insert()
	dn.submit()
	return dn


def make_standard_return(dn, dn_detail, qty):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	return_dn = make_return_doc("Delivery Note", dn.name)
	return_dn.set("items", [row for row in return_dn.items if row.dn_detail == dn_detail])
	return_dn.items[0].qty = -qty
	return_dn.insert()
	return_dn.submit()
	return return_dn


def get_price_list():
	return frappe.db.get_value("Price List", {"selling": 1, "enabled": 1}, "name") or frappe.get_doc(
		{"doctype": "Price List", "price_list_name": "_DK Selling", "selling": 1, "currency": "INR"}
	).insert().name


def make_test_masters():
	ensure_fiscal_year()
	if not frappe.db.exists("Company", COMPANY):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": COMPANY,
				"abbr": ABBR,
				"default_currency": "INR",
				"country": "India",
				"enable_perpetual_inventory": 1,
				"create_chart_of_accounts_based_on": "Standard Template",
				"chart_of_accounts": "Standard",
			}
		).insert()

	for name, full in WH.items():
		if not frappe.db.exists("Warehouse", full):
			frappe.get_doc({"doctype": "Warehouse", "warehouse_name": name, "company": COMPANY}).insert()

	item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "All Item Groups"
	hsn_code = None
	if frappe.get_meta("Item").has_field("gst_hsn_code"):
		hsn_code = frappe.db.get_value("GST HSN Code", {"hsn_code": "30064000"}, "name")
		if not hsn_code:
			frappe.throw("HSN/SAC code 30064000 must exist for India Compliance tests.")

	for item_code, has_batch, barcode in (
		(BATCH_ITEM, 1, "8901234500017"),
		(PLAIN_ITEM, 0, "8901234500024"),
		(OTHER_ITEM, 0, "8901234500031"),
	):
		item_values = {
			"item_code": item_code,
			"item_name": item_code,
			"item_group": item_group,
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"has_batch_no": has_batch,
			"has_expiry_date": has_batch,
			"shelf_life_in_days": 365 if has_batch else 0,
			"barcodes": [{"barcode": barcode}],
		}
		if hsn_code:
			item_values["gst_hsn_code"] = hsn_code

		if frappe.db.exists("Item", item_code):
			item = frappe.get_doc("Item", item_code)
			if hsn_code and not item.gst_hsn_code:
				item.gst_hsn_code = hsn_code
				item.save()
		else:
			frappe.get_doc({"doctype": "Item", **item_values}).insert()

	for batch_id, expiry in ((BATCH_1, add_days(nowdate(), 90)), (BATCH_2, add_days(nowdate(), 300))):
		if not frappe.db.exists("Batch", batch_id):
			frappe.get_doc(
				{"doctype": "Batch", "batch_id": batch_id, "item": BATCH_ITEM, "expiry_date": expiry}
			).insert()

	if not frappe.db.exists("Customer", CUSTOMER):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": CUSTOMER,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name") or "All Customer Groups",
				"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name") or "All Territories",
			}
		).insert()

	if not frappe.db.exists("Return Reason", REASON):
		frappe.get_doc(
			{"doctype": "Return Reason", "reason_name": REASON, "return_type": "Customer Return", "active": 1}
		).insert()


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
