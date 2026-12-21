# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

# Condition (as recorded on Return Gate Entry Item) -> field on Returns Settings.
# Only field names live here; the warehouses themselves are configuration.
CONDITION_FIELD_MAP = {
	"Good": "good_warehouse",
	"Damaged": "damaged_warehouse",
	"Expired": "expired_warehouse",
	"Wrong item": "wrong_item_warehouse",
}


class ReturnsSettings(Document):
	def validate(self):
		for condition, fieldname in CONDITION_FIELD_MAP.items():
			warehouse = self.get(fieldname)
			if warehouse and frappe.db.get_value("Warehouse", warehouse, "is_group"):
				frappe.throw(
					_("Warehouse {0} for condition {1} is a group warehouse. Pick a leaf warehouse.").format(
						frappe.bold(warehouse), frappe.bold(condition)
					)
				)


def get_condition_warehouse_map() -> dict[str, str | None]:
	settings = frappe.get_cached_doc("Returns Settings")
	return {condition: settings.get(fieldname) for condition, fieldname in CONDITION_FIELD_MAP.items()}


@frappe.whitelist()
def get_warehouse_map() -> dict[str, str | None]:
	"""Used by the gate entry form to show the target warehouse as soon as a condition is picked."""
	return get_condition_warehouse_map()
