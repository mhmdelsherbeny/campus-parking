"""Web and REST API tests (Flask test client): FR-01 role restriction, FR-08 gate API, and a smoke test
that every page renders for its role."""
import io

import pytest

from parking.web_app import create_app

from conftest import give_permit


@pytest.fixture
def client(ctx):
    app = create_app(ctx, "test-secret")
    app.config["TESTING"] = True
    return app.test_client()


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def test_AT01_web_login_roles_and_public_visitor_page(client):
    assert client.get("/visitor/pass").status_code == 200                   # no login needed
    assert client.get("/admin/config").status_code == 302                    # must log in
    page = login(client, "s1001@univ.edu", "pass1001")
    assert b"My permit" in page.data
    assert client.get("/admin/config").status_code == 403                    # student refused
    assert login(client, "s1001@univ.edu", "bad").status_code == 401


def test_AT09_gate_rest_api(client, ctx, users):
    give_permit(ctx, users["S1001"], users["A4001"])
    body = {"gate_id": "G1", "identifier": "ABC-123", "identifier_type": "PLATE", "direction": "ENTRY"}
    assert client.post("/api/gate/access", json=body).status_code == 401    # no API key
    r = client.post("/api/gate/access", json=body, headers={"X-Gate-Key": "G1-DEMO-KEY"})
    data = r.get_json()
    assert r.status_code == 200 and data["decision"] == "OPEN" and data["zone"] == "Z-A"
    assert data["elapsed_ms"] < 800
    r = client.post("/api/gate/access", json={**body, "identifier": "XYZ-999"}, headers={"X-Gate-Key": "G1-DEMO-KEY"})
    assert r.get_json()["decision"] == "DENY"
    r = client.post("/api/zones/Z-A/events", json={"direction": "ENTRY"}, headers={"X-Device-Key": "G1-DEMO-KEY"})
    assert r.get_json()["occupied"] == 2
    assert client.get("/api/zones").get_json()[0]["zone_id"] == "Z-A"


def test_member_flow_through_the_web(client, ctx):
    login(client, "s1002@univ.edu", "pass1002")
    client.post("/member/vehicles", data={"plate": "MAR-202", "make": "Kia", "model": "Rio", "color": "Red"})
    r = client.post("/member/apply", data={"semester": "current",
                                           "document": (io.BytesIO(b"%PDF-1.4 test"), "registration.pdf")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"pending review" in r.data
    assert len(ctx.permits.pending_applications()) == 1


@pytest.mark.parametrize("email,password,pages", [
    ("s1001@univ.edu", "pass1001", ["/member/", "/member/apply", "/fines/pay", "/zones"]),
    ("o3001@univ.edu", "pass3001", ["/officer/"]),
    ("a4001@univ.edu", "pass4001", ["/admin/", "/admin/permits", "/admin/disputes", "/admin/config",
                                     "/admin/reports", "/simulator/"]),
])
def test_every_page_renders(client, email, password, pages):
    login(client, email, password)
    for page in pages:
        assert client.get(page).status_code == 200, page


def test_visitor_pass_page_shows_qr(client):
    r = client.post("/visitor/pass", data={"name": "Mona Ali", "contact": "01012345678", "plate": "VIS-100",
                                           "visit_date": "2027-02-10"}, follow_redirects=True)
    assert r.status_code == 200 and b"data:image/svg+xml" in r.data and b"VP:" in r.data
