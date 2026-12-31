import frappe
from frappe.model.document import Document

from aqiq_glass.setup import set_fields_visibility


class GlassSettings(Document):
	def on_update(self):
		set_fields_visibility(self.enabled)
		# every open session reads the switch from its boot data
		frappe.clear_cache()
