# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from dk_returns.dk_returns.doctype.returns_settings.returns_settings import get_condition_warehouse_map
from dk_returns.utils.returns import (
	get_delivery_note_items,
	get_line_batches,
	get_returned_batch_qty_map,
	get_returned_qty_map,
)

# Fields that must not be copied from the mapped return row: batch/serial data is
# set again from the gate entry row, and the rest is per-document bookkeeping.
_RETURN_ROW_SKIP = {
	"name",
	"idx",
	"parent",
	"parentfield",
	"parenttype",
	"docstatus",
	"owner",
	"creation",
	"modified",
	"modified_by",
	"serial_and_batch_bundle",
	"rejected_serial_and_batch_bundle",
	"serial_no",
	"batch_no",
}


class ReturnGateEntry(Document):
	# ------------------------------------------------------------------ validate
	def validate(self):
		self._dn_items = None
		self.validate_delivery_note()
		self.validate_awb_number()
		self.set_target_warehouses()
		self.validate_items()
		self.validate_qty()
		self.set_status()

	def get_dn_items(self) -> dict:
		if self._dn_items is None:
			self._dn_items = {d.name: d for d in get_delivery_note_items(self.delivery_note)}
		return self._dn_items

	def validate_delivery_note(self):
		dn = frappe.db.get_value(
			"Delivery Note",
			self.delivery_note,
			["docstatus", "is_return", "company", "customer"],
			as_dict=True,
		)
		if not dn:
			frappe.throw(_("Delivery Note {0} does not exist.").format(self.delivery_note))
		if dn.docstatus != 1:
			frappe.throw(_("Delivery Note {0} must be submitted.").format(frappe.bold(self.delivery_note)))
		if dn.is_return:
			frappe.throw(
				_("Delivery Note {0} is itself a return. Pick the original delivery.").format(
					frappe.bold(self.delivery_note)
				)
			)
		if dn.company != self.company:
			frappe.throw(
				_("Delivery Note {0} belongs to company {1}, not {2}.").format(
					frappe.bold(self.delivery_note), frappe.bold(dn.company), frappe.bold(self.company)
				)
			)
		self.customer = dn.customer

	def validate_awb_number(self):
		self.awb_number = (self.awb_number or "").strip()
		duplicate = frappe.db.get_value(
			"Return Gate Entry",
			{"awb_number": self.awb_number, "docstatus": 1, "name": ("!=", self.name)},
			"name",
		)
		if duplicate:
			frappe.throw(
				_("AWB {0} is already on submitted Return Gate Entry {1}.").format(
					frappe.bold(self.awb_number), frappe.bold(duplicate)
				),
				title=_("Duplicate AWB"),
			)

	def set_target_warehouses(self):
		warehouse_map = get_condition_warehouse_map()
		for row in self.items:
			warehouse = warehouse_map.get(row.item_condition)
			if not warehouse:
				frappe.throw(
					_("Row {0}: no warehouse is set for condition {1} in Returns Settings.").format(
						row.idx, frappe.bold(row.item_condition)
					)
				)
			if frappe.db.get_value("Warehouse", warehouse, "company") != self.company:
				frappe.throw(
					_("Row {0}: warehouse {1} (from Returns Settings) does not belong to {2}.").format(
						row.idx, frappe.bold(warehouse), frappe.bold(self.company)
					)
				)
			row.target_warehouse = warehouse

	def validate_items(self):
		if not self.items:
			frappe.throw(_("Scan at least one item."))

		dn_items = self.get_dn_items()
		for row in self.items:
			if flt(row.qty) <= 0:
				frappe.throw(_("Row {0}: quantity must be more than zero.").format(row.idx))

			if not row.delivery_note_item:
				# Row added by hand instead of scanning: match the first line with this item.
				row.delivery_note_item = next(
					(d.name for d in dn_items.values() if d.item_code == row.item_code), None
				)

			line = dn_items.get(row.delivery_note_item)
			if not line or line.item_code != row.item_code:
				frappe.throw(
					_("Row {0}: {1} was not on Delivery Note {2}.").format(
						row.idx, frappe.bold(row.item_code), frappe.bold(self.delivery_note)
					)
				)

			row.rate = line.base_rate
			delivered_batches = get_line_batches(line)
			if delivered_batches:
				if not row.batch_no and len(delivered_batches) == 1:
					row.batch_no = next(iter(delivered_batches))
				if not row.batch_no:
					frappe.throw(_("Row {0}: select the batch for {1}.").format(row.idx, frappe.bold(row.item_code)))
				if row.batch_no not in delivered_batches:
					frappe.throw(
						_("Row {0}: batch {1} was not delivered on this line. Delivered: {2}.").format(
							row.idx, frappe.bold(row.batch_no), ", ".join(delivered_batches)
						),
						title=_("Wrong batch"),
					)
			elif row.batch_no:
				frappe.throw(
					_("Row {0}: {1} was delivered without a batch; clear the batch.").format(
						row.idx, frappe.bold(row.item_code)
					)
				)

	def validate_qty(self):
		dn_items = self.get_dn_items()
		qty_by_line = defaultdict(float)
		qty_by_batch = defaultdict(float)
		for row in self.items:
			qty_by_line[row.delivery_note_item] += flt(row.qty)
			if row.batch_no:
				qty_by_batch[(row.delivery_note_item, row.batch_no)] += flt(row.qty)

		already_returned = get_returned_qty_map(qty_by_line.keys())
		for line_name, qty in qty_by_line.items():
			line = dn_items[line_name]
			available = flt(line.qty) - flt(already_returned.get(line_name))
			if flt(qty, 6) > flt(available, 6):
				frappe.throw(
					_(
						"{0} (line {1}): returning {2} but only {3} can be returned "
						"(delivered {4}, already returned {5})."
					).format(
						frappe.bold(line.item_code),
						line.idx,
						qty,
						max(available, 0),
						line.qty,
						flt(already_returned.get(line_name)),
					),
					title=_("Over-return"),
				)

		already_returned_by_batch = get_returned_batch_qty_map(
			{line_name for line_name, _ in qty_by_batch}
		)
		for (line_name, batch_no), qty in qty_by_batch.items():
			line = dn_items[line_name]
			delivered = flt(get_line_batches(line).get(batch_no))
			already_returned = flt(already_returned_by_batch.get((line_name, batch_no)))
			available = delivered - already_returned
			if flt(qty, 6) > flt(available, 6):
				frappe.throw(
					_(
						"{0} batch {1} (line {2}): returning {3} but only {4} can be returned "
						"(delivered {5}, already returned {6})."
					).format(
						frappe.bold(line.item_code),
						frappe.bold(batch_no),
						line.idx,
						qty,
						max(available, 0),
						delivered,
						already_returned,
					),
					title=_("Over-return"),
				)

	def set_status(self):
		if self.docstatus == 0:
			self.status = "Received" if self.items else "Draft"

	# ------------------------------------------------------------------ submit
	def on_submit(self):
		# Runs inside the request's transaction: if anything below raises, the return
		# Delivery Note and this submit are rolled back together. No commits here.
		return_dn = self.make_return_delivery_note()
		self.db_set({"return_document": return_dn.name, "status": "Returned"})

	def make_return_delivery_note(self):
		from erpnext.controllers.sales_and_purchase_return import make_return_doc

		return_dn = make_return_doc("Delivery Note", self.delivery_note)
		mapped_rows = {d.dn_detail: d for d in return_dn.items}
		draft_bundles = {d.serial_and_batch_bundle for d in return_dn.items if d.serial_and_batch_bundle}

		return_dn.set("items", [])
		return_dn.set_warehouse = None
		for row in self.items:
			template = mapped_rows[row.delivery_note_item]
			values = {k: v for k, v in template.as_dict().items() if k not in _RETURN_ROW_SKIP}
			values.update(
				{
					"qty": -flt(row.qty),
					"warehouse": row.target_warehouse,
					"dn_detail": row.delivery_note_item,
					"use_serial_batch_fields": 1,
					"batch_no": row.batch_no or None,
				}
			)
			return_dn.append("items", values)

		if return_dn.meta.has_field("dk_return_gate_entry"):
			return_dn.dk_return_gate_entry = self.name
		return_dn.flags.ignore_permissions = True  # the gate entry permission controls this action
		return_dn.insert()
		return_dn.submit()

		# make_return_doc may have pre-built draft bundles for the rows we replaced.
		for bundle in draft_bundles:
			if frappe.db.get_value("Serial and Batch Bundle", bundle, "docstatus") == 0:
				frappe.delete_doc("Serial and Batch Bundle", bundle, ignore_permissions=True, force=True)

		return return_dn

	# ------------------------------------------------------------------ cancel
	def on_cancel(self):
		# Our docstatus is already 2 in the DB here, so the return DN's own back-link
		# check does not see this entry as a submitted document linking to it.
		if self.return_document:
			return_dn = frappe.get_doc("Delivery Note", self.return_document)
			if return_dn.docstatus == 1:
				return_dn.flags.ignore_permissions = True
				return_dn.flags.from_return_gate_entry = True
				try:
					return_dn.cancel()
				except Exception as e:
					frappe.local.message_log = []
					frappe.throw(
						_(
							"Cannot cancel: return Delivery Note {0} could not be cancelled. "
							"Its stock may already have moved or it may be invoiced. "
							"Cancel those documents first.<br><br>Reason: {1}"
						).format(frappe.bold(return_dn.name), frappe.utils.escape_html(str(e))),
						title=_("Return cannot be cancelled"),
					)
		self.db_set("status", "Cancelled")
