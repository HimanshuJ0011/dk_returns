// Copyright (c) 2026, Dentalkart and contributors
// For license information, please see license.txt

frappe.query_reports["Returns by Reason and Condition"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "return_reason", label: __("Return Reason"), fieldtype: "Link", options: "Return Reason" },
	],
};
