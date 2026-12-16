import random
from datetime import timedelta
from odoo import fields

env = globals().get("env")
if env is None:
    raise RuntimeError("Run this script inside an Odoo shell where `env` is available.")

rng = random.Random(42)
now = fields.Datetime.now()
start_window = now - timedelta(days=25)

Partner = env["res.partner"]
RateCard = env["tms.rate.card"]
Trailer = env["tms.trailer"]
Vehicle = env["fleet.vehicle"]
Employee = env["hr.employee"]
Order = env["tms.transport.order"]
Trip = env["tms.trip"]
Cost = env["tms.trip.cost"]
Incident = env["tms.trip.incident"]

# 1. Customers
customer_names = [
    "Atlas Logistics & Supply",
    "Maghreb Agro Foods",
    "Sahel Construction Materials",
    "Mediterra Retail Distribution",
]
customers = []
for name in customer_names:
    rec = Partner.search([("name", "=", name)], limit=1)
    if not rec:
        rec = Partner.create({"name": name, "customer_rank": 1})
    customers.append(rec)

# 2. Fleet Tractors & Trailers
model_brand = env["fleet.vehicle.model.brand"].search([], limit=1) or env["fleet.vehicle.model.brand"].create({"name": "Volvo Trucks"})
vehicle_model = env["fleet.vehicle.model"].search([("brand_id", "=", model_brand.id)], limit=1) or env[
    "fleet.vehicle.model"
].create({"name": "FH16 6x4", "brand_id": model_brand.id})

vehicles = []
for idx in range(1, 5):
    plate = f"TMS-TRK-0{idx}"
    rec = Vehicle.search([("license_plate", "=", plate)], limit=1)
    if not rec:
        rec = Vehicle.create(
            {
                "name": f"Tractor #{idx} ({plate})",
                "license_plate": plate,
                "model_id": vehicle_model.id,
                "is_tms_tractor": True,
                "max_payload_tons": 26.0,
                "avg_consumption_l100km": 31.5 + idx,
            }
        )
    vehicles.append(rec)

trailers = []
trailer_specs = [
    ("TRL-FLAT-01", "101-R-01", "flatbed", 28.0, 65.0),
    ("TRL-CURT-02", "102-R-02", "curtainsider", 26.0, 86.0),
    ("TRL-REFR-03", "103-R-03", "reefer", 24.0, 78.0),
    ("TRL-TANK-04", "104-R-04", "tanker", 27.0, 42.0),
]
for name, plate, ttype, payload, vol in trailer_specs:
    rec = Trailer.search([("license_plate", "=", plate)], limit=1)
    if not rec:
        rec = Trailer.create(
            {
                "name": name,
                "license_plate": plate,
                "trailer_type": ttype,
                "max_payload_tons": payload,
                "max_volume_m3": vol,
                "state": "available",
            }
        )
    trailers.append(rec)

# 3. Drivers
driver_names = ["Zinedine Abada", "Mohammed Bellounes", "Noureedine Zoubir", "Benmeriem Abdelkader"]
drivers = []
for idx, dname in enumerate(driver_names, start=1):
    rec = Employee.search([("name", "=", dname)], limit=1)
    if not rec:
        rec = Employee.create(
            {
                "name": dname,
                "is_driver": True,
                "license_number": f"LIC-2026-0{idx}",
                "license_expiry": fields.Date.add(fields.Date.today(), days=365),
                "license_categories": "CE",
            }
        )
    elif not rec.is_driver:
        rec.is_driver = True
    drivers.append(rec)

