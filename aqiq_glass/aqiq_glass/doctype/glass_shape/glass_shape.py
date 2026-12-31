import frappe
from frappe import _
from frappe.model.document import Document

from aqiq_glass.shapes import evaluate


class GlassShape(Document):
	def validate(self):
		for field in ("perimeter_formula", "area_formula"):
			formula = self.get(field)
			if formula and not evaluate(formula, 2, 1) > 0:
				frappe.throw(
					_(
						"{0} must give a result above zero. For a height of 2 and a width of 1 it does not."
					).format(_(self.meta.get_label(field)))
				)
