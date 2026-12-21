# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_days, getdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"label": _("Reason"), "fieldname": "return_reason", "fieldtype": "Link", "options": "Return Reason", "width": 220},
		{"label": _("Condition"), "fieldname": "item_condition", "fieldtype": "Data", "width": 120},
		{"label": _("Entries"), "fieldname": "entries", "fieldtype": "Int", "width": 90},
		{"label": _("Units"), "fieldname": "units", "fieldtype": "Float", "width": 90},
		{"label": _("Value (original selling rate)"), "fieldname": "value", "fieldtype": "Currency", "width": 180},
	]


def get_data(filters):
	conditions = ["rge.docstatus = 1"]
	values = {}
	if filters.from_date:
		conditions.append("rge.received_on >= %(from_date)s")
		values["from_date"] = getdate(filters.from_date)
	if filters.to_date:
		conditions.append("rge.received_on < %(to_date)s")
		values["to_date"] = add_days(getdate(filters.to_date), 1)
	if filters.customer:
		conditions.append("rge.customer = %(customer)s")
		values["customer"] = filters.customer
	if filters.return_reason:
		conditions.append("rge.return_reason = %(return_reason)s")
		values["return_reason"] = filters.return_reason

	return frappe.db.sql(
		f"""
		select
			rge.return_reason,
			item.item_condition,
			count(distinct rge.name) as entries,
			sum(item.qty) as units,
			sum(item.qty * coalesce(dni.base_rate, item.rate, 0)) as value
		from `tabReturn Gate Entry` rge
		inner join `tabReturn Gate Entry Item` item
			on item.parent = rge.name and item.parenttype = 'Return Gate Entry'
		left join `tabDelivery Note Item` dni on dni.name = item.delivery_note_item
		where {" and ".join(conditions)}
		group by rge.return_reason, item.item_condition
		order by rge.return_reason, item.item_condition
		""",
		values,
		as_dict=True,
	)
