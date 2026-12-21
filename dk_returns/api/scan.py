import frappe
from frappe import _
from frappe.utils import flt

from dk_returns.utils.returns import get_delivery_note_items, get_line_batches, get_returned_qty_map


@frappe.whitelist()
def scan_item(barcode: str, delivery_note: str) -> dict:
	"""One call per scan: barcode -> item -> matching line on the Delivery Note.

	Returns the line to fill or increment on the client. Raises (red message) if the
	barcode is unknown or the item was not on this delivery.
	"""
	barcode = (barcode or "").strip()
	if not barcode:
		frappe.throw(_("Nothing scanned."))
	if not delivery_note:
		frappe.throw(_("Select the Delivery Note before scanning."))

	frappe.has_permission("Delivery Note", "read", delivery_note, throw=True)

	item_code = frappe.db.get_value("Item Barcode", {"barcode": barcode}, "parent")
	if not item_code:
		frappe.throw(_("No item has the barcode {0}.").format(frappe.bold(barcode)), title=_("Unknown barcode"))

	lines = get_delivery_note_items(delivery_note, item_code)
	if not lines:
		frappe.throw(
			_("{0} was not on Delivery Note {1}. Do not add it to this entry.").format(
				frappe.bold(item_code), frappe.bold(delivery_note)
			),
			title=_("Wrong item"),
		)

	returned = get_returned_qty_map([d.name for d in lines])
	# Prefer the first line that still has something left to return.
	line = next((d for d in lines if flt(d.qty) - flt(returned.get(d.name)) > 0), lines[0])
	remaining = flt(line.qty) - flt(returned.get(line.name))
	batches = get_line_batches(line)

	return {
		"item_code": line.item_code,
		"item_name": line.item_name,
		"delivery_note_item": line.name,
		"batch_no": next(iter(batches), None),
		"rate": line.base_rate,
		"remaining_qty": remaining,
	}
