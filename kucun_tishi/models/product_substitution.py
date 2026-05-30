from odoo import models


BASE_MATERIAL_CATEGORY_NAME = "基材"
MANUFACTURER_MARKER = "制造商-"


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def _is_base_material_template(self):
        self.ensure_one()
        category = self.categ_id
        while category:
            if category.name == BASE_MATERIAL_CATEGORY_NAME:
                return True
            category = category.parent_id
        return False


class ProductProduct(models.Model):
    _inherit = "product.product"

    def _stock_warning_manufacturer_values(self):
        self.ensure_one()
        return self.product_template_attribute_value_ids.filtered(
            lambda value: self._is_manufacturer_attribute_value(value)
        )

    def _stock_warning_manufacturer_attributes(self):
        self.ensure_one()
        return self._stock_warning_manufacturer_values().mapped("attribute_id")

    def _stock_warning_spec_key(self, manufacturer_attributes):
        self.ensure_one()
        values = self.product_template_attribute_value_ids
        if manufacturer_attributes:
            values = values.filtered(
                lambda value: value.attribute_id not in manufacturer_attributes
            )
        return tuple(sorted(values.mapped("product_attribute_value_id").ids))

    def _is_base_material_manufacturer_product(self):
        self.ensure_one()
        return (
            self.product_tmpl_id._is_base_material_template()
            and bool(self._stock_warning_manufacturer_values())
        )

    def _is_same_base_material_spec(self, candidate):
        self.ensure_one()
        candidate.ensure_one()
        if self == candidate:
            return False
        if self.product_tmpl_id != candidate.product_tmpl_id:
            return False
        if self.uom_id.category_id != candidate.uom_id.category_id:
            return False
        if not self._is_base_material_manufacturer_product():
            return False
        if not candidate._is_base_material_manufacturer_product():
            return False

        manufacturer_attributes = self._stock_warning_manufacturer_attributes()
        return self._stock_warning_spec_key(
            manufacturer_attributes
        ) == candidate._stock_warning_spec_key(manufacturer_attributes)

    def _stock_warning_manufacturer_name(self):
        self.ensure_one()
        return ", ".join(
            self._stock_warning_manufacturer_values()
            .mapped("product_attribute_value_id.name")
        )

    def _is_manufacturer_attribute_value(self, value):
        names = [
            value.display_name,
            value.attribute_id.name,
            value.product_attribute_value_id.name,
        ]
        return any(MANUFACTURER_MARKER in (name or "") for name in names)
