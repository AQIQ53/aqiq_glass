"""Perimeter and area of a glass shape, from the formulas in its Glass Shape master."""

import math

import frappe
from frappe import _
from frappe.utils import escape_html, flt

RECTANGLE = "Rectangle"
OVAL_PERIMETER = "pi * (3 * (height + width) / 2 - sqrt((3 * height + width) / 2 * (height + 3 * width) / 2))"

# Name, perimeter formula and what the height and width stand for. The area is that of the enclosing rectangle.
DEFAULT_SHAPES = (
	(RECTANGLE, "2 * (height + width)", "All four sides."),
	("Circle", "pi * max(height, width)", "Enter the diameter as both height and width."),
	("Oval", OVAL_PERIMETER, "Enter the full height and the full width."),
	("Half Circle", "width + pi * width / 2", "Width is the flat side. Height is half of the width."),
	("Right Triangle", "height + width + sqrt(height**2 + width**2)", "One square corner."),
	("Isosceles Triangle", "width + 2 * sqrt(height**2 + (width / 2)**2)", "Width is the base."),
	(
		"Arched Top",
		"width + 2 * max(height - width / 2, 0) + pi * width / 2",
		"Rectangle with a half-round top. Enter the full height.",
	),
)


def add_default_shapes():
	"""Only into an empty list, so that shapes the user removed or renamed do not come back."""
	if frappe.db.count("Glass Shape"):
		return
	for name, formula, description in DEFAULT_SHAPES:
		frappe.get_doc(
			{
				"doctype": "Glass Shape",
				"shape_name": name,
				"perimeter_formula": formula,
				"description": description,
			}
		).insert(ignore_permissions=True)


def get_perimeter(shape, height, width):
	formula = frappe.get_cached_value("Glass Shape", shape, "perimeter_formula") if shape else None
	return evaluate(formula, height, width) if formula else 2 * (height + width)


def get_area(shape, height, width):
	formula = frappe.get_cached_value("Glass Shape", shape, "area_formula") if shape else None
	return evaluate(formula, height, width) if formula else height * width


def evaluate(formula, height, width):
	names = {"pi": math.pi, "sqrt": math.sqrt, "max": max, "min": min}
	try:
		result = flt(frappe.safe_eval(formula, names, {"height": flt(height), "width": flt(width)}))
	except Exception as e:  # noqa: BLE001 - anything can go wrong in a typed formula
		frappe.throw(
			_("The formula {0} cannot be calculated: {1}").format(
				frappe.bold(escape_html(formula)), escape_html(str(e))
			),
			title=_("Glass Shape"),
		)
	return max(result, 0)
