import frappe
from frappe import _
from frappe.model.document import Document

from aqiq_glass.glass import PER_PIECE, get_rate_units


class GlassComponent(Document):
	def validate(self):
		if self.charge_basis == PER_PIECE:
			self.rate_unit = None
			return
		units = get_rate_units(self.charge_basis)
		if self.rate_unit not in units:
			frappe.throw(
				_("A {0} rate must be per {1}.").format(
					_(self.charge_basis), _(" or ").join(frappe.bold(_(unit)) for unit in units)
				),
				title=_("Rate Unit"),
			)
