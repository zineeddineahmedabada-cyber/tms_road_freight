{
    "name": "Road Freight TMS",
    "version": "17.0.1.0.0",
    "category": "Operations/Inventory/Delivery",
    "summary": "Road freight transport management, rate cards, dispatch scheduling, live map tracking, billing, and profitability analysis",
    "author": "Zine Eddine Ahmed Abada & Raja Naib",
    "license": "LGPL-3",
    "depends": [
        "base",
        "mail",
        "fleet",
        "hr",
        "account",
    ],
    "data": [
        # Security first
        "security/tms_security.xml",
        "security/ir.model.access.csv",
        # Sequences & Scheduled Actions
        "data/sequences.xml",
        "data/cron_invoicing.xml",
        # Views
        "views/transport_order_views.xml",
        "views/trip_views.xml",
        "views/rate_card_views.xml",
        "views/profitability_report_views.xml",
        # Reports
        "reports/tms_reports.xml",
        "reports/report_profitability_summary.xml",
        "reports/report_delivery_slip.xml",
        "reports/report_trip_dispatch.xml",
        # Menus last (depends on all actions above)
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "tms_road_freight/static/lib/leaflet/leaflet.css",
            "tms_road_freight/static/lib/leaflet/leaflet.js",
            "tms_road_freight/static/src/css/tms_route_map_widget.css",
            "tms_road_freight/static/src/xml/tms_route_map_widget.xml",
            "tms_road_freight/static/src/js/tms_route_map_widget.js",
        ],
    },
    "installable": True,
    "application": True,
}
