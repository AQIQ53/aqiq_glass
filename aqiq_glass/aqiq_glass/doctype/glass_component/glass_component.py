from frappe.model.document import Document


class GlassComponent(Document):
	def validate(self):
		if self.charge_basis == "Per Piece":
			self.rate_unit = None
