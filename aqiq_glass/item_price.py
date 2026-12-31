"""Keep ERPNext from saving a glass selling rate as the item's price.

With "Auto Insert Item Price If Missing" on in Stock Settings (the default), ERPNext creates an Item Price from the
rate of the first sales row. A glass rate already includes the components, so the next row would take it as
the base glass rate and charge the components twice. ERPNext has no hook for this, so the function is wrapped.
"""

import functools

import frappe


def protect_glass_prices():
	"""Runs before each request, job and glass save. The wrapping itself is done once per process."""
	from erpnext.stock import get_item_details

	original = get_item_details.insert_item_price
	if getattr(original, "skips_glass_items", False):
		return

	@functools.wraps(original)
	def insert_item_price(ctx, *args, **kwargs):
		if is_active_glass_item(ctx.get("item_code")):
			return None
		return original(ctx, *args, **kwargs)

	insert_item_price.skips_glass_items = True
	get_item_details.insert_item_price = insert_item_price


def is_active_glass_item(item_code):
	# One process can serve several sites, and some may not have this app
	if not item_code or "aqiq_glass" not in frappe.get_installed_apps():
		return False
	from aqiq_glass.glass import is_enabled

	return is_enabled() and bool(frappe.get_cached_value("Item", item_code, "is_glass_item"))
