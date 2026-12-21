frappe.listview_settings["Return Gate Entry"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colors = { Draft: "red", Received: "orange", Returned: "green", Cancelled: "gray" };
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},
};
