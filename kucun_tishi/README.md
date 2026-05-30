# kucun_tishi

Lightweight Odoo 18 addon for base material stock warnings on sale order lines.

## What it adds

The module shows a sale order line warning when the selected base material
manufacturer is short and another manufacturer variant has stock.

The warning only runs when the product category or an ancestor category is named
`基材`, and the selected variant has an attribute value, attribute name, or display
name containing `制造商-`.

Same-spec products are variants of the same product template with the same
attribute values except the `制造商-` attribute, and the same unit category.

The warning is formatted with line breaks, lists each available manufacturer
variant with its stock quantity, and tells users that specified manufacturers can
be kept unchanged while waiting for replenishment.

Draft quotations include a header-level `基材缺货处理` button. It opens an
order-level wizard listing every base material shortage line. Each listed line
can then be processed with `替换` or `一键拆分`; after one line is processed, the
order-level wizard is refreshed so the remaining shortage lines can be handled
without reopening the button.

When the `all_in_one` module is present, replacement and split actions preserve
its manual sale order line fields: `zhichang`, `x_color`, `tips`,
`surface_type`, and `steel_plate_id`. Computed fields such as `last_quote`,
`last_delivery_qty`, and `line_picking_amount` are left for Odoo to recompute.

## Notes

- Odoo's standard onchange warning dialog does not support custom buttons from
  the server response. The actionable buttons are therefore provided on the sale
  order line through the `基材缺货处理` wizard.
- There are no stored fields on core Odoo models, product configuration fields,
  stock correction tools, menus, or audit log models. Installing or uninstalling
  this module only adds or removes inherited views, access rules for transient
  wizard models, and Python onchange/action logic.
