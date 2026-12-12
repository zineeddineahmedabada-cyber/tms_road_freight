/** @odoo-module **/

import { Component, onMounted, onPatched, onWillUnmount, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

export class TmsRouteMapField extends Component {
    static template = "tms_road_freight.TmsRouteMapField";
    static props = {
        ...standardFieldProps,
    };

    setup() {
        this.mapContainerRef = useRef("mapContainer");
        this.map = null;
        this.layerGroup = null;

        onMounted(() => {
            this._initMap();
            this._renderLayers();
        });

        onPatched(() => {
            if (!this.map) {
                this._initMap();
            }
            this._renderLayers();
        });

        onWillUnmount(() => {
            if (this.map) {
                this.map.remove();
                this.map = null;
            }
        });
    }

    _parsePayload() {
        const raw = this.props.record.data[this.props.name];
        if (!raw) {
            return { origin: null, destination: null, vehicles: [] };
        }
        try {
            return JSON.parse(raw);
        } catch {
            return { origin: null, destination: null, vehicles: [] };
        }
    }

    _initMap() {
        const el = this.mapContainerRef.el;
        if (!el || !window.L) {
            return;
        }
        this.map = window.L.map(el, {
            center: [36.2, 1.2],
            zoom: 6,
            scrollWheelZoom: false,
        });

        window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors",
        }).addTo(this.map);

        this.layerGroup = window.L.layerGroup().addTo(this.map);
    }

    _hasValidCoords(pt) {
        return (
            pt &&
            typeof pt.lat === "number" &&
            typeof pt.lng === "number" &&
            !Number.isNaN(pt.lat) &&
            !Number.isNaN(pt.lng) &&
            !(pt.lat === 0 && pt.lng === 0)
        );
    }

    _renderLayers() {
        if (!this.map || !this.layerGroup || !window.L) {
            return;
        }

        this.layerGroup.clearLayers();
        const { origin, destination, vehicles } = this._parsePayload();
        const boundsPoints = [];

        if (this._hasValidCoords(origin)) {
            const origMarker = window.L.circleMarker([origin.lat, origin.lng], {
                radius: 8,
                color: "#198754",
                fillColor: "#28a745",
                fillOpacity: 0.9,
            })
                .bindPopup(`<strong>${origin.label || "Origin"}</strong>`)
                .addTo(this.layerGroup);
            boundsPoints.push(origMarker.getLatLng());
        }

        if (this._hasValidCoords(destination)) {
            const destMarker = window.L.circleMarker([destination.lat, destination.lng], {
                radius: 8,
                color: "#dc3545",
                fillColor: "#e63946",
                fillOpacity: 0.9,
            })
                .bindPopup(`<strong>${destination.label || "Destination"}</strong>`)
                .addTo(this.layerGroup);
            boundsPoints.push(destMarker.getLatLng());
        }

        if (this._hasValidCoords(origin) && this._hasValidCoords(destination)) {
            window.L.polyline(
                [
                    [origin.lat, origin.lng],
                    [destination.lat, destination.lng],
                ],
                {
                    color: "#0d6efd",
                    weight: 4,
                    opacity: 0.85,
                    dashArray: "8, 6",
                }
            ).addTo(this.layerGroup);
        }

        for (const veh of vehicles || []) {
            if (this._hasValidCoords(veh)) {
                const vehMarker = window.L.circleMarker([veh.lat, veh.lng], {
                    radius: 9,
                    color: "#fd7e14",
                    fillColor: "#ffc107",
                    fillOpacity: 0.95,
                })
                    .bindPopup(
                        `<strong>${veh.name || "Vehicle"}</strong><br/>Status: ${veh.status || "active"}`
                    )
                    .addTo(this.layerGroup);
                boundsPoints.push(vehMarker.getLatLng());
            }
        }

        if (boundsPoints.length === 1) {
            this.map.setView(boundsPoints[0], 10);
        } else if (boundsPoints.length > 1) {
            this.map.fitBounds(window.L.latLngBounds(boundsPoints), { padding: [30, 30] });
        }

        setTimeout(() => {
            if (this.map) {
                this.map.invalidateSize();
            }
        }, 150);
    }
}

export const tmsRouteMapField = {
    component: TmsRouteMapField,
    supportedTypes: ["text", "char"],
};

registry.category("fields").add("tms_route_map", tmsRouteMapField);