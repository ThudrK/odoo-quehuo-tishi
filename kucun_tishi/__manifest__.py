{
    "name": "kucun_tishi",
    "summary": "基材制造商库存不足提示",
    "version": "18.0.1.3.0",
    "category": "Sales/Inventory",
    "license": "LGPL-3",
    "author": "Custom",
    "depends": ["sale_stock", "stock"],
    "data": [
        "security/ir.model.access.csv",
        "views/base_material_stock_wizard_views.xml",
        "views/sale_order_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "kucun_tishi/static/src/scss/kucun_tishi.scss",
        ],
    },
    "installable": True,
    "application": False,
}
