from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_open_base_material_stock_wizard(self):
        self.ensure_one()
        lines = self._base_material_stock_warning_lines()
        if not lines:
            raise UserError(_("当前订单没有需要处理的基材库存不足明细。"))
        return self.env["base.material.shortage.order.wizard"].action_open_for_order(
            self
        )

    def _base_material_stock_warning_line(self):
        self.ensure_one()
        return self._base_material_stock_warning_lines()[:1]

    def _base_material_stock_warning_lines(self):
        self.ensure_one()
        lines = self.env["sale.order.line"]
        for line in self.order_line:
            if line.display_type or not line.product_id:
                continue
            if line._is_base_material_shortage():
                lines |= line
        return lines


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    @api.onchange(
        "product_id",
        "product_uom_qty",
        "product_uom",
    )
    def _onchange_product_substitution_warning(self):
        for line in self:
            warning = line._substitution_warning()
            if warning:
                return {
                    "warning": {
                        "title": _("基材缺货提示"),
                        "message": warning,
                        "type": "notification",
                        "sticky": True,
                        "className": "kucun_tishi_shortage_notification",
                    }
                }
        return {}

    def _is_stock_checked_product(self):
        self.ensure_one()
        product = self.product_id
        if not product:
            return False
        if "is_storable" in product._fields:
            return bool(product.is_storable)
        return product.type != "service"

    def _warehouse(self):
        self.ensure_one()
        return self.order_id.warehouse_id

    def _ordered_qty_in_product_uom(self, product=None):
        self.ensure_one()
        product = product or self.product_id
        if not product or not self.product_uom:
            return 0.0
        return self.product_uom._compute_quantity(
            self.product_uom_qty,
            product.uom_id,
            rounding_method="HALF-UP",
        )

    def _available_qty(self, product=None):
        self.ensure_one()
        product = product or self.product_id
        if not product:
            return 0.0
        order_line_qty = self._previous_order_lines_product_qty(product)
        warehouse = self._warehouse()
        if warehouse:
            product = product.with_context(warehouse=warehouse.id)
        return product.free_qty - order_line_qty

    def _previous_order_lines_product_qty(self, product):
        self.ensure_one()
        if not product or not self.order_id:
            return 0.0

        qty = 0.0
        for line in self.order_id.order_line:
            if line == self:
                break
            if line.display_type or line.product_id != product:
                continue
            qty += line._ordered_qty_in_product_uom(product)
        return qty

    def _is_base_material_shortage(self):
        self.ensure_one()
        if (
            not self.product_id
            or not self._is_stock_checked_product()
            or not self.product_id._is_base_material_manufacturer_product()
        ):
            return False

        qty_needed = self._ordered_qty_in_product_uom()
        available = self._available_qty()
        precision = self.product_id.uom_id.rounding
        return float_compare(available, qty_needed, precision_rounding=precision) < 0

    def _positive_available_qty_in_line_uom(self, product=None):
        self.ensure_one()
        product = product or self.product_id
        if not product or not self.product_uom:
            return 0.0
        return product.uom_id._compute_quantity(
            max(self._available_qty(product), 0.0),
            self.product_uom,
            rounding_method="HALF-UP",
        )

    def _shortage_requires_replenishment(self):
        self.ensure_one()
        if not self.product_uom:
            return False

        total_available = self._positive_available_qty_in_line_uom()
        for candidate in self._substitution_candidates(positive_stock=True):
            total_available += self._positive_available_qty_in_line_uom(candidate)
        return (
            float_compare(
                total_available,
                self.product_uom_qty,
                precision_rounding=self.product_uom.rounding,
            )
            < 0
        )

    def _substitution_candidates(self, positive_stock=False):
        self.ensure_one()
        product = self.product_id
        if (
            not product
            or not self._is_stock_checked_product()
            or not product._is_base_material_manufacturer_product()
        ):
            return self.env["product.product"]

        domain = [("product_tmpl_id", "=", product.product_tmpl_id.id)]
        candidates = self.env["product.product"].search(domain)
        candidates = candidates.filtered(product._is_same_base_material_spec)

        if positive_stock:
            candidates = candidates.filtered(
                lambda candidate: float_compare(
                    self._available_qty(candidate),
                    0.0,
                    precision_rounding=candidate.uom_id.rounding,
                )
                > 0
            )

        def sort_key(candidate):
            return (
                -self._available_qty(candidate),
                candidate.display_name,
            )

        return candidates.sorted(key=sort_key)

    def _substitution_warning_stock_data(self):
        self.ensure_one()
        product = self.product_id
        if (
            not product
            or not self._is_stock_checked_product()
            or not product._is_base_material_manufacturer_product()
            or not self.product_uom
        ):
            return False

        qty_needed = self._ordered_qty_in_product_uom()
        current_available = self._available_qty()
        if (
            float_compare(
                current_available,
                qty_needed,
                precision_rounding=product.uom_id.rounding,
            )
            >= 0
        ):
            return False

        total_available = product.uom_id._compute_quantity(
            max(current_available, 0.0),
            self.product_uom,
            rounding_method="HALF-UP",
        )
        candidate_stock = []
        candidates = self.env["product.product"].search(
            [("product_tmpl_id", "=", product.product_tmpl_id.id)]
        )
        for candidate in candidates.filtered(product._is_same_base_material_spec):
            available = self._available_qty(candidate)
            if (
                float_compare(
                    available,
                    0.0,
                    precision_rounding=candidate.uom_id.rounding,
                )
                <= 0
            ):
                continue
            available_in_line_uom = candidate.uom_id._compute_quantity(
                available,
                self.product_uom,
                rounding_method="HALF-UP",
            )
            total_available += available_in_line_uom
            candidate_stock.append(
                {
                    "product": candidate,
                    "available": available,
                    "available_in_line_uom": available_in_line_uom,
                }
            )

        candidate_stock.sort(
            key=lambda item: (
                -item["available_in_line_uom"],
                item["product"].display_name,
            )
        )
        return {
            "qty_needed": qty_needed,
            "current_available": current_available,
            "candidate_stock": candidate_stock,
            "requires_replenishment": float_compare(
                total_available,
                self.product_uom_qty,
                precision_rounding=self.product_uom.rounding,
            )
            < 0,
        }

    def _substitution_stock_lines(self, stock_data=False):
        self.ensure_one()
        stock_data = stock_data or self._substitution_warning_stock_data()
        if not stock_data:
            return []
        lines = []
        qty_needed = stock_data["qty_needed"]
        for candidate_data in stock_data["candidate_stock"]:
            candidate = candidate_data["product"]
            available_qty = candidate_data["available"]
            label = candidate._stock_warning_manufacturer_name() or candidate.display_name
            suffix = ""
            needed_in_candidate_uom = self.product_id.uom_id._compute_quantity(
                qty_needed,
                candidate.uom_id,
                rounding_method="HALF-UP",
            )
            if (
                float_compare(
                    available_qty,
                    needed_in_candidate_uom,
                    precision_rounding=candidate.uom_id.rounding,
                )
                >= 0
            ):
                suffix = _("，可满足本行需求")
            lines.append(
                "- %s：%.2f %s%s"
                % (label, available_qty, candidate.uom_id.display_name, suffix)
            )
        return lines

    def _substitution_warning(self):
        self.ensure_one()
        stock_data = self._substitution_warning_stock_data()
        if not stock_data:
            return False

        candidate_stock_data = stock_data["candidate_stock"]
        stock_lines = self._substitution_stock_lines(stock_data)
        if stock_lines:
            candidate_title = _("其他制造商有库存")
            candidate_stock = "\n".join(stock_lines)
            action = _("保存订单后，点击顶部“基材缺货处理”进行替换或拆分。")
        else:
            candidate_title = _("其他制造商")
            candidate_stock = _("无可用库存，需补货。")
            action = _("保存订单后，点击顶部“基材缺货处理”查看详情。")

        qty_needed = stock_data["qty_needed"]
        available = max(stock_data["current_available"], 0.0)
        shortage = max(qty_needed - available, 0.0)
        sections = [
            _(
                "当前基材缺货：\n"
                "%(product)s\n\n"
                "订单需求：%(needed).2f %(uom)s\n"
                "当前可用：%(available).2f %(uom)s\n"
                "缺口数量：%(shortage).2f %(uom)s\n\n"
                "%(candidate_title)s：\n"
                "%(candidate_stock)s"
            )
            % {
                "product": self.product_id.display_name,
                "available": available,
                "shortage": shortage,
                "needed": qty_needed,
                "uom": self.product_id.uom_id.display_name,
                "candidate_title": candidate_title,
                "candidate_stock": candidate_stock,
            }
        ]
        if candidate_stock_data and stock_data["requires_replenishment"]:
            sections.append(_("当前可用库存合计仍不足，需补货。"))
        sections.append(action)
        return "\n\n".join(sections)

    def action_open_base_material_stock_wizard(self):
        self.ensure_one()
        return {
            "name": _("基材缺货处理"),
            "type": "ir.actions.act_window",
            "res_model": "base.material.stock.warning.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_sale_order_line_id": self.id},
        }
