# Copyright (c) 2026, Dentalkart and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ReturnReason(Document):
	def validate(self):
		self.reason_name = (self.reason_name or "").strip()
