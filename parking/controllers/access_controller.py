from __future__ import annotations

import time

from flask import jsonify, render_template, request

from ..models import DomainError, Direction
from ..services import PermissionDenied
from .base import BaseController


class AccessController(BaseController):
    """The REST API used by the gate controllers and zone counters (FR-07, FR-08), and UC-08 View Zone
    Availability. Devices authenticate with their API key (UC-09 precondition)."""
    name = "access"

    def register_routes(self) -> None:
        self.route("/zones", self.availability_page)
        self.route("/api/zones", self.zones_json)
        self.route("/api/gate/access", self.gate_access, methods=("POST",))
        self.route("/api/zones/<zone_id>/events", self.zone_event, methods=("POST",))

    def availability_page(self):
        return render_template("zones.html", zones=self.ctx.access.zones())

    def zones_json(self):
        return jsonify([{"zone_id": z.zone_id, "name": z.name, "capacity": z.capacity, "occupied": z.occupied,
                         "free": z.get_free_spaces(), "full": not z.has_space(),
                         "allowed": [t.value for t in z.allowed_types] + (["VISITOR"] if z.visitor_zone else [])}
                        for z in self.ctx.access.zones()])

    def gate_access(self):
        """POST {"gate_id", "identifier", "identifier_type": PLATE|RFID|QR, "direction": ENTRY|EXIT}."""
        started = time.perf_counter()
        body = request.get_json(silent=True) or {}
        try:
            self.ctx.access.authenticate_gate(body.get("gate_id"), request.headers.get("X-Gate-Key", ""))
            direction = Direction(str(body.get("direction", "ENTRY")).upper())
            decision = self.ctx.access.request_access(body["gate_id"], str(body.get("identifier", "")), direction,
                                                      body.get("identifier_type", "PLATE"))
        except PermissionDenied as e:
            return jsonify({"error": str(e)}), 401
        except (DomainError, ValueError, KeyError) as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"decision": decision.result.value, "reason": decision.reason, "zone": decision.zone_id,
                        "decision_id": decision.id, "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)})

    def zone_event(self, zone_id):
        """POST {"direction": ENTRY|EXIT} from a zone entry/exit counter (UC-10)."""
        if not self.ctx.access.any_device_key_valid(request.headers.get("X-Device-Key", "")):
            return jsonify({"error": "Unknown device key"}), 401
        body = request.get_json(silent=True) or {}
        try:
            zone = self.ctx.access.counter_event(zone_id, Direction(str(body.get("direction", "")).upper()))
        except (DomainError, ValueError) as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"zone_id": zone.zone_id, "occupied": zone.occupied, "free": zone.get_free_spaces()})
