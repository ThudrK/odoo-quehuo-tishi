from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare


LINE_FIELDS_TO_PRESERVE = (
    "zhichang",
    "x_color",
    "tips",
    "surface_type",
    "steel_plate_id",
)


class BaseMaterialShortageOrderWizard(models.TransientModel):
    _name = "base.material.shortage.order.wizard"
    _description = "Base Material Shortage Order Wizard"

    order_id = fields.Many2one(
        "sale.order",
        required=True,
        readonly=True,
    )
    shortage_line_ids = fields.One2many(
        "base.material.shortage.order.wizard.line",
        "wizard_id",
        string="缺货明细",
    )

    @api.model
    def action_open_for_order(self, order):
        order.ensure_one()
        wizard = self.create({"order_id": order.id})
        wizard._refresh_shortage_lines()
        if not wizard.shortage_line_ids:
            raise UserError(_("当前订单没有需要处理的基材缺货明细。"))
        return wizard._action_open()

    def action_refresh(self):
        self.ensure_one()
        self._refresh_shortage_lines()
        if not self.shortage_line_ids:
            raise UserError(_("当前订单没有需要处理的基材缺货明细。"))
        return self._action_open()

    def _action_open(self):
        self.ensure_one()
        return {
            "name": _("基材缺货处理"),
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "view_mode": "form",
            "res_id": self.id,
            "target": "new",
        }

    def _refresh_shortage_lines(self):
        self.ensure_one()
        self.shortage_line_ids.unlink()
        values_list = []
        for line in self.order_id._base_material_stock_warning_lines():
            values_list.append(self._prepare_shortage_line_values(line))
        if values_list:
            self.env["base.material.shortage.order.wizard.line"].create(values_list)

    def _prepare_shortage_line_values(self, line):
        candidate_parts = []
        for candidate in line._substitution_candidates(positive_stock=True):
            manufacturer = candidate._stock_warning_manufacturer_name()
            label = manufacturer or candidate.display_name
            candidate_parts.append(
                "%s：%.2f %s"
                % (
                    label,
                    line._available_qty(candidate),
                    candidate.uom_id.display_name,
                )
            )
        candidate_summary = "；".join(candidate_parts)
        if not candidate_summary:
            candidate_summary = _("无其他制造商可用库存，需补货。")
        elif line._shortage_requires_replenishment():
            candidate_summary = "%s；%s" % (
                candidate_summary,
                _("可用库存合计仍不足，需补货。"),
            )
        return {
            "wizard_id": self.id,
            "sale_order_line_id": line.id,
            "current_available_qty": line._available_qty(),
            "candidate_summary": candidate_summary,
        }


class BaseMaterialShortageOrderWizardLine(models.TransientModel):
    _name = "base.material.shortage.order.wizard.line"
    _description = "Base Material Shortage Order Wizard Line"

    wizard_id = fields.Many2one(
        "base.material.shortage.order.wizard",
        required=True,
        ondelete="cascade",
    )
    sale_order_line_id = fields.Many2one(
        "sale.order.line",
        string="订单明细",
        required=True,
        readonly=True,
    )
    line_name = fields.Char(
        string="名称",
        compute="_compute_line_name",
    )
    product_id = fields.Many2one(
        "product.product",
        related="sale_order_line_id.product_id",
        readonly=True,
    )
    product_uom_qty = fields.Float(
        related="sale_order_line_id.product_uom_qty",
        readonly=True,
    )
    product_uom_id = fields.Many2one(
        "uom.uom",
        related="sale_order_line_id.product_uom",
        readonly=True,
    )
    current_available_qty = fields.Float(string="当前可用库存", readonly=True)
    candidate_summary = fields.Text(string="其他制造商库存", readonly=True)

    @api.depends("sale_order_line_id", "sale_order_line_id.name")
    def _compute_line_name(self):
        for wizard_line in self:
            line = wizard_line.sale_order_line_id
            if not line:
                wizard_line.line_name = ""
                continue
            if "x_color" in line._fields and line.x_color:
                wizard_line.line_name = line.x_color
            else:
                wizard_line.line_name = line.name or ""

    def action_open_line_wizard(self):
        self.ensure_one()
        action = self.sale_order_line_id.action_open_base_material_stock_wizard()
        context = dict(action.get("context", {}))
        context.update(
            {
                "return_to_shortage_order_id": self.wizard_id.order_id.id,
                "return_to_shortage_wizard_id": self.wizard_id.id,
            }
        )
        action["context"] = context
        return action


