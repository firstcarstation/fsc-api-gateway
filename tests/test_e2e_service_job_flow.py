"""
End-to-end flow via the API gateway (same paths the Flutter app uses).

Steps:
  1) Register + login customer
  2) Register + login admin
  3) Create vehicle for customer
  4) Pick a catalogue service_id (public GET)
  5) Customer creates a service job
  6) Admin lists jobs and finds the new job
  7) Admin sets job status to at_garage (simulates vehicle at workshop)
  8) Admin sends issue list (title, description, price)
  9) Customer GET /issues/{job_id} sees issues
 10) Customer POST /chat/history sees issue_list message

Requires a running stack:
  - Gateway: GATEWAY_E2E_URL (default http://127.0.0.1:8080)
  - User, Vehicle, Order services reachable from gateway
  - Shared JWT_SECRET_KEY across gateway + user + order + vehicle
  - DB migrated (user roles, order schema including job_issues.photo_url if using latest code)

If /health is unreachable, tests are skipped (not failed).
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

GATEWAY = os.environ.get("GATEWAY_E2E_URL", "http://127.0.0.1:8080").rstrip("/")


@pytest.fixture(scope="module")
def gateway_client() -> httpx.Client:
    try:
        r = httpx.get(f"{GATEWAY}/health", timeout=3.0)
        r.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Gateway not reachable at {GATEWAY}: {exc}")
    return httpx.Client(timeout=60.0)


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_service_booking_admin_issues_customer_sees(gateway_client: httpx.Client) -> None:
    suffix = uuid.uuid4().hex[:10]
    cust_mobile = f"51{suffix}"[:15]
    admin_mobile = f"52{suffix}"[:15]
    password = "testpass1"
    device_id = f"e2e-{uuid.uuid4().hex[:12]}"
    fcm = "e2e-fcm-token"

    # Public catalogue (no JWT on gateway for this GET)
    cat = gateway_client.get(f"{GATEWAY}/api/o1/catalogue")
    assert cat.status_code == 200, cat.text
    services = cat.json()
    assert isinstance(services, list) and len(services) > 0, "Need at least one service in catalogue"
    service_id = services[0]["service_id"]

    # Customer
    reg_c = gateway_client.post(
        f"{GATEWAY}/api/u1/auth/register",
        json={
            "mobile_no": cust_mobile,
            "password": password,
            "full_name": "E2E Customer",
            "email": f"cust_{suffix}@example.com",
            "city": "Riyadh",
            "role_type": "customer",
            "device_id": device_id,
            "fcm_token": fcm,
        },
    )
    assert reg_c.status_code == 201, reg_c.text
    cust_profile = reg_c.json()
    cust_id = cust_profile["user_id"]
    cust_token = cust_profile["access_token"]
    assert cust_token

    # Admin
    reg_a = gateway_client.post(
        f"{GATEWAY}/api/u1/auth/register",
        json={
            "mobile_no": admin_mobile,
            "password": password,
            "full_name": "E2E Admin",
            "email": f"adm_{suffix}@example.com",
            "city": "Riyadh",
            "role_type": "admin",
            "device_id": device_id + "-a",
            "fcm_token": fcm + "a",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    admin_profile = reg_a.json()
    admin_token = admin_profile["access_token"]
    assert admin_token

    # Vehicle
    plate = f"E2E{suffix}"[-8:]
    v = gateway_client.post(
        f"{GATEWAY}/api/v1/vehicles/create",
        headers=_auth_headers(cust_token),
        json={
            "user_id": cust_id,
            "model_name": "Test Sedan",
            "plate_number": plate,
            "brand": "Test",
            "year": 2022,
        },
    )
    assert v.status_code in (200, 201), v.text
    vehicle_id = v.json()["vehicle_id"]

    # Service job
    job = gateway_client.post(
        f"{GATEWAY}/api/o1/jobs/create-service",
        headers=_auth_headers(cust_token),
        json={
            "customer_id": cust_id,
            "vehicle_id": vehicle_id,
            "service_ids": [service_id],
            "pickup_lat": 24.7136,
            "pickup_lng": 46.6753,
            "pickup_address": "E2E pickup address",
            "scheduled_at": None,
        },
    )
    assert job.status_code == 200, job.text
    job_id = job.json()["job_id"]

    # Admin sees job in list
    lst = gateway_client.post(
        f"{GATEWAY}/api/o1/jobs/list",
        headers=_auth_headers(admin_token),
        json={"page": 1, "limit": 50},
    )
    assert lst.status_code == 200, lst.text
    jobs = lst.json().get("jobs") or []
    ids = {j.get("job_id") for j in jobs}
    assert job_id in ids, f"Admin list should include new job; got {len(jobs)} jobs"

    # Advance to garage (allowed for staff in assert_job_view)
    st = gateway_client.put(
        f"{GATEWAY}/api/o1/jobs/update-status",
        headers=_auth_headers(admin_token),
        json={"job_id": job_id, "status": "at_garage"},
    )
    assert st.status_code == 200, st.text

    # Admin sends issues
    send = gateway_client.post(
        f"{GATEWAY}/api/o1/chat/send-issue-list",
        headers=_auth_headers(admin_token),
        json={
            "job_id": job_id,
            "issues": [
                {
                    "title": "Brake pads worn",
                    "description": "Front pads below minimum thickness",
                    "estimated_cost": 350.0,
                },
                {
                    "title": "AC check",
                    "description": "Weak cooling",
                    "estimated_cost": 120.0,
                },
            ],
        },
    )
    assert send.status_code == 200, send.text

    # Customer issues API
    iss = gateway_client.get(
        f"{GATEWAY}/api/o1/issues/{job_id}",
        headers=_auth_headers(cust_token),
    )
    assert iss.status_code == 200, iss.text
    issues = iss.json().get("issues") or []
    assert len(issues) == 2
    titles = {i["title"] for i in issues}
    assert "Brake pads worn" in titles
    assert "AC check" in titles

    # Chat history contains issue_list
    hist = gateway_client.post(
        f"{GATEWAY}/api/o1/chat/history",
        headers=_auth_headers(cust_token),
        json={"job_id": job_id, "page": 1, "limit": 50},
    )
    assert hist.status_code == 200, hist.text
    messages = hist.json().get("messages") or []
    types = [m.get("message_type") for m in messages]
    assert "issue_list" in types, f"Expected issue_list in chat; got types={types}"