# 4. Rate Cards
routes = [
    ("Oran", "Algiers", 420.0, "per_km", 220.0, 5.0),
    ("Algiers", "Constantine", 410.0, "fixed", 95000.0, 4.0),
    ("Oran", "Tlemcen", 160.0, "per_ton", 2400.0, 0.0),
    ("Algiers", "Annaba", 610.0, "per_ton_km", 14.0, 6.0),
]
rate_cards = []
for orig, dest, dist, method, rate, surcharge in routes:
    cname = f"{orig} -> {dest} ({method})"
    rec = RateCard.search([("name", "=", cname)], limit=1)
    if not rec:
        rec = RateCard.create(
            {
                "name": cname,
                "origin_zone": orig,
                "dest_zone": dest,
                "pricing_method": method,
                "base_rate": rate,
                "fuel_surcharge_pct": surcharge,
            }
        )
    rate_cards.append((rec, orig, dest, dist))

# 5. Generate ~24 Transport Orders & Trips across the 30-day window
for i in range(24):
    card, orig, dest, dist = rng.choice(rate_cards)
    customer = rng.choice(customers)
    weight = round(rng.uniform(6.0, 22.0), 1)
    pickup = start_window + timedelta(days=i * 1.2, hours=rng.randint(6, 14))
    duration_h = max(4.0, dist / 65.0)
    deadline = pickup + timedelta(hours=duration_h + 6.0)

    order = Order.create(
        {
            "partner_id": customer.id,
            "origin_city": orig,
            "dest_city": dest,
            "pickup_date": pickup,
            "delivery_deadline": deadline,
            "cargo_description": f"Freight batch #{i + 1}",
            "weight_tons": weight,
            "volume_m3": round(weight * 2.2, 1),
            "pallet_count": rng.randint(6, 24),
            "distance_km": dist,
            "rate_card_id": card.id,
        }
    )
    order.action_confirm()

    # Stagger resources across non-overlapping slots
    veh = vehicles[i % len(vehicles)]
    trl = trailers[i % len(trailers)]
    drv = drivers[i % len(drivers)]

    trip = Trip.create(
        {
            "order_id": order.id,
            "vehicle_id": veh.id,
            "trailer_id": trl.id,
            "driver_id": drv.id,
            "planned_start": pickup,
            "planned_end": pickup + timedelta(hours=duration_h),
            "revenue": order.agreed_price,
            "odometer_start": 120000.0 + i * dist,
            "odometer_end": 120000.0 + (i + 1) * dist,
        }
    )
    order.state = "planned"

    fuel_liters = round(dist * (veh.avg_consumption_l100km / 100.0), 1)
    Cost.create(
        [
            {
                "trip_id": trip.id,
                "cost_type": "fuel",
                "date": pickup.date(),
                "quantity": fuel_liters,
                "unit_cost": 30.0,
                "notes": "Diesel refill",
            },
            {
                "trip_id": trip.id,
                "cost_type": "toll",
                "date": pickup.date(),
                "quantity": 1.0,
                "unit_cost": round(dist * 1.5, 2),
                "notes": "Highway tolls",
            },
            {
                "trip_id": trip.id,
                "cost_type": "mission_allowance",
                "date": pickup.date(),
                "quantity": max(1.0, round(duration_h / 24.0, 1)),
                "unit_cost": 3500.0,
                "notes": "Driver per diem",
            },
        ]
    )

    # Past trips completed; recent trips in progress or scheduled
    if pickup < now - timedelta(days=2):
        trip.action_start_trip()
        trip.action_complete_trip()
        if i % 5 == 0:
            Incident.create(
                {
                    "trip_id": trip.id,
                    "timestamp": pickup + timedelta(hours=2),
                    "incident_type": "delay",
                    "delay_hours": 2.5,
                    "description": "Traffic congestion near highway interchange.",
                    "resolved": True,
                }
            )
        if i % 3 == 0:
            order.action_create_invoice()
    elif pickup < now:
        trip.action_start_trip()
        if i % 4 == 0:
            Incident.create(
                {
                    "trip_id": trip.id,
                    "timestamp": now - timedelta(hours=1),
                    "incident_type": "route_change",
                    "delay_hours": 1.0,
                    "description": "Detour due to road maintenance.",
                    "resolved": False,
                }
            )
            trip.state = "incident"
    else:
        trip.action_schedule()

env.cr.commit()
print("1-month TMS dataset generated successfully.")