class BaseMaterialStockWarningWizard(models.TransientModel):
    _name = "base.material.stock.warning.wizard"
    _description = "Base Material Stock Warning Wizard"

    sale_order_line_id = fields.Many2one(
        "sale.order.line",
        required=True,
        readonly=True,
    )
    order_id = fields.Many2one(
        "sale.order",
        related="sale_order_line_id.order_id",
        readonly=True,
    )
    product_id = fields.Many2one(
        "product.product",
        related="sale_order_line_id.product_id",
        readonly=True,
    )
    product_uom_qty = fields.Float(
        related="sale_order_line_id.product_uom_qty",
        readonly=True,
    )
    product_uom_id = fields.Many2one(
        "uom.uom",
        related="sale_order_line_id.product_uom",
        readonly=True,
    )
    current_available_qty = fields.Float(
        compute="_compute_stock_data",
        string="当前制造商可用库存",
    )
    candidate_line_ids = fields.One2many(
        "base.material.stock.warning.wizard.line",
        "wizard_id",
        compute="_compute_stock_data",
        string="其他制造商库存",
    )
    candidate_product_ids = fields.Many2many(
        "product.product",
        compute="_compute_stock_data",
        string="可选制造商产品",
    )
    candidate_count = fields.Integer(compute="_compute_stock_data")
    selected_product_id = fields.Many2one(
        "product.product",
        string="选择制造商",
    )
    can_split = fields.Boolean(compute="_compute_stock_data")

    @api.depends("sale_order_line_id", "sale_order_line_id.product_uom_qty")
    def _compute_stock_data(self):
        for wizard in self:
            line = wizard.sale_order_line_id
            wizard.candidate_line_ids = [(5, 0, 0)]
            wizard.candidate_product_ids = [(5, 0, 0)]
            wizard.candidate_count = 0
            wizard.current_available_qty = 0.0
            wizard.can_split = False
            if not line or not line.product_id:
                continue
            wizard.current_available_qty = line._available_qty()
            candidates = line._substitution_candidates(positive_stock=True)
            wizard.candidate_product_ids = [(6, 0, candidates.ids)]
            wizard.candidate_count = len(candidates)
            wizard.can_split = len(wizard._allocation_plan(line, raise_if_short=False)) > 1
            wizard.candidate_line_ids = [
                (
                    0,
                    0,
                    {
                        "product_id": candidate.id,
                        "manufacturer": candidate._stock_warning_manufacturer_name(),
                        "available_qty": line._available_qty(candidate),
                        "product_uom_id": candidate.uom_id.id,
                    },
                )
                for candidate in candidates
            ]

    def _ensure_editable_line(self):
        self.ensure_one()
        line = self.sale_order_line_id
        if line.order_id.state not in ("draft", "sent"):
            raise UserError(_("只能处理报价单阶段的销售明细。"))
        if not line.product_id or not line.product_id._is_base_material_manufacturer_product():
            raise UserError(_("当前明细不是需要处理的基材制造商产品。"))
        return line

    def _positive_candidates(self):
        self.ensure_one()
        return self.sale_order_line_id._substitution_candidates(positive_stock=True)

    def action_reselect_or_replace(self):
        self.ensure_one()
        line = self._ensure_editable_line()
        candidates = self._positive_candidates()
        if not candidates:
            raise UserError(_("没有其他制造商同规格产品有库存。"))
        preserved_values = self._preserved_line_values(line)
        if len(candidates) == 1:
            candidate = candidates[0]
            values = self._line_product_values(line, candidate, line.product_uom_qty)
            values.update(preserved_values)
            line.write(values)
            return self._action_after_line_processed(line)

        if not self.selected_product_id:
            raise UserError(_("请先在“选择制造商”字段选择一个可用制造商产品。"))
        if self.selected_product_id not in candidates:
            raise UserError(_("所选产品不是当前明细的可用同规格制造商产品。"))
        values = self._line_product_values(
            line,
            self.selected_product_id,
            line.product_uom_qty,
        )
        values.update(preserved_values)
        line.write(values)
        return self._action_after_line_processed(line)

    def action_split_lines(self):
        self.ensure_one()
        line = self._ensure_editable_line()
        allocations = self._allocation_plan(line)
        if len(allocations) <= 1:
            raise UserError(_("当前情况不需要拆分。"))

        preserved_values = self._preserved_line_values(line)
        first_product, first_qty = allocations[0]
        first_values = self._line_product_values(line, first_product, first_qty)
        first_values.update(preserved_values)
        line.write(first_values)

        sequence = line.sequence
        for index, (product, qty) in enumerate(allocations[1:], start=1):
            values = self._line_product_values(line, product, qty, sequence + index)
            values.update(preserved_values)
            values["order_id"] = line.order_id.id
            line.copy(values)
        return self._action_after_line_processed(line)

    def _action_after_line_processed(self, line):
        shortage_wizard = self.env["base.material.shortage.order.wizard"]
        shortage_wizard_id = self.env.context.get("return_to_shortage_wizard_id")
        if shortage_wizard_id:
            shortage_wizard = shortage_wizard.browse(shortage_wizard_id).exists()
        if shortage_wizard:
            shortage_wizard._refresh_shortage_lines()
            if shortage_wizard.shortage_line_ids:
                return shortage_wizard._action_open()
            return {"type": "ir.actions.act_window_close"}

        order = self.env["sale.order"]
        order_id = self.env.context.get("return_to_shortage_order_id")
        if order_id:
            order = order.browse(order_id).exists()
        if order:
            if order._base_material_stock_warning_lines():
                return self.env["base.material.shortage.order.wizard"].action_open_for_order(
                    order
                )
        return {"type": "ir.actions.act_window_close"}

    def _preserved_line_values(self, line):
        values = {}
        for field_name in LINE_FIELDS_TO_PRESERVE:
            if field_name not in line._fields:
                continue
            field = line._fields[field_name]
            value = line[field_name]
            if field.type == "many2one":
                value = value.id
            values[field_name] = value
        return values

    def _line_product_values(self, line, product, qty, sequence=False):
        values = {
            "product_id": product.id,
            "product_uom_qty": qty,
            "product_uom": line.product_uom.id,
        }
        if "product_template_id" in line._fields:
            values["product_template_id"] = product.product_tmpl_id.id
        if sequence is not False:
            values["sequence"] = sequence
        if hasattr(product, "get_product_multiline_description_sale"):
            values["name"] = product.get_product_multiline_description_sale()
        else:
            values["name"] = product.display_name
        return values

    def _allocation_plan(self, line, raise_if_short=True):
        remaining_qty = line.product_uom_qty
        precision = line.product_uom.rounding
        allocations = []

        current_available = line.product_id.uom_id._compute_quantity(
            max(line._available_qty(), 0.0),
            line.product_uom,
            rounding_method="HALF-UP",
        )
        current_qty = min(current_available, remaining_qty)
        if float_compare(current_qty, 0.0, precision_rounding=precision) > 0:
            allocations.append((line.product_id, current_qty))
            remaining_qty -= current_qty

        if float_compare(remaining_qty, 0.0, precision_rounding=precision) <= 0:
            return allocations

        candidates = line._substitution_candidates(positive_stock=True)
        candidates = candidates.sorted(
            key=lambda candidate: (
                candidate.uom_id._compute_quantity(
                    line._available_qty(candidate),
                    line.product_uom,
                    rounding_method="HALF-UP",
                ),
                candidate.display_name,
            )
        )
        for candidate in candidates:
            candidate_available = candidate.uom_id._compute_quantity(
                max(line._available_qty(candidate), 0.0),
                line.product_uom,
                rounding_method="HALF-UP",
            )
            qty = min(candidate_available, remaining_qty)
            if float_compare(qty, 0.0, precision_rounding=precision) <= 0:
                continue
            allocations.append((candidate, qty))
            remaining_qty -= qty
            if float_compare(remaining_qty, 0.0, precision_rounding=precision) <= 0:
                return allocations

        if raise_if_short:
            raise UserError(_("当前制造商和其他制造商的可用库存合计仍不足，无法自动拆分，请安排补货。"))
        return allocations


class BaseMaterialStockWarningWizardLine(models.TransientModel):
    _name = "base.material.stock.warning.wizard.line"
    _description = "Base Material Stock Warning Wizard Line"

    wizard_id = fields.Many2one(
        "base.material.stock.warning.wizard",
        required=True,
        ondelete="cascade",
    )
    product_id = fields.Many2one("product.product", readonly=True)
    manufacturer = fields.Char(readonly=True)
    available_qty = fields.Float(readonly=True)
    product_uom_id = fields.Many2one("uom.uom", readonly=True)
