import json
import math

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, today

from aqiq_glass.glass import SQFT, SQM, calculate, get_component, round_up
from aqiq_glass.printing import get_glass_print_lines


class TestGlass(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		company = frappe.db.get_value("Company", {}, "name")
		cls.company = company
		cls.currency = frappe.db.get_value("Company", company, "default_currency")
		cls.warehouse = frappe.db.get_value("Warehouse", {"company": company, "is_group": 0}, "name")
		cls.price_list = frappe.db.get_value("Price List", {"selling": 1, "enabled": 1}, "name")
		cls.customer = cls.make("Customer", {"customer_name": "_Glass Customer"})
		cls.make(
			"Glass Component", component_name="_Tempering", charge_basis="Per Area", rate=500, rate_unit=SQM
		)
		cls.make("Glass Component", component_name="_Hole", charge_basis="Per Piece", rate=100)
		cls.item = cls.make(
			"Item",
			item_code="_Glass 6mm",
			item_group="All Item Groups",
			stock_uom=SQM,
			is_stock_item=0,
			is_glass_item=1,
			glass_components=[{"component": "_Tempering", "qty": 1}],
		)
		cls.make("Item Price", item_code=cls.item, price_list=cls.price_list, price_list_rate=2000, uom=SQM)

	@classmethod
	def make(cls, doctype, values=None, **kwargs):
		return frappe.get_doc({"doctype": doctype, **(values or {}), **kwargs}).insert().name

	def setUp(self):
		self.configure()

	def configure(self, enabled=1, pricing_unit=SQM, dimension_unit="mm", **other):
		settings = frappe.get_single("Glass Settings")
		settings.update(
			{
				"enabled": enabled,
				"pricing_unit": pricing_unit,
				"dimension_unit": dimension_unit,
				"rounding_step": 0,
				"rounding_unit": "mm",
				"hide_component_prices": 0,
				**other,
			}
		)
		settings.save()

	def new_doc(self, doctype="Quotation", item=None, **row):
		values = {"item_code": self.item, "glass_height": 2000, "glass_width": 1000, "glass_pcs": 5}
		values.update(row)
		doc = frappe.new_doc(doctype)
		doc.update(
			{"company": self.company, "currency": self.currency, "selling_price_list": self.price_list}
		)
		if doctype == "Quotation":
			doc.update({"quotation_to": "Customer", "party_name": self.customer})
		else:
			doc.update({"customer": self.customer, "delivery_date": add_days(today(), 7)})
		doc.append("items", values)
		return doc

	def test_qty_and_price_per_square_meter(self):
		doc = self.new_doc().insert()
		row = doc.items[0]
		self.assertEqual((row.uom, row.qty, row.conversion_factor), (SQM, 10, 1))
		self.assertEqual((row.glass_base_rate, row.glass_component_rate, row.rate), (2000, 500, 2500))
		self.assertEqual(row.amount, 25000)
		self.assertEqual(row.glass_build_up, "2000 x 1000 mm, 5 pcs: _Tempering")

	def test_price_per_square_foot(self):
		self.configure(pricing_unit=SQFT)
		row = self.new_doc().insert().items[0]
		self.assertEqual(row.uom, SQFT)
		self.assertEqual(row.qty, 107.64)  # 21.528 per piece x 5
		self.assertAlmostEqual(row.rate, 2500 * 0.09290304, delta=0.02)
		self.assertAlmostEqual(row.stock_qty, 10, places=2)
		self.assertAlmostEqual(row.amount, 25000, delta=5)

	def test_inches(self):
		self.configure(pricing_unit=SQFT, dimension_unit="inch")
		row = self.new_doc(glass_height=36, glass_width=24, glass_pcs=3).insert().items[0]
		self.assertEqual(row.qty, 18)

	def test_components_changed_on_the_row(self):
		doc = self.new_doc().insert()
		row = doc.items[0]
		lines = json.loads(row.glass_components)
		lines.append(
			{"component": "_Hole", "description": "Hole", "charge_basis": "Per Piece", "qty": 4, "rate": 100}
		)
		lines.append({"description": "Custom film", "charge_basis": "Per Area", "qty": 1, "rate": 50})
		row.glass_components = json.dumps(lines)
		doc.save()
		# 4 holes x 100 over 2 m2 = 200 per m2
		self.assertEqual(doc.items[0].rate, 2000 + 500 + 200 + 50)
		self.assertEqual(
			doc.items[0].glass_build_up, "2000 x 1000 mm, 5 pcs: _Tempering + 4 x Hole + Custom film"
		)
		doc.items[0].glass_components = "[]"
		doc.save()
		self.assertEqual(doc.items[0].rate, 2000)

	def test_per_piece_charge_is_added_for_every_piece(self):
		line = {"description": "Hole", "charge_basis": "Per Piece", "qty": 4, "rate": 150}
		for pcs in (1, 5, 12):
			row = self.new_doc(glass_pcs=pcs, glass_base_rate=0, glass_components=json.dumps([line])).insert()
			row = row.items[0]
			self.assertAlmostEqual(row.amount - row.glass_base_rate * row.qty, 4 * 150 * pcs, places=2)

	def test_perimeter_charge(self):
		line = {
			"description": "Polishing",
			"charge_basis": "Per Perimeter",
			"qty": 1,
			"rate": 100,
			"unit": "Meter",
		}
		doc = self.new_doc(glass_components=json.dumps([line])).insert()
		row = doc.items[0]
		# 2 x (2 m + 1 m) = 6 m a piece, x 100 x 5 pieces = 3000
		self.assertEqual((row.glass_perimeter_per_piece, row.amount), (6, 20000 + 3000))
		# the same area with a longer perimeter: 2 x (4 + 0.5) = 9 m
		row.glass_height, row.glass_width = 4000, 500
		doc.save()
		self.assertEqual((doc.items[0].qty, doc.items[0].amount), (10, 20000 + 4500))

	def test_perimeter_charge_in_feet(self):
		self.make(
			"Glass Component",
			component_name="_Edge",
			charge_basis="Per Perimeter",
			rate=100,
			rate_unit="Meter",
		)
		self.configure(pricing_unit=SQFT)
		values = get_component("_Edge", SQFT)
		self.assertEqual((values["unit"], values["rate"]), ("Foot", 30.48))
		row = self.new_doc(glass_components=json.dumps([values])).insert().items[0]
		self.assertAlmostEqual(row.glass_perimeter_per_piece, 19.685, places=3)
		self.assertAlmostEqual(row.glass_component_rate * row.qty, 3000, delta=1)

	def test_component_unit_must_match_its_charge(self):
		for basis, unit in (("Per Perimeter", SQM), ("Per Area", "Meter")):
			self.assertRaises(
				frappe.ValidationError,
				self.make,
				"Glass Component",
				component_name="_Bad",
				charge_basis=basis,
				rate_unit=unit,
			)

	def test_glass_rate_is_never_saved_as_the_item_price(self):
		stock_settings = {"auto_insert_price_list_rate_if_missing": 1, "update_existing_price_list_rate": 1}
		for field, value in stock_settings.items():
			frappe.db.set_single_value("Stock Settings", field, value)
		frappe.clear_document_cache("Stock Settings", "Stock Settings")
		common = {"item_group": "All Item Groups", "is_stock_item": 0}
		unpriced = self.make(
			"Item",
			common,
			item_code="_Glass Unit",
			stock_uom=SQM,
			is_glass_item=1,
			glass_components=[{"component": "_Tempering", "qty": 2}],
		)
		for _attempt in range(3):
			doc = self.new_doc(item_code=unpriced).insert()
			doc.save()
			self.assertEqual((doc.items[0].glass_base_rate, doc.items[0].rate), (0, 1000))
		self.assertFalse(frappe.db.exists("Item Price", {"item_code": unpriced}))

		doc = self.new_doc().insert()
		doc.save()
		self.assertEqual(frappe.db.get_value("Item Price", {"item_code": self.item}, "price_list_rate"), 2000)

		# other items still follow the ERPNext setting
		plain = self.make("Item", common, item_code="_Plain", stock_uom="Nos")
		doc = self.new_doc()
		doc.items = []
		doc.append("items", {"item_code": plain, "qty": 1, "rate": 70})
		doc.insert()
		self.assertEqual(frappe.db.get_value("Item Price", {"item_code": plain}, "price_list_rate"), 70)

	def test_size_rounded_up_to_a_step(self):
		self.configure(pricing_unit=SQFT, rounding_step=152.4)
		components = [
			{"description": "Big Holes", "charge_basis": "Per Piece", "qty": 2, "rate": 100},
			{"description": "Off Cut", "charge_basis": "Per Piece", "qty": 4, "rate": 300},
			{
				"description": "As per template",
				"charge_basis": "Per Area",
				"qty": 1,
				"rate": 40,
				"unit": SQFT,
			},
		]
		doc = self.new_doc(
			glass_height=2030,
			glass_width=920,
			glass_pcs=1,
			glass_base_rate=320,
			glass_components=json.dumps(components),
		).insert()
		row = doc.items[0]
		self.assertEqual((row.qty, row.rate, row.amount), (24.5, 417.14, 10219.93))
		self.assertEqual(row.glass_charged_size, "2133.6 x 1066.8 mm")
		self.assertAlmostEqual(row.glass_perimeter_per_piece, 2 * 2.95 / 0.3048, places=2)
		row.glass_height = 1770
		doc.save()
		self.assertEqual(doc.items[0].qty, 21)

		# 36 inches is already on a step, and saved rows keep their rounding when the setting changes
		self.configure(pricing_unit=SQFT, dimension_unit="inch", rounding_step=6, rounding_unit="inch")
		row = self.new_doc(glass_height=36, glass_width=24, glass_pcs=1).insert().items[0]
		self.assertEqual(row.qty, 6)
		self.configure(pricing_unit=SQFT)
		doc.reload()
		doc.save()
		self.assertEqual(doc.items[0].qty, 21)
		self.assertAlmostEqual(self.new_doc(glass_pcs=1).insert().items[0].qty, 21.528, places=3)

	def test_size_rounded_up_to_a_centimeter(self):
		self.configure(rounding_step=1, rounding_unit="cm")
		row = self.new_doc(glass_height=2034, glass_width=923, glass_pcs=1).insert().items[0]
		self.assertEqual((row.glass_charged_size, row.qty), ("2040 x 930 mm", 1.897))
		self.assertAlmostEqual(row.glass_perimeter_per_piece, 5.914, places=3)
		row = self.new_doc(glass_height=2030, glass_width=920, glass_pcs=1).insert().items[0]
		self.assertEqual((row.glass_charged_size, row.qty), ("2030 x 920 mm", 1.868))
		# every whole centimeter stays as it is
		for cm in range(1, 400):
			self.assertAlmostEqual(round_up(cm * 10 * 0.001, 0.01), cm / 100, places=9)

	def test_shape_sets_the_perimeter(self):
		line = {
			"description": "Polishing",
			"charge_basis": "Per Perimeter",
			"qty": 1,
			"rate": 100,
			"unit": "Meter",
		}
		expected = {
			"Rectangle": 6,
			"Oval": 4.844,
			"Right Triangle": 3 + 5**0.5,
			"Isosceles Triangle": 1 + 2 * (4 + 0.25) ** 0.5,
			"Arched Top": 1 + 2 * 1.5 + math.pi / 2,
		}
		for shape, perimeter in expected.items():
			row = self.new_doc(glass_shape=shape, glass_components=json.dumps([line])).insert().items[0]
			self.assertAlmostEqual(row.glass_perimeter_per_piece, perimeter, places=2, msg=shape)
			self.assertEqual(row.qty, 10)
			self.assertAlmostEqual(row.glass_component_rate * row.qty, perimeter * 100 * 5, delta=0.5)
		for shape, height, perimeter in (("Circle", 1000, math.pi), ("Oval", 1000, math.pi)):
			row = self.new_doc(glass_shape=shape, glass_height=height).insert().items[0]
			self.assertAlmostEqual(row.glass_perimeter_per_piece, perimeter, places=2)
		row = self.new_doc(glass_shape="Half Circle", glass_height=500).insert().items[0]
		self.assertAlmostEqual(row.glass_perimeter_per_piece, 1 + math.pi / 2, places=2)

	def test_shape_defaults_and_own_formulas(self):
		shape = self.make(
			"Glass Shape",
			shape_name="_Diamond",
			perimeter_formula="4 * sqrt((height / 2)**2 + (width / 2)**2)",
			area_formula="height * width / 2",
		)
		item = self.make(
			"Item",
			item_code="_Glass Diamond",
			item_group="All Item Groups",
			stock_uom=SQM,
			is_stock_item=0,
			is_glass_item=1,
			glass_shape=shape,
		)
		doc = self.new_doc(item_code=item).insert()
		row = doc.items[0]
		self.assertEqual((row.glass_shape, row.glass_area_per_piece), (shape, 1))
		self.assertAlmostEqual(row.glass_perimeter_per_piece, 2 * 5**0.5, places=2)
		self.assertEqual(self.new_doc().insert().items[0].glass_shape, "Rectangle")

		# a saved row keeps its size when the master changes, until the row itself is changed
		master = frappe.get_doc("Glass Shape", shape)
		master.area_formula = None
		master.save()
		doc.save()
		self.assertEqual(doc.items[0].glass_area_per_piece, 1)
		doc.items[0].glass_height = 3000
		doc.save()
		self.assertEqual(doc.items[0].glass_area_per_piece, 3)

		for bad in ("height +", "0 * height", "depth * 2", "__import__('os')", "height.__class__"):
			self.assertRaises(
				frappe.ValidationError, self.make, "Glass Shape", shape_name="_Bad", perimeter_formula=bad
			)
			self.assertFalse(frappe.db.exists("Glass Shape", "_Bad"))

	def test_print_formats(self):
		components = [
			{"description": "Tempering", "charge_basis": "Per Area", "qty": 1, "rate": 987, "unit": SQM},
			{"description": "Hole <b>", "charge_basis": "Per Piece", "qty": 4, "rate": 11},
			{"description": "Edge", "charge_basis": "Per Perimeter", "qty": 1, "rate": 10, "unit": "Meter"},
		]
		for doctype in ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice"):
			doc = self.new_doc(doctype, glass_components=json.dumps(components), discount_percentage=10)
			doc.insert()
			row = doc.items[0]
			lines = get_glass_print_lines(doc, row)
			self.assertEqual(
				[(d.description, d.qty, d.amount) for d in lines[1:4]],
				[("Tempering", 10, 9870), ("Hole <b>", 20, 220), ("Edge", 30, 300)],
			)
			self.assertEqual((lines[0].qty, lines[0].rate), (10, 2000))
			self.assertAlmostEqual(sum(d.amount for d in lines), row.amount, delta=0.1)
			html = frappe.get_print(doctype, doc.name, print_format=f"Glass {doctype}")
			self.assertIn("* Hole &lt;b&gt;", html)
			self.assertIn("<td>m²</td>", html)
			self.assertIn("987.00", html)
			self.configure(hide_component_prices=1)
			html = frappe.get_print(doctype, doc.name, print_format=f"Glass {doctype}")
			self.assertIn("* Tempering", html)
			self.assertNotIn("987.00", html)
			self.configure()

	def test_unit_change_keeps_existing_rows(self):
		doc = self.new_doc().insert()
		self.configure(pricing_unit=SQFT, dimension_unit="cm")
		doc.reload()
		doc.save()
		row = doc.items[0]
		self.assertEqual((row.uom, row.qty, row.rate, row.glass_dimension_unit), (SQM, 10, 2500, "mm"))

	def test_row_unit_changed_and_back(self):
		doc = self.new_doc().insert()
		doc.items[0].uom = SQFT
		doc.save()
		self.assertAlmostEqual(doc.items[0].rate, 232.26, delta=0.02)
		doc.items[0].uom = SQM
		doc.save()
		self.assertAlmostEqual(doc.items[0].rate, 2500, delta=0.02)
		self.assertEqual(doc.items[0].qty, 10)

	def test_typed_base_rate_and_discount_are_kept(self):
		doc = self.new_doc().insert()
		doc.items[0].glass_base_rate = 1500
		doc.items[0].discount_percentage = 10
		doc.save()
		self.assertEqual((doc.items[0].price_list_rate, doc.items[0].rate), (2000, 1800))
		doc.items[0].glass_pcs = 2
		doc.save()
		self.assertEqual((doc.items[0].qty, doc.items[0].rate), (4, 1800))

	def test_typed_rate_is_kept(self):
		doc = self.new_doc().insert()
		doc.items[0].rate = 2400
		doc.save()
		doc.reload()
		doc.save()
		self.assertEqual(doc.items[0].rate, 2400)

	def test_price_reset_by_erpnext_is_healed(self):
		doc = self.new_doc().insert()
		doc.items[0].price_list_rate = doc.items[0].rate = 2000
		doc.items[0].qty = 1
		doc.save()
		self.assertEqual((doc.items[0].qty, doc.items[0].rate), (10, 2500))

	def test_foreign_currency(self):
		doc = self.new_doc()
		doc.currency = "USD" if self.currency != "USD" else "EUR"
		doc.conversion_rate = 100
		row = doc.insert().items[0]
		self.assertEqual((row.glass_base_rate, row.glass_component_rate), (20, 5))
		self.assertEqual(row.base_rate, 2500)

	def test_size_is_required(self):
		self.assertRaises(frappe.ValidationError, self.new_doc(glass_pcs=0).insert)
		self.assertRaises(frappe.ValidationError, self.new_doc(glass_height=0).insert)

	def test_quotation_to_order_to_part_delivery_and_invoice(self):
		from erpnext.selling.doctype.quotation.quotation import make_sales_order
		from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note, make_sales_invoice

		quotation = self.new_doc(glass_height=777, glass_width=333, glass_pcs=5).insert()
		quotation.submit()
		order = make_sales_order(quotation.name)
		order.delivery_date = add_days(today(), 7)
		order.insert()
		self.assertEqual((order.items[0].qty, order.items[0].rate), (quotation.items[0].qty, 2500))
		self.assertEqual(order.items[0].glass_pcs, 5)
		# components can still be changed on the order
		order.items[0].glass_components = "[]"
		order.save()
		self.assertEqual(order.items[0].rate, 2000)
		order.submit()

		first = make_delivery_note(order.name)
		first.items[0].glass_pcs = 3
		first.insert().submit()
		second = make_delivery_note(order.name)
		self.assertEqual(second.items[0].glass_pcs, 2)
		second.insert().submit()
		self.assertEqual(second.items[0].rate, 2000)
		self.assertAlmostEqual(first.items[0].qty + second.items[0].qty, order.items[0].qty, places=6)
		order.reload()
		self.assertEqual(order.per_delivered, 100)

		invoice = make_sales_invoice(order.name)
		invoice.insert()
		self.assertEqual((invoice.items[0].glass_pcs, invoice.grand_total), (5, order.grand_total))

	def test_return_has_negative_pieces(self):
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

		invoice = self.new_doc("Sales Invoice")
		invoice.insert().submit()
		credit_note = make_sales_return(invoice.name).insert()
		self.assertEqual((credit_note.items[0].glass_pcs, credit_note.items[0].qty), (-5, -10))
		self.assertEqual(credit_note.items[0].rate, 2500)

	def test_update_items_after_submit(self):
		from erpnext.controllers.accounts_controller import update_child_qty_rate

		order = self.new_doc("Sales Order").insert()
		order.submit()
		row = order.items[0]

		def update(qty):
			data = [
				{
					"docname": row.name,
					"name": row.name,
					"item_code": row.item_code,
					"qty": qty,
					"rate": row.rate,
				}
			]
			update_child_qty_rate("Sales Order", json.dumps(data), order.name)

		update(6)
		order.reload()
		self.assertEqual((order.items[0].qty, order.items[0].glass_pcs), (6, 3))
		self.assertIn("3 pcs", order.items[0].glass_build_up)
		self.assertRaises(frappe.ValidationError, update, 5)

	def test_disabled_app_leaves_erpnext_alone(self):
		saved = self.new_doc().insert()
		self.configure(enabled=0)
		self.assertTrue(frappe.get_meta("Quotation Item").get_field("glass_height").hidden)
		self.assertIsNone(
			calculate({"doctype": "Quotation"}, {"doctype": "Quotation Item", "item_code": self.item})
		)
		doc = self.new_doc(qty=7, glass_pcs=0).insert()
		self.assertEqual((doc.items[0].qty, doc.items[0].rate), (7, 2000))
		saved.reload()
		saved.save()
		self.assertEqual((saved.items[0].qty, flt(saved.items[0].rate)), (10, 2500))
		self.configure(enabled=1)
		self.assertFalse(frappe.get_meta("Quotation Item").get_field("glass_height").hidden)
		self.assertTrue(frappe.get_meta("Quotation Item").get_field("glass_components").hidden)

	def test_glass_item_needs_an_area_unit(self):
		item = {"item_group": "All Item Groups", "is_glass_item": 1}
		self.assertRaises(
			frappe.ValidationError, self.make, "Item", item, item_code="_Glass Nos", stock_uom="Nos"
		)
		uoms = {d.uom: d.conversion_factor for d in frappe.get_doc("Item", self.item).uoms}
		self.assertAlmostEqual(uoms[SQFT], 0.09290304, places=6)

	def test_bad_components_are_refused(self):
		for bad in (
			[{"description": "", "qty": 1}],
			[{"description": "x", "qty": 0}],
			[{"description": "x", "qty": 1, "rate": -1}],
		):
			self.assertRaises(frappe.ValidationError, self.new_doc(glass_components=json.dumps(bad)).insert)
