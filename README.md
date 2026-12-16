# Road Freight TMS (`tms_road_freight`) — MISI-04

An Odoo custom module for Road Freight Transport Management built for the **MISI-04** project in the Information Systems Engineering and Management (IMSI) program at the National Polytechnic School of Oran (ENPO). It manages commercial transport orders, rate cards, fleet/driver dispatch, trip execution, automated billing, route mapping, profitability analytics, and QWeb PDF reporting.

## Team & Task Ownership

* **Abada Zine Eddine Ahmed** *(Orders, Pricing, Billing, Security & PDF/Profitability Reporting)*
  * Fleet, HR & Trailer extensions (`models/fleet_hr.py`, `tms.trailer`, tractor/driver fields) and rate card engine (`models/rate_card.py` with `compute_price()` for fixed, per-km, per-ton, per-ton-km, and fuel surcharge pricing).
  * Transport order lifecycle (`models/transport_order.py` with `OT/YYYY/XXXX` sequence, rate card matching, `action_confirm()`, `action_create_invoice()`, and `action_batch_invoice_delivered()`) plus daily batch invoicing cron (`data/cron_invoicing.xml`).
  * Views for orders, rate cards, and profitability analytics (`views/transport_order_views.xml`, `views/rate_card_views.xml`, `views/profitability_report_views.xml`, `views/menus.xml`).
  * QWeb PDF report definitions and templates (`reports/tms_reports.xml`, `reports/report_profitability_summary.xml`, `reports/report_delivery_slip.xml`) and role-based access control (`security/tms_security.xml`, `security/ir.model.access.csv`).
* **Naib Raja** *(Dispatch, Trip Execution, Leaflet Route Map & 1-Month Dataset)*
  * Trip model, costs, and incidents (`models/trip.py` with `VOY/YYYY/XXXX` sequence, resource overlap and capacity/license constraints, and `action_schedule()`, `action_start_trip()`, `action_complete_trip()`).
  * Trip views including weekly dispatch calendar, costs/incidents notebooks, board documents, and printable trip dispatch sheet (`views/trip_views.xml`, `reports/report_trip_dispatch.xml`).
  * Offline-ready OWL Leaflet route map widget (`static/lib/leaflet/`, `static/src/js/tms_route_map_widget.js`, `static/src/xml/tms_route_map_widget.xml`, `static/src/css/tms_route_map_widget.css`).
  * 30-day activity dataset generator (`scripts/generate_1m_dataset.py`) covering customers, tractors, trailers, drivers, rate cards, orders/trips, costs, incidents, and invoices.
* **Joint Integration, Testing & Demo**
  * Automated `TransactionCase` test suite (`tests/__init__.py`, `tests/test_tms_workflow.py`, `tests/test_orders_billing.py`) and end-to-end verification on the demo database.
  * Two-person live presentation walk-through covering order & rate card setup, dispatch conflict & route map, trip execution, and invoicing & profitability reporting.

## Project Structure

- `data/` — Sequences (`sequences.xml`) and scheduled invoicing actions (`cron_invoicing.xml`).
- `models/` — Transport orders, rate cards, fleet/HR extensions, trips, costs, and incidents.
- `reports/` — QWeb report actions and templates (`Delivery Slip`, `Trip Dispatch Sheet`, `Profitability Summary`).
- `scripts/` — Demo dataset generation script (`generate_1m_dataset.py`).
- `security/` — Security groups, record rules, and model access rights (`ir.model.access.csv`).
- `static/` — Bundled Leaflet assets and OWL route map widget files.
- `tests/` — Automated unit and workflow tests.
- `views/` — Form, list, calendar, pivot, graph views, and application menus.

## Setup & Usage (Odoo Docker Environment)

1. Place `tms_road_freight` inside your Odoo addons directory (e.g., `C:\odoo_tp\addons\tms_road_freight` or `C:\tms_road_freight`) mounted into the `odoo` container.
2. Ensure `base`, `mail`, `fleet`, `hr`, and `account` are installed, then install or upgrade `tms_road_freight` on your database (`tms_demo`).
3. Populate sample activity data if needed:
   ```bash
   odoo-bin shell -d tms_demo < addons/tms_road_freight/scripts/generate_1m_dataset.py
