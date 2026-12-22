app_name = "dk_returns"
app_title = "DK Returns"
app_publisher = "Dentalkart"
app_description = "Returns Gate Entry for ERPNext v15"
app_email = "dev@example.com"
app_license = "mit"
required_apps = ["erpnext"]

before_install = "dk_returns.install.before_install"
after_install = "dk_returns.install.after_install"

doc_events = {
	"Delivery Note": {
		"before_cancel": "dk_returns.overrides.delivery_note.block_delivery_note_cancel",
		"on_submit": "dk_returns.overrides.delivery_note.update_returned_qty",
		"on_cancel": "dk_returns.overrides.delivery_note.on_cancel",
	}
}

jinja = {
	"methods": ["dk_returns.utils.print_utils.barcode_data_uri"],
}

fixtures = [
	{"dt": "Custom Field", "filters": [["module", "=", "DK Returns"]]},
	{"dt": "Print Format", "filters": [["name", "=", "Return Receipt"]]},
	{"dt": "Number Card", "filters": [["name", "=", "Gate Entries Received Today"]]},
	{"dt": "Workspace", "filters": [["name", "=", "Returns"]]},
	{"dt": "Client Script", "filters": [["name", "=", "Return Gate Entry - Lock Delivery Note"]]},
	{"dt": "Return Reason"},
]
