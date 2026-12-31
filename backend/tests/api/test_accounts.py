"""Blocking, passwords and two-step sign-in. Each test makes its own user, so the demo accounts stay as they are."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app.core import totp
from app.core.config import get_settings
from app.models import AuditLog, Notification, User
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres

AUTH, USERS = "/api/v1/auth", "/api/v1/admin/users"
FIRST, OWN, NEXT = "Synthetic-First-1!", "Quiet-Harbour-Lamp-42", "Green-Window-Tide-77"


class Person:
    """A user with their own session and network address, so their wrong guesses don't lock the other tests out."""

    def __init__(self, client, row):
        self.client = TestClient(client.app, client=(f"test-{uuid4().hex[:12]}", 1))
        self.id, self.email = row["id"], row["email"]
        self.token = None

    def login(self, password, code=None):
        body = {"email": self.email, "password": password, **({"code": code} if code else {})}
        response = self.client.post(f"{AUTH}/login", json=body)
        if response.status_code == 200:
            self.token = response.json()["access_token"]
        return response

    def headers(self, token=None):
        return {"Authorization": f"Bearer {token or self.token}"}

    def me(self, token=None):
        return self.client.get(f"{AUTH}/me", headers=self.headers(token))

    def post(self, path, **body):
        response = self.client.post(f"{AUTH}/{path}", headers=self.headers(), json=body)
        answer = response.json() if response.status_code == 200 else {}
        self.token = answer.get("access_token") or answer.get("session", {}).get("access_token") or self.token
        return response

    def change_password(self, current, new):
        return self.post("password", current_password=current, new_password=new)


@pytest.fixture
def new_person(client, auth):
    def _new(role="MEMBER", ready=True):
        options = client.get(f"{USERS}/options", headers=auth(ADMIN_A)).json()
        link = ({"plan_code": "SYN-PLAN-GOLD-01"} if role == "MEMBER" else
                {"organization_id": next(o["id"] for o in options["organizations"] if o["role"] == role)})
        row = client.post(USERS, headers=auth(ADMIN_A), json={
            "email": f"acc.{uuid4().hex[:10]}@example.test", "display_name": "Avery Sample", "role": role,
            "password": FIRST, **link}).json()
        person = Person(client, row)
        assert person.login(FIRST).status_code == 200
        if ready:
            assert person.change_password(FIRST, OWN).status_code == 200
        return person
    return _new


@pytest.fixture
def person(new_person):
    return new_person()


@pytest.fixture
def access(client, auth):
    def _access(user_id, action, email=ADMIN_A):
        return client.post(f"{USERS}/{user_id}/access", headers=auth(email), json={"action": action})
    return _access


@pytest.fixture
def reset(client, auth):
    def _reset(user_id, email=ADMIN_A):
        return client.post(f"{USERS}/{user_id}/password-reset", headers=auth(email))
    return _reset


