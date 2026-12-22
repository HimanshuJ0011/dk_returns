import frappe
from frappe import _

from dk_returns.utils.returns import update_dn_returned_qty


def block_delivery_note_cancel(doc, method=None):
	if not doc.is_return:
		entry = frappe.db.get_value(
			"Return Gate Entry", {"delivery_note": doc.name, "docstatus": 1}, "name"
		)
		if entry:
			frappe.throw(
				_("Delivery Note {0} has submitted Return Gate Entry {1} against it. Cancel the gate entry first.").format(
					frappe.bold(doc.name), frappe.bold(entry)
				),
				title=_("Cannot cancel"),
			)
	elif not doc.flags.from_return_gate_entry:
		entry = frappe.db.get_value(
			"Return Gate Entry", {"return_document": doc.name, "docstatus": 1}, "name"
		)
		if entry:
			frappe.throw(
				_("This return was created by Return Gate Entry {0}. Cancel the gate entry instead.").format(
					frappe.bold(entry)
				),
				title=_("Cannot cancel"),
			)


def on_cancel(doc, method=None):
	block_delivery_note_cancel(doc, method)
	update_returned_qty(doc, method)


def update_returned_qty(doc, method=None):
	if doc.is_return and doc.return_against:
		update_dn_returned_qty(doc.return_against)
