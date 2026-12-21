# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_years, flt, getdate, nowdate

from dk_returns.api.scan import scan_item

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
	for item_code, has_batch, barcode in (
		(BATCH_ITEM, 1, "8901234500017"),
		(PLAIN_ITEM, 0, "8901234500024"),
		(OTHER_ITEM, 0, "8901234500031"),
	):
		if not frappe.db.exists("Item", item_code):
			frappe.get_doc(
				{
					"doctype": "Item",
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
			).insert()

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
