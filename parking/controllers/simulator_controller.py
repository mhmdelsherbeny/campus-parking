from __future__ import annotations

from datetime import datetime

from flask import flash, redirect, render_template, request, session, url_for

from ..models import Direction
from .base import BaseController


class SimulatorController(BaseController):
    """Stands in for the hardware and timers that are out of scope (Phase 1, Section 2): the gate controller
    with its ANPR/RFID/QR reader, the zone counters, the Scheduler, and a controllable clock (Section 10.1).
    It calls exactly the same services as the REST API. Administrator only."""
    name = "simulator"
    url_prefix = "/simulator"

    def register_routes(self) -> None:
        r = ("ADMIN",)
        self.route("/", self.page, roles=r)
        self.route("/gate", self.gate, methods=("POST",), roles=r)
        self.route("/counter", self.counter, methods=("POST",), roles=r)
        self.route("/clock", self.clock, methods=("POST",), roles=r)
        self.route("/scheduler", self.scheduler, methods=("POST",), roles=r)
        self.route("/gateway", self.gateway, methods=("POST",), roles=r)

    def page(self):
        ctx = self.ctx
        return render_template("simulator.html", gates=ctx.access.gates(), zones=ctx.access.zones(),
                               decisions=ctx.access.recent_decisions(12), sessions=ctx.access.open_sessions(),
                               outbox=ctx.notifications.outbox()[:25], now=ctx.clock.now(),
                               last_job=ctx.scheduler.last_log, last=session.pop("last_decision", None),
                               gateway=ctx.gateway, university_db=ctx.university_db)

    def gate(self):
        f = request.form
        outcome = self.attempt(lambda: self.ctx.access.request_access(
            f.get("gate_id", "G1"), f.get("identifier", ""), Direction(f.get("direction", "ENTRY")),
            f.get("identifier_type", "PLATE")))
        if outcome:
            decision = outcome.value
            session["last_decision"] = {"result": decision.result.value, "reason": decision.reason,
                                        "zone": decision.zone_id, "plate": decision.plate,
                                        "direction": decision.direction.value}
        return redirect(url_for("simulator.page"))

    def counter(self):
        f = request.form
        self.attempt(lambda: self.ctx.access.counter_event(f.get("zone_id", ""), Direction(f.get("direction"))),
                     "Zone counter event sent.")
        return redirect(url_for("simulator.page"))

    def clock(self):
        f = request.form
        if f.get("action") == "reset" or not hasattr(self.ctx.clock, "set"):
            getattr(self.ctx.clock, "reset", lambda: None)()
        else:
            try:
                self.ctx.clock.set(datetime.fromisoformat(f.get("when", "")))
            except ValueError:
                pass
        self.ctx.scheduler.tick()
        return redirect(url_for("simulator.page"))

    def scheduler(self):
        log = self.ctx.scheduler.run_daily_job()
        found = self.ctx.scheduler.run_overstay_check()
        flash(f"Scheduler ran. {log.summary()}; {len(found)} overstays.", "ok")
        return redirect(url_for("simulator.page"))

    def gateway(self):
        f = request.form
        self.ctx.gateway.decline_all = f.get("decline_all") == "on"
        self.ctx.university_db.reachable = f.get("db_down") != "on"
        flash("External system settings saved.", "ok")
        return redirect(url_for("simulator.page"))
