"""Quantity and batch helpers shared by the gate entry, the scan API and the Delivery Note hooks."""

from collections import defaultdict

import frappe
from frappe.utils import flt


def get_returned_qty_map(dn_details: list[str] | set[str]) -> dict[str, float]:
	"""Qty already returned per original Delivery Note Item (positive numbers).

	Counts every *submitted standard return* that points at the line:
	- return Delivery Notes (manual ones and the ones our gate entries create), via `dn_detail`
	- Credit Notes with Update Stock, via `Sales Invoice Item.dn_detail`

	Submitted gate entries are not added separately: each one already has a submitted
	return Delivery Note, so adding both would count the same return twice.
	"""
	dn_details = tuple(d for d in set(dn_details or ()) if d)
	if not dn_details:
		return {}

	returned: dict[str, float] = {}
	rows = frappe.db.sql(
		"""
		select dni.dn_detail, sum(-dni.qty)
		from `tabDelivery Note Item` dni
		inner join `tabDelivery Note` dn on dn.name = dni.parent
		where dn.docstatus = 1 and dn.is_return = 1 and dni.dn_detail in %(details)s
		group by dni.dn_detail
		""",
		{"details": dn_details},
	)
	rows += frappe.db.sql(
		"""
		select sii.dn_detail, sum(-sii.qty)
		from `tabSales Invoice Item` sii
		inner join `tabSales Invoice` si on si.name = sii.parent
		where si.docstatus = 1 and si.is_return = 1 and si.update_stock = 1
			and sii.dn_detail in %(details)s
		group by sii.dn_detail
		""",
		{"details": dn_details},
	)
	for dn_detail, qty in rows:
		returned[dn_detail] = returned.get(dn_detail, 0.0) + flt(qty)
	return returned


def get_returned_batch_qty_map(dn_details: list[str] | set[str]) -> dict[tuple[str, str], float]:
	"""Return submitted quantities by original Delivery Note Item and batch."""
	dn_details = tuple(d for d in set(dn_details or ()) if d)
	if not dn_details:
		return {}

	rows = frappe.db.sql(
		"""
		select return_item.dn_detail, return_item.batch_no, return_item.qty,
			return_item.stock_qty, return_item.serial_and_batch_bundle
		from `tabDelivery Note Item` return_item
		inner join `tabDelivery Note` return_dn on return_dn.name = return_item.parent
		where return_dn.docstatus = 1 and return_dn.is_return = 1
			and return_item.dn_detail in %(details)s
		union all
		select return_item.dn_detail, return_item.batch_no, return_item.qty,
			return_item.stock_qty, return_item.serial_and_batch_bundle
		from `tabSales Invoice Item` return_item
		inner join `tabSales Invoice` return_invoice on return_invoice.name = return_item.parent
		where return_invoice.docstatus = 1 and return_invoice.is_return = 1
			and return_invoice.update_stock = 1 and return_item.dn_detail in %(details)s
		""",
		{"details": dn_details},
		as_dict=True,
	)

	bundle_ids = list({row.serial_and_batch_bundle for row in rows if row.serial_and_batch_bundle})
	batch_entries = defaultdict(list)
	if bundle_ids:
		for entry in frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": ["in", bundle_ids]},
			fields=["parent", "batch_no", "qty"],
		):
			batch_entries[entry.parent].append(entry)

	returned = defaultdict(float)
	for row in rows:
		entries = batch_entries.get(row.serial_and_batch_bundle, [])
		if entries:
			for entry in entries:
				if entry.batch_no:
					returned[(row.dn_detail, entry.batch_no)] += abs(flt(entry.qty))
		elif row.batch_no:
			returned[(row.dn_detail, row.batch_no)] += abs(flt(row.stock_qty or row.qty))
	return dict(returned)


def get_line_batches(dn_item) -> dict[str, float]:
	"""Batches delivered on one Delivery Note Item -> qty (positive).

	v15 keeps batches in a Serial and Batch Bundle; older or "use serial/batch fields"
	rows may only have `batch_no`. Handle both. Empty dict = non-batch item.
	"""
	batches: dict[str, float] = {}
	if dn_item.get("serial_and_batch_bundle"):
		for row in frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": dn_item.serial_and_batch_bundle},
			fields=["batch_no", "qty"],
		):
			if row.batch_no:
				batches[row.batch_no] = batches.get(row.batch_no, 0.0) + abs(flt(row.qty))
	if not batches and dn_item.get("batch_no"):
		batches[dn_item.batch_no] = abs(flt(dn_item.get("stock_qty") or dn_item.get("qty")))
	return batches


DN_ITEM_FIELDS = [
	"name",
	"idx",
	"item_code",
	"item_name",
	"qty",
	"stock_qty",
	"batch_no",
	"serial_and_batch_bundle",
	"base_rate",
]


def get_delivery_note_items(delivery_note: str, item_code: str | None = None) -> list:
	filters = {"parent": delivery_note, "parenttype": "Delivery Note"}
	if item_code:
		filters["item_code"] = item_code
	return frappe.get_all("Delivery Note Item", filters=filters, fields=DN_ITEM_FIELDS, order_by="idx asc")


def update_dn_returned_qty(delivery_note: str) -> None:
	"""Refresh the custom `dk_returned_qty` fields on the original Delivery Note."""
	if not frappe.get_meta("Delivery Note Item").has_field("dk_returned_qty"):
		return

	lines = frappe.get_all("Delivery Note Item", filters={"parent": delivery_note}, pluck="name")
	returned = get_returned_qty_map(lines)
	total = 0.0
	for line in lines:
		qty = flt(returned.get(line))
		total += qty
		frappe.db.set_value("Delivery Note Item", line, "dk_returned_qty", qty, update_modified=False)

	if frappe.get_meta("Delivery Note").has_field("dk_returned_qty"):
		frappe.db.set_value("Delivery Note", delivery_note, "dk_returned_qty", total, update_modified=False)
