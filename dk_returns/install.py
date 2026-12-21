import frappe
from frappe.permissions import add_permission, update_permission_property

ROLE = "Returns Executive"
# Read access the executive needs to scan against deliveries and pick links.
READ_DOCTYPES = ["Delivery Note", "Item", "Batch", "Customer", "Warehouse"]
DEFAULT_WAREHOUSES = {
	"good_warehouse": "Returns QC Hold",
	"damaged_warehouse": "Damaged",
	"expired_warehouse": "Expired",
	"wrong_item_warehouse": "Returns QC Hold",
}


def before_install():
	# Doctype permissions reference this role, so it must exist before doctypes sync.
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(ignore_permissions=True)


def after_install():
	for doctype in READ_DOCTYPES:
		# add_permission copies the standard perms to Custom DocPerm first, so nothing is lost.
		add_permission(doctype, ROLE, 0)
		update_permission_property(doctype, ROLE, 0, "read", 1)

	# v15 batches live in Serial and Batch Bundles; this lets our code set batch_no on rows.
	frappe.db.set_single_value("Stock Settings", "use_serial_batch_fields", 1)

	set_default_warehouses()


def set_default_warehouses():
	"""Best effort: map conditions to warehouses with the expected names in the default company."""
	company = frappe.defaults.get_global_default("company")
	if not company:
		return
	settings = frappe.get_single("Returns Settings")
	changed = False
	for fieldname, warehouse_name in DEFAULT_WAREHOUSES.items():
		if settings.get(fieldname):
			continue
		warehouse = frappe.db.get_value(
			"Warehouse", {"warehouse_name": warehouse_name, "company": company, "is_group": 0}, "name"
		)
		if warehouse:
			settings.set(fieldname, warehouse)
			changed = True
	if changed:
		settings.flags.ignore_permissions = True
		settings.save()
