# Aqiq Glass

Glass sizes, build-up and area pricing for ERPNext v16. Works on Quotation, Sales Order, Delivery Note and
Sales Invoice.

    area per piece = height x width
    qty            = area per piece x PCs
    rate           = base glass rate + components

## Install

    bench get-app https://github.com/AQIQ53/aqiq_glass
    bench --site your-site install-app aqiq_glass
    bench build --app aqiq_glass

## Set up

1. **Glass Settings**: activate or deactivate the app, price per **Square Meter** or **Square Foot**, and choose
   the unit for height and width (mm, cm, m, inch, ft).
   To charge on a rounded size, set **Round Each Side Up To The Next**, in mm, cm or inches. With 152.4 mm (6 inches),
   920 x 2030 mm is charged as 1066.8 x 2133.6 mm = 24.5 sq ft. 0 charges the exact size.
2. **Glass Shape**: each shape has a formula for its perimeter. Rectangle, Circle, Oval, Half Circle, Right Triangle,
   Isosceles Triangle and Arched Top are included, and you can add your own from the height and width. The area charged
   is height x width, the rectangle that the shape is cut from, unless the shape has its own area formula.
3. **Glass Component**: the predefined components. *Per Area* components (glass, coating) are charged on
   the glass area. *Per Perimeter* components (edge polishing, sealant) are charged on the perimeter
   of every piece, per meter or foot. *Per Piece* components (holes, handles, cut-outs) are charged on every piece.
4. **Item**: on the Glass tab, tick **Is Glass Item**, choose the default shape and add the default build-up. The Default Unit of Measure
   must be Square Meter or Square Foot. The other one is added to the item automatically.
5. **Item Price**: the base rate of the glass, as for any other item. It can be zero if components make up the
   whole price.

## Use

Add a glass item to a quotation or order and enter height, width and PCs. Open the row and choose **Edit
Components** to add, change or remove components for that row only.

## Print

Choose **Glass Quotation**, **Glass Sales Order**, **Glass Delivery Note** or **Glass Sales Invoice** when printing.
They show the size, PCs, quantity and unit price of each item, with the glass and each component on its own line
beneath it. Those lines show the quantity, rate and amount for all the PCs. Tick **Hide Component Prices on Printed
Documents** in Glass Settings to print only the names and quantities.
To use one every time, set it as the Default Print Format of the document in Customize Form.

## Good to know

- ERPNext never creates or updates an Item Price from a glass row, because that rate includes the components.
- Changing the pricing unit, size unit, size rounding or a shape formula affects new rows only. Existing rows keep their units.
- Component rates are in company currency and are converted to the currency of the document.
- Area is rounded per piece, to the qty precision, so part deliveries always add up to the order.
- Per Piece and Per Perimeter charges are spread over the area, so an amount can differ by a few cents from qty x charge.
- A new component rate does not change existing rows. The rate is copied to the row when it is added.
- Deactivating hides the glass fields. Saved quantities, prices and glass data stay as they are.
- Uninstalling removes the glass fields and their data.

## Update

    cd apps/aqiq_glass && git pull && cd ../..
    bench --site your-site migrate
    bench build --app aqiq_glass
    bench restart

## Tests

    bench --site test-site run-tests --app aqiq_glass
