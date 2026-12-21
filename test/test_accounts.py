from apps.users.models import User


def test_member_registers_logs_in_and_sees_themselves(public_client, db):
    body = {"email": "New@Example.com", "password": "S0me-long-pass!", "first_name": "Nia"}
    response = public_client.post("/api/accounts/register/member/", body, format="json")
    assert response.status_code == 201 and response.json()["account_type"] == "MEMBER"
    assert User.objects.get().email == "new@example.com"

    creds = {"email": "new@example.com", "password": "S0me-long-pass!"}
    assert public_client.post("/api/accounts/login/", creds, format="json").status_code == 200
    assert public_client.get("/api/accounts/me/").json()["first_name"] == "Nia"


def test_duplicate_email_and_weak_password_are_refused(public_client, member):
    body = {"email": "member@example.com", "password": "S0me-long-pass!", "first_name": "X"}
    assert public_client.post("/api/accounts/register/member/", body, format="json").status_code == 400
    weak = {"email": "other@example.com", "password": "123", "first_name": "X"}
    response = public_client.post("/api/accounts/register/member/", weak, format="json")
    assert response.status_code == 400 and "password" in response.json()


def test_field_staff_registration_is_separate_from_members(public_client, db):
    body = {
        "email": "crew@example.com", "password": "S0me-long-pass!", "first_name": "Kai",
        "location": "Newcastle", "service_area": "Hunter region",
    }
    data = public_client.post("/api/accounts/register/staff/", body, format="json").json()
    assert data["account_type"] == "FIELD_STAFF"
    assert data["field_staff"] == {"location": "Newcastle", "status": "APPLIED"}
    assert public_client.post("/api/membership/subscribe/", {"plan": 1}, format="json").status_code == 403