// Copyright (c) 2026, Dentalkart and contributors
// For license information, please see license.txt

frappe.ui.form.on("Return Gate Entry", {
	setup(frm) {
		frm.set_query("delivery_note", () => ({
			filters: { docstatus: 1, is_return: 0, company: frm.doc.company },
		}));
		frm.set_query("return_reason", () => ({ filters: { active: 1 } }));
		frm.set_query("batch_no", "items", (doc, cdt, cdn) => ({
			filters: { item: locals[cdt][cdn].item_code },
		}));
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.company) {
			frm.set_value("company", frappe.defaults.get_user_default("Company"));
		}
		frappe
			.xcall("dk_returns.dk_returns.doctype.returns_settings.returns_settings.get_warehouse_map")
			.then((map) => (frm.dk_warehouse_map = map || {}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			setTimeout(() => frm.fields_dict.scan_barcode?.$input?.focus(), 300);
		}
		if (frm.doc.return_document) {
			frm.add_custom_button(__("Return Delivery Note"), () =>
				frappe.set_route("Form", "Delivery Note", frm.doc.return_document)
			, __("View"));
		}
	},

	scan_barcode(frm) {
		const barcode = (frm.doc.scan_barcode || "").trim();
		if (!barcode) return;

		if (!frm.doc.delivery_note) {
			frappe.msgprint({ message: __("Select the Delivery Note first."), indicator: "red" });
			frm.set_value("scan_barcode", "");
			return;
		}

		const started = performance.now();
		frappe.call({
			method: "dk_returns.api.scan.scan_item",
			args: { barcode, delivery_note: frm.doc.delivery_note },
			callback(r) {
				const ms = Math.round(performance.now() - started);
				console.log(`[dk_returns] scan ${barcode}: ${ms} ms`);
				if (r.message) add_scanned_item(frm, r.message, ms);
			},
			always() {
				frm.set_value("scan_barcode", "");
				frm.fields_dict.scan_barcode?.$input?.focus();
			},
		});
	},
});

frappe.ui.form.on("Return Gate Entry Item", {
	item_condition(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const warehouse = (frm.dk_warehouse_map || {})[row.item_condition];
		frappe.model.set_value(cdt, cdn, "target_warehouse", warehouse || "");
	},
});

function add_scanned_item(frm, d, ms) {
	let row = (frm.doc.items || []).find(
		(r) =>
			r.delivery_note_item === d.delivery_note_item &&
			r.item_code === d.item_code &&
			(r.batch_no || "") === (d.batch_no || "")
	);

	if (row) {
		frappe.model.set_value(row.doctype, row.name, "qty", flt(row.qty) + 1);
	} else {
		row = frm.add_child("items", {
			item_code: d.item_code,
			item_name: d.item_name,
			batch_no: d.batch_no,
			qty: 1,
			item_condition: "Good",
			target_warehouse: (frm.dk_warehouse_map || {}).Good,
			delivery_note_item: d.delivery_note_item,
			rate: d.rate,
		});
		// Let other scripts (e.g. the "lock Delivery Note" client script) react as if a row was added.
		frm.script_manager.trigger("items_add", row.doctype, row.name);
	}
	frm.refresh_field("items");

	const scanned = (frm.doc.items || [])
		.filter((r) => r.delivery_note_item === d.delivery_note_item)
		.reduce((sum, r) => sum + flt(r.qty), 0);
	if (scanned > d.remaining_qty) {
		frappe.show_alert({
			message: __("{0}: {1} scanned but only {2} can be returned.", [d.item_code, scanned, d.remaining_qty]),
			indicator: "orange",
		});
	} else {
		frappe.show_alert({ message: __("{0} +1 ({1} ms)", [d.item_code, ms]), indicator: "green" }, 2);
	}
}