def _code(secret, shift=0):
    return totp.code_at(secret, int(time.time() // totp.STEP_SECONDS) + shift)


@pytest.fixture
def protected(person):
    """Someone with two-step sign-in on: (person, secret, recovery codes)."""
    secret = person.post("two-step/setup", password=OWN).json()["secret"]
    # The previous step's code: the current one and the next stay unused for the test.
    done = person.post("two-step/confirm", code=_code(secret, -1))
    assert done.status_code == 200, done.text
    return person, secret, done.json()["recovery_codes"]


# --- blocking ---

def test_a_blocked_user_is_out_at_once_and_stays_out_until_unblocked(client, person, access):
    old = person.token
    assert person.me().status_code == 200
    blocked = access(person.id, "BLOCK")
    assert blocked.status_code == 200 and blocked.json()["account_status"] == "DISABLED"
    assert person.me().status_code == 401
    assert_error(person.login(OWN), 401, "INVALID_CREDENTIALS")  # the same words as for a wrong password
    assert_error(access(person.id, "BLOCK"), 409, "NO_CHANGE")
    assert latest_audit("USER_BLOCKED", person.id).event_metadata == {"from_status": "ACTIVE", "to_status": "DISABLED"}

    assert access(person.id, "UNBLOCK").json()["account_status"] == "ACTIVE"
    assert person.me(old).status_code == 401  # the old session doesn't come back to life
    assert person.login(OWN).status_code == 200 and person.me().status_code == 200


def test_only_administrators_block_and_reset_and_never_each_other(client, auth, db_session, person, access, reset):
    for email in (MEMBER_A, PROVIDER_A, AGENT_A):
        assert access(person.id, "BLOCK", email).status_code == reset(person.id, email).status_code == 403
    admin_id = db_session.scalar(select(User.id).where(User.email == ADMIN_A))
    assert_error(access(admin_id, "BLOCK"), 409, "ADMINISTRATOR_ACCOUNT")
    assert_error(reset(admin_id), 409, "ADMINISTRATOR_ACCOUNT")
    assert access(uuid4(), "BLOCK").status_code == reset(uuid4()).status_code == 404
    assert client.get(f"{AUTH}/me", headers=auth(ADMIN_A)).status_code == 200


def test_the_list_shows_which_agent_still_holds_cases(client, auth, new_person, access):
    agent = new_person("SUPPORT_AGENT")
    case = client.post("/api/v1/support-cases", headers={**auth(MEMBER_A), "Idempotency-Key": str(uuid4())}, json={
        "category": "CLAIM_INQUIRY", "summary": "Please look at my claim with me."}).json()
    client.patch(f"/api/v1/support-cases/{case['case_id']}", headers=agent.headers(),
                 json={"version": case["version"], "assign_to_me": True})
    assert access(agent.id, "BLOCK").json()["open_case_count"] == 1
    rows = client.get(USERS, params={"role": "SUPPORT_AGENT"}, headers=auth(ADMIN_A)).json()
    assert next(r for r in rows if r["id"] == agent.id)["open_case_count"] == 1


# --- passwords ---

def test_changing_the_password_ends_the_other_sessions(person):
    person.login(OWN)
    elsewhere = person.token
    person.login(OWN)
    assert person.change_password(OWN, NEXT).status_code == 200
    assert person.me().status_code == 200 and person.me(elsewhere).status_code == 401
    assert person.login(OWN).status_code == 401 and person.login(NEXT).status_code == 200
    assert latest_audit("PASSWORD_CHANGED", person.id) is not None


@pytest.mark.parametrize("new", [OWN, "avery-is-the-best-1", "SAMPLE-password-99"])
def test_an_old_or_personal_password_is_refused(person, new):
    assert_error(person.change_password(OWN, new), 422, "PASSWORD_NOT_ALLOWED")
    assert person.login(OWN).status_code == 200


def test_a_stolen_session_cannot_guess_the_password(person):
    for _ in range(5):
        assert_error(person.change_password("Wrong-Guess-000", NEXT), 422, "WRONG_PASSWORD")
    assert_error(person.change_password(OWN, NEXT), 429, "RATE_LIMITED")
    assert person.me().status_code == 200


def test_a_reset_password_works_once_for_choosing_an_own_one(client, person, reset, db_session):
    for _ in range(5):
        person.login("Forgotten-Pass-1")
    assert person.login(OWN).status_code == 429
    old = person.token
    given = reset(person.id)
    temporary = given.json()["temporary_password"]
    assert given.headers["cache-control"] == "no-store" and person.me(old).status_code == 401
    assert person.login(OWN).status_code == 401
    assert person.login(temporary).status_code == 200  # at once, although the old password was guessed too often

    assert person.me().json()["setup_pending"] is True
    for path in ("claims", "notifications", "documents"):
        assert_error(client.get(f"/api/v1/{path}", headers=person.headers()), 403, "PASSWORD_CHANGE_REQUIRED")
    assert_error(person.post("two-step/setup", password=temporary), 403, "PASSWORD_CHANGE_REQUIRED")
    assert person.change_password(temporary, NEXT).status_code == 200
    assert client.get("/api/v1/claims", headers=person.headers()).status_code == 200
    assert person.login(temporary).status_code == 401
    titles = db_session.scalars(select(Notification.title).where(Notification.user_id == UUID(person.id))).all()
    assert "An administrator reset your password" in titles
    logged = " ".join(str(m) for m in db_session.scalars(select(AuditLog.event_metadata)))
    assert temporary not in logged


def test_a_temporary_password_expires(person, reset, db_session):
    temporary = reset(person.id).json()["temporary_password"]
    db_session.execute(update(User).where(User.id == UUID(person.id)).values(
        temporary_password_expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db_session.commit()
    assert_error(person.login(temporary), 403, "TEMPORARY_PASSWORD_EXPIRED")


def test_a_password_the_administrator_typed_must_be_replaced_too(client, new_person):
    fresh = new_person(ready=False)
    assert_error(client.get("/api/v1/claims", headers=fresh.headers()), 403, "PASSWORD_CHANGE_REQUIRED")


def test_asking_for_help_tells_the_administrators_and_nobody_else(person, db_session):
    def ask(email):
        return person.client.post(f"{AUTH}/password-help", json={"email": email})
    answers = [ask(person.email), ask(person.email), ask("nobody.here@example.test"), ask(ADMIN_A)]
    assert {(a.status_code, a.text) for a in answers} == {(202, "")}
    link = f"/users?user={person.id}"
    told = db_session.scalars(select(Notification).where(Notification.link == link)).all()
    admins = db_session.scalars(select(User.id).where(User.role == "ADMIN")).all()
    assert [n.user_id for n in told] == admins  # once, although it was asked twice
    assert ask("not an email").status_code == 422
    for _ in range(12):
        last = ask("nobody.here@example.test")
    assert last.status_code == 429


# --- two-step sign-in ---

def test_codes_match_the_published_examples():
    """RFC 6238, appendix B (SHA-1), last six digits."""
    key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    for moment, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
        assert totp.code_at(key, moment // 30) == code
        assert totp.matching_step(key, code, None, now=moment + 30) == moment // 30
        assert totp.matching_step(key, code, None, now=moment + 90) is None
        assert totp.matching_step(key, code, moment // 30, now=moment) is None


def test_sign_in_asks_for_a_code_and_takes_each_once(protected):
    person, secret, _ = protected
    assert person.me().json()["two_step_enabled"] is True
    assert_error(person.login(OWN), 403, "SECOND_STEP_REQUIRED")
    assert_error(person.login("Wrong-Guess-000"), 401, "INVALID_CREDENTIALS")  # says nothing about the second step
    code = _code(secret)
    assert person.login(OWN, code).status_code == 200
    assert_error(person.login(OWN, code), 401, "INVALID_SIGN_IN_CODE")


def test_the_same_code_sent_twice_at_once_works_once(protected):
    person, secret, _ = protected
    code = _code(secret, 1)
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda _: person.login(OWN, code).status_code, range(2)))
    assert sorted(codes) == [200, 401]


def test_a_recovery_code_works_once(protected):
    person, _, recovery = protected
    assert len(set(recovery)) == 8
    assert person.login(OWN, recovery[0].upper()).status_code == 200
    assert person.me().json()["recovery_codes_left"] == 7
    assert person.login(OWN, recovery[0]).status_code == 401


def test_codes_cannot_be_guessed(protected):
    person, secret, _ = protected
    near = {_code(secret, i) for i in range(-2, 4)}
    wrong = next(c for c in (f"{n:06d}" for n in range(10)) if c not in near)
    for _ in range(5):
        assert person.login(OWN, wrong).status_code == 401
    assert_error(person.login(OWN, _code(secret, 1)), 429, "RATE_LIMITED")


def test_setup_needs_the_password_and_a_right_code(person):
    assert_error(person.post("two-step/confirm", code="123456"), 409, "TWO_STEP_STATE")
    assert_error(person.post("two-step/setup", password="Wrong-Guess-000"), 422, "WRONG_PASSWORD")
    setup = person.post("two-step/setup", password=OWN).json()
    wrong = "000000" if _code(setup["secret"]) != "000000" else "111111"
    assert_error(person.post("two-step/confirm", code=wrong), 422, "WRONG_CODE")
    assert person.login(OWN).status_code == 200  # not on yet


def test_the_qr_code_reads_as_the_setup_address(person):
    import cv2
    import numpy as np
    setup = person.post("two-step/setup", password=OWN).json()
    picture = np.array([[0 if c == "1" else 255 for c in row] for row in setup["qr_rows"]], dtype=np.uint8)
    seen, *_ = cv2.QRCodeDetector().detectAndDecode(cv2.resize(picture, None, fx=8, fy=8, interpolation=0))
    assert seen == setup["setup_uri"] and setup["secret"] in seen


def test_turning_it_off_needs_password_and_code(protected):
    person, secret, _ = protected
    assert_error(person.post("two-step/setup", password=OWN), 409, "TWO_STEP_STATE")
    assert_error(person.post("two-step/stop", password="Wrong-Guess-000", code=_code(secret)), 422, "WRONG_PASSWORD")
    assert person.post("two-step/stop", password=OWN, code=_code(secret)).status_code == 200
    assert person.me().json()["two_step_enabled"] is False and person.login(OWN).status_code == 200


def test_an_administrator_helps_someone_who_lost_the_phone(protected, access, reset):
    person, _, _ = protected
    temporary = reset(person.id).json()["temporary_password"]
    assert_error(person.login(temporary), 403, "SECOND_STEP_REQUIRED")  # a reset alone doesn't get past it
    done = access(person.id, "TURN_OFF_TWO_STEP")
    assert done.status_code == 200 and done.json()["two_step_enabled"] is False
    assert_error(access(person.id, "TURN_OFF_TWO_STEP"), 409, "NO_CHANGE")
    assert person.login(temporary).status_code == 200


def test_the_database_alone_cannot_make_codes(protected, db_session):
    person, secret, recovery = protected
    row = db_session.execute(text("SELECT CAST(u AS text) FROM users u WHERE id = :id"), {"id": person.id}).scalar()
    assert secret not in row and not any(c in row or c.replace("-", "") in row for c in recovery)
    other = get_settings().model_copy(update={"jwt_secret": type(get_settings().jwt_secret)("x" * 40)})
    salt = db_session.scalar(select(User.two_step_salt).where(User.id == UUID(person.id)))
    assert totp.secret(other, UUID(person.id), salt) != secret
