"""Rosterly 5.0: employee accounts, staff app, geofenced time clock, flags,
time card edits, reminders, and Face ID / fingerprint (passkey) sign-in."""

import base64
import hashlib
import json
import struct
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from rosterly import timeclock, push
from rosterly.application import create_app
from rosterly.webauthn import b64url, cbor_decode
from test_shift_approval import two_shift_day, DAY, MORNING

ORIGIN = "http://localhost:8788"
PASSWORD = "a long staff passphrase"
DEPOT = dict(lat=37.7749, lon=-122.4194, radius=150)


def cbor(value):
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        for size, code in ((1, 24), (2, 25), (4, 26), (8, 27)):
            if n < 1 << (8 * size):
                return bytes([major << 5 | code]) + n.to_bytes(size, "big")
    if isinstance(value, bool):
        return bytes([0xF5 if value else 0xF4])
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        return head(3, len(value.encode())) + value.encode()
    if isinstance(value, dict):
        return head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())
    raise TypeError(value)


class Phone:
    """A software stand-in for Face ID / Touch ID."""

    def __init__(self, rp_id="localhost"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = b"credential-" + bytes(range(16))
        self.rp = hashlib.sha256(rp_id.encode()).digest()
        self.count = 0

    def create(self, options, origin=ORIGIN):
        numbers = self.key.public_key().public_numbers()
        cose = cbor({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})
        auth = self.rp + bytes([0x45]) + struct.pack(">I", 0) + bytes(16) + struct.pack(">H", len(self.id)) + self.id + cose
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"], "origin": origin}).encode()
        return dict(id=b64url(self.id), clientDataJSON=b64url(client),
                    attestationObject=b64url(cbor({"fmt": "none", "attStmt": {}, "authData": auth})))

    def get(self, options, user_id, origin=ORIGIN, flags=0x05):
        self.count += 1
        auth = self.rp + bytes([flags]) + struct.pack(">I", self.count)
        client = json.dumps({"type": "webauthn.get", "challenge": options["challenge"], "origin": origin}).encode()
        signature = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return dict(id=b64url(self.id), clientDataJSON=b64url(client), authenticatorData=b64url(auth),
                    signature=b64url(signature), userHandle=b64url(user_id.encode()))


class StaffAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app(dict(MODE="trial", ORIGIN=ORIGIN, SIGNUP=True,
                                   DATABASE=str(Path(self.temp.name) / "trial-data/registry.sqlite3")))
        self.manager = self.app.test_client()
        self.post(self.manager, "/api/auth/register", dict(company="Depot Co", name="Mia Manager",
                                                            email="mia@example.com", password=PASSWORD))
        self.manager_csrf = self.login(self.manager, "mia@example.com")
        with self.app.extensions["registry"].connect() as db:
            self.company = db.execute("SELECT id FROM companies").fetchone()[0]
        self.store = self.app.extensions["tenant_store"](self.company)
        day = two_shift_day()
        for location in day["locations"]:
            location.update(DEPOT)
        version = self.store.read()["version"]
        self.store.update(version, lambda s: (s.clear(), s.update(day, version=version)))
        self.state = self.store.read()

    def tearDown(self):
        self.temp.cleanup()

    def post(self, client, path, data, csrf=None):
        headers = {"X-Rosterly-Request": "1", "Origin": ORIGIN}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return client.post(path, json=data, headers=headers, base_url=ORIGIN)

    def get(self, client, path):
        return client.get(path, base_url=ORIGIN)

    def login(self, client, email):
        response = self.post(client, "/api/auth/login", dict(email=email, password=PASSWORD))
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["csrf"]

    def signup(self, client, work_id, email):
        # Sign-up needs the work email on the employee list (People) for that Company ID.
        version = self.store.read()["version"]
        def add_email(s):
            for e in s["employees"]:
                if str(e.get("external_id", "")).casefold() == str(work_id).strip().casefold():
                    e["email"] = email
        self.store.update(version, add_email)
        return self.post(client, "/api/auth/staff-signup", dict(work_id=work_id, email=email, password=PASSWORD))

    def employee(self, ref):
        return timeclock.employee_by_ref(self.state, ref)

    # Accounts -----------------------------------------------------------------

    def test_employee_signs_up_with_work_id_and_sees_only_the_staff_app(self):
        phone = self.app.test_client()
        response = self.signup(phone, "m0", "nina@example.com")
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json["name"], self.employee("M0")["name"])
        csrf = self.login(phone, "nina@example.com")
        status = self.get(phone, "/api/auth/status").json["user"]
        self.assertEqual((status["role"], status["level"], status["employee_ref"]), ("staff", "L1", "M0"))
        self.assertFalse(status["sees_flags"])
        self.assertEqual(self.get(phone, "/api/workspace").status_code, 403)
        self.assertEqual(self.get(phone, "/api/timeclock/board").status_code, 403)
        self.assertEqual(self.post(phone, "/api/action", dict(action="generate", version=1, data={}), csrf).status_code, 403)
        me = self.get(phone, "/api/me")
        self.assertEqual(me.status_code, 200, me.json)
        self.assertEqual(me.json["employee"]["work_id"], "M0")
        self.assertEqual(me.json["status"], "off")
        # One account per work ID, and unknown IDs are refused.
        self.assertEqual(self.signup(self.app.test_client(), "M0", "other@example.com").status_code, 400)
        self.assertEqual(self.signup(self.app.test_client(), "NOPE-9", "x@example.com").status_code, 404)

    def test_roster_level_l5_waits_for_admin_and_flags_follow_level(self):
        version = self.store.read()["version"]
        self.store.update(version, lambda s: s["employees"][0].update(level="L5"))
        ref = self.store.read()["employees"][0]["external_id"]
        lead = self.app.test_client()
        self.assertEqual(self.signup(lead, ref, "lead@example.com").status_code, 201)
        self.login(lead, "lead@example.com")
        user = self.get(lead, "/api/auth/status").json["user"]
        self.assertEqual((user["role"], user["requested_level"]), ("staff", "L5"))
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET employee_ref='ADM-1' WHERE role='admin'")
        users = self.get(self.manager, "/api/users").json["users"]
        target = next(u for u in users if u["email"] == "lead@example.com")
        me = dict(confirm_id="ADM-1", confirm_password=PASSWORD)
        answer = self.post(self.manager, "/api/users/access",
                           dict(id=target["id"], role="scheduler", active=True, level="L4", **me), self.manager_csrf)
        self.assertEqual(answer.status_code, 200, answer.json)
        self.login(lead, "lead@example.com")
        self.assertEqual(self.get(lead, "/api/timecards?date=" + DAY).status_code, 200)
        self.assertEqual(self.get(lead, "/api/timeclock/board?date=" + DAY).status_code, 403)
        self.post(self.manager, "/api/users/access",
                  dict(id=target["id"], role="scheduler", active=True, level="L5", **me), self.manager_csrf)
        self.login(lead, "lead@example.com")
        self.assertEqual(self.get(lead, "/api/timeclock/board?date=" + DAY).status_code, 200)
        bad = self.post(self.manager, "/api/users/access",
                        dict(id=target["id"], role="staff", active=True, level="L5", **me), self.manager_csrf)
        self.assertEqual(bad.status_code, 400)

    # Passkeys -----------------------------------------------------------------

    def test_face_id_or_fingerprint_sign_in_after_first_password_login(self):
        phone_client = self.app.test_client()
        self.signup(phone_client, "M0", "nina@example.com")
        csrf = self.login(phone_client, "nina@example.com")
        user_id = self.get(phone_client, "/api/auth/status").json["user"]["id"]
        device = Phone()
        options = self.post(phone_client, "/api/auth/passkey/register-options", {}, csrf).json
        self.assertEqual(options["rp"]["id"], "localhost")
        self.assertEqual(options["authenticatorSelection"]["userVerification"], "required")
        saved = self.post(phone_client, "/api/auth/passkey/register", dict(device.create(options), label="Nina's phone"), csrf)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json["passkeys"][0]["label"], "Nina's phone")
        # A fresh phone session signs in with the passkey alone.
        fresh = self.app.test_client()
        options = self.post(fresh, "/api/auth/passkey/options", {}).json
        signed = self.post(fresh, "/api/auth/passkey/login", device.get(options, user_id))
        self.assertEqual(signed.status_code, 200, signed.json)
        self.assertEqual(signed.json["user"]["email"], "nina@example.com")
        self.assertEqual(self.get(fresh, "/api/me").status_code, 200)
        # Challenges are single use, other sites are refused, and biometrics are required.
        reused = self.post(self.app.test_client(), "/api/auth/passkey/login", device.get(options, user_id))
        self.assertEqual(reused.status_code, 400)
        options = self.post(fresh, "/api/auth/passkey/options", {}).json
        phished = self.post(self.app.test_client(), "/api/auth/passkey/login",
                            device.get(options, user_id, origin="https://evil.example"))
        self.assertEqual(phished.status_code, 400)
        options = self.post(fresh, "/api/auth/passkey/options", {}).json
        no_face = self.post(self.app.test_client(), "/api/auth/passkey/login", device.get(options, user_id, flags=0x01))
        self.assertEqual(no_face.status_code, 400)
        options = self.post(fresh, "/api/auth/passkey/options", {}).json
        forged = device.get(options, user_id)
        forged["signature"] = b64url(Phone().key.sign(b"x", ec.ECDSA(hashes.SHA256())))
        self.assertEqual(self.post(self.app.test_client(), "/api/auth/passkey/login", forged).status_code, 400)

    def test_cbor_decoder_reads_maps_and_negative_keys(self):
        value, end = cbor_decode(cbor({1: 2, -1: b"ab", "fmt": "none"}))
        self.assertEqual(value, {1: 2, -1: b"ab", "fmt": "none"})

    # Time clock -----------------------------------------------------------------

    def work_and_now(self, ref="M0", minutes_after_start=0):
        person = self.employee(ref)
        work = timeclock.work_for(self.state, person["id"], DAY)
        now = timeclock.moment(self.state, DAY, work["start_minute"] + minutes_after_start)
        return person, work, now

    def punch(self, person, kind, now, where=DEPOT):
        return timeclock.record_punch(self.store, self.state, person["id"], kind,
                                      dict(lat=where["lat"], lon=where["lon"], accuracy=10), "Phone", now)

    def test_assignment_shows_depot_zone_work_breaks_and_relief(self):
        person, work, _ = self.work_and_now()
        self.assertEqual(work["location_name"], "Harbor Depot")
        self.assertTrue(work["zone"].startswith("Zone") or work["zone"])
        self.assertEqual(work["shift"], MORNING)
        self.assertTrue(work["breaks"])
        self.assertTrue(work["task"])
        self.assertTrue(all("covered_by" in b for b in work["breaks"]))
        current, _ = timeclock.current_work(self.state, person["id"], timeclock.moment(self.state, DAY, work["start_minute"] - 30))
        self.assertEqual(current["work_date"], DAY)

    def test_clock_in_only_inside_the_depot_area(self):
        person, work, now = self.work_and_now()
        far = dict(lat=37.80, lon=-122.40)
        with self.assertRaisesRegex(ValueError, "km from Harbor Depot"):
            self.punch(person, "in", now, far)
        with self.assertRaisesRegex(ValueError, "not precise enough"):
            timeclock.record_punch(self.store, self.state, person["id"], "in",
                                   dict(lat=DEPOT["lat"], lon=DEPOT["lon"], accuracy=900), "Phone", now)
        with self.assertRaisesRegex(ValueError, "Turn on location"):
            timeclock.record_punch(self.store, self.state, person["id"], "in", {}, "Phone", now)
        result = self.punch(person, "in", now)
        self.assertEqual(result["work_date"], DAY)
        with self.assertRaisesRegex(ValueError, "already clocked in"):
            self.punch(person, "in", now + timedelta(minutes=1))
        with self.assertRaisesRegex(ValueError, "not on a break"):
            self.punch(person, "break_end", now + timedelta(minutes=1))

    def test_no_depot_area_set_blocks_clock_in(self):
        version = self.store.read()["version"]
        self.store.update(version, lambda s: [l.pop("lat") for l in s["locations"]])
        self.state = self.store.read()
        person, _, now = self.work_and_now()
        with self.assertRaisesRegex(ValueError, "clock-in area .* is not set up"):
            self.punch(person, "in", now)

    def test_flags_late_in_off_time_break_long_break_and_left_early(self):
        person, work, start = self.work_and_now()
        planned = work["breaks"][0]
        self.punch(person, "in", start + timedelta(minutes=12))
        off = timeclock.moment(self.state, DAY, planned["start_minute"] + 20)
        self.punch(person, "break_start", off)
        length = planned["end_minute"] - planned["start_minute"]
        self.punch(person, "break_end", off + timedelta(minutes=length + 9))
        end = timeclock.moment(self.state, DAY, work["end_minute"] - 30)
        # End any other planned breaks on time so only the intended flags appear.
        for b in work["breaks"][1:]:
            self.punch(person, "break_start", timeclock.moment(self.state, DAY, b["start_minute"]))
            self.punch(person, "break_end", timeclock.moment(self.state, DAY, b["end_minute"]))
        self.punch(person, "out", end)
        report = timeclock.day_report(self.store, self.state, DAY, end + timedelta(hours=2))
        row = next(r for r in report["people"] if r["employee"] == person["id"])
        kinds = {f["kind"] for f in row["flags"]}
        self.assertEqual(kinds, {"late_in", "break_time", "break_long", "early_out"}, row["flags"])
        late = next(f for f in row["flags"] if f["kind"] == "late_in")
        self.assertIn("12 min", late["message"])
        self.assertEqual(row["status"], "off")
        # Someone who never came in is flagged once the 5-minute grace passes.
        others = [r for r in report["people"] if r["employee"] != person["id"]]
        self.assertTrue(any(f["kind"] == "missed_in" for r in others for f in r["flags"]))

    def test_within_grace_is_not_flagged(self):
        person, work, start = self.work_and_now()
        self.punch(person, "in", start + timedelta(minutes=4))
        report = timeclock.day_report(self.store, self.state, DAY, start + timedelta(minutes=30))
        row = next(r for r in report["people"] if r["employee"] == person["id"])
        self.assertEqual(row["flags"], [])
        self.assertEqual(row["status"], "working")

    def test_manager_fixes_a_time_card_with_a_reason_and_it_is_logged(self):
        person, work, start = self.work_and_now()
        self.punch(person, "in", start + timedelta(minutes=20))
        report = self.get(self.manager, "/api/timecards?date=" + DAY).json
        row = next(r for r in report["people"] if r["employee"] == person["id"])
        punch_id = row["punches"][0]["id"]
        missing = self.post(self.manager, "/api/timecards/edit",
                            dict(date=DAY, change="move", id=punch_id, time="06:00"), self.manager_csrf)
        self.assertEqual(missing.status_code, 400)
        fixed = self.post(self.manager, "/api/timecards/edit",
                          dict(date=DAY, change="move", id=punch_id, time="06:00", reason="Badge reader was down"),
                          self.manager_csrf)
        self.assertEqual(fixed.status_code, 200, fixed.json)
        row = next(r for r in fixed.json["people"] if r["employee"] == person["id"])
        self.assertEqual(row["punches"][0]["time"], "6:00am")
        self.assertEqual(row["punches"][0]["source"], "manager")
        self.assertFalse(any(f["kind"] == "late_in" for f in row["flags"]))
        history = fixed.json["history"][0]
        self.assertEqual((history["by"], history["reason"], history["change"]), ("Mia Manager", "Badge reader was down", "move"))
        self.assertEqual(history["before"]["time"], "6:20am")
        self.assertEqual(history["after"]["time"], "6:00am")
        added = self.post(self.manager, "/api/timecards/edit",
                          dict(date=DAY, change="add", employee=person["id"], kind="out", time="15:00",
                               reason="Forgot to clock out"), self.manager_csrf)
        self.assertEqual(added.status_code, 200, added.json)
        row = next(r for r in added.json["people"] if r["employee"] == person["id"])
        self.assertEqual([p["kind"] for p in row["punches"]], ["in", "out"])
        self.assertEqual(row["worked_minutes"], 540)

    def test_flag_review_marks_it_seen(self):
        report = self.get(self.manager, "/api/timeclock/board?date=" + DAY).json
        self.assertIn("summary", report)
        with mock.patch("rosterly.timeclock.utc_now", return_value=timeclock.moment(self.state, DAY, 23 * 60)):
            report = self.get(self.manager, "/api/timeclock/board?date=" + DAY).json
        flag = next(f for r in report["people"] for f in r["flags"])
        ok = self.post(self.manager, "/api/timeclock/review", dict(date=DAY, key=flag["key"], note="Called them"), self.manager_csrf)
        self.assertEqual(ok.status_code, 200)
        with mock.patch("rosterly.timeclock.utc_now", return_value=timeclock.moment(self.state, DAY, 23 * 60)):
            report = self.get(self.manager, "/api/timeclock/board?date=" + DAY).json
        seen = next(f for r in report["people"] for f in r["flags"] if f["key"] == flag["key"])
        self.assertEqual(seen["review"]["by"], "Mia Manager")

    def test_lead_gives_work_note_shown_in_staff_app(self):
        person, _, _ = self.work_and_now()
        version = self.store.read()["version"]
        answer = self.post(self.manager, "/api/action", dict(action="mission", version=version,
                           data=dict(date=DAY, employee=person["id"], text="Charge vans 4-9 first")), self.manager_csrf)
        self.assertEqual(answer.status_code, 200, answer.json)
        self.state = self.store.read()
        self.assertEqual(timeclock.work_for(self.state, person["id"], DAY)["mission"], "Charge vans 4-9 first")
        self.assertEqual(self.state["plans"][DAY]["changes"][-1]["kind"], "mission")

    def test_location_geofence_is_saved_and_validated(self):
        location = self.state["locations"][0]
        version = self.state["version"]
        bad = self.post(self.manager, "/api/action", dict(action="location", version=version, data=dict(
            id=location["id"], name=location["name"], zone_count=len(location["zones"]), lat=95, lon=0, radius=100)), self.manager_csrf)
        self.assertEqual(bad.status_code, 400)
        good = self.post(self.manager, "/api/action", dict(action="location", version=version, data=dict(
            id=location["id"], name=location["name"], zone_count=len(location["zones"]), lat=37.1, lon=-122.2, radius=200)), self.manager_csrf)
        self.assertEqual(good.status_code, 200, good.json)
        saved = next(l for l in good.json["locations"] if l["id"] == location["id"])
        self.assertEqual((saved["lat"], saved["lon"], saved["radius"]), (37.1, -122.2, 200))

    # Reminders ----------------------------------------------------------------

    def test_reminders_two_minutes_before_each_event(self):
        person, work, start = self.work_and_now()
        items = timeclock.reminders(work)
        titles = [r["title"] for r in items]
        self.assertEqual(titles[0], "Clock in")
        self.assertEqual(titles[-1], "Clock out")
        self.assertTrue(any(t.endswith("starts") for t in titles) and any(t.endswith("ends") for t in titles))
        first = items[0]
        gap = timeclock.minute_of(self.state, DAY, first["event_at"]) - timeclock.minute_of(self.state, DAY, first["remind_at"])
        self.assertEqual(gap, 2)

    def test_push_sender_sends_each_reminder_once(self):
        phone = self.app.test_client()
        self.signup(phone, "M0", "nina@example.com")
        csrf = self.login(phone, "nina@example.com")
        receiver = ec.generate_private_key(ec.SECP256R1())
        p256dh = b64url(receiver.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        sub = dict(endpoint="https://fcm.googleapis.com/fcm/send/abc", keys=dict(p256dh=p256dh, auth=b64url(b"0123456789abcdef")))
        self.assertEqual(self.post(phone, "/api/push/subscribe", dict(sub, endpoint="https://evil.example/x"), csrf).status_code, 400)
        self.assertEqual(self.post(phone, "/api/push/subscribe", sub, csrf).status_code, 200)
        person, work, start = self.work_and_now()
        at = start - timedelta(minutes=2)
        sent = []
        with mock.patch("rosterly.application.push_send", side_effect=lambda *a: sent.append(a[2]) or 201):
            self.assertEqual(self.app.extensions["send_due_reminders"](at), 1)
            self.assertEqual(self.app.extensions["send_due_reminders"](at + timedelta(seconds=20)), 0)
        self.assertEqual(sent[0]["title"], "Clock in")

    def test_push_message_encryption_round_trip(self):
        receiver = ec.generate_private_key(ec.SECP256R1())
        public = receiver.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        secret = b"0123456789abcdef"
        body = push.encrypt(b'{"title":"Clock in"}', b64url(public), b64url(secret))
        salt, (rs, idlen) = body[:16], struct.unpack(">IB", body[16:21])
        sender = body[21:21 + idlen]
        shared = receiver.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))

        def hk(s, k, info, n):
            return HKDF(algorithm=hashes.SHA256(), length=n, salt=s, info=info).derive(k)
        ikm = hk(secret, shared, b"WebPush: info\x00" + public + sender, 32)
        plain = AESGCM(hk(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)).decrypt(
            hk(salt, ikm, b"Content-Encoding: nonce\x00", 12), body[21 + idlen:], None)
        self.assertEqual((rs, plain), (4096, b'{"title":"Clock in"}\x02'))

    def test_trial_redirects_number_address_to_localhost_for_passkeys(self):
        response = self.app.test_client().get("/", base_url="http://127.0.0.1:8788")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], ORIGIN + "/")
        policy = self.get(self.manager, "/api/auth/status").headers["Permissions-Policy"]
        self.assertIn("geolocation=(self)", policy)


if __name__ == "__main__":
    unittest.main()


class PhoneTestLinkTests(unittest.TestCase):
    LINK = "https://quiet-river-1234.trycloudflare.com"

    def test_trial_over_cloudflare_link_uses_that_name_for_passkeys(self):
        with tempfile.TemporaryDirectory() as temp:
            app = create_app(dict(MODE="trial", ORIGIN=self.LINK, SIGNUP=False,
                                  DATABASE=str(Path(temp) / "trial-data/registry.sqlite3")))
            client = app.test_client()
            headers = {"X-Rosterly-Request": "1", "Origin": self.LINK}
            self.assertEqual(client.get("/api/health", base_url=self.LINK).status_code, 200)
            # The Mac keeps using localhost (no public link, no browser warning);
            # the old numeric address forwards to localhost.
            self.assertEqual(client.get("/", base_url="http://localhost:8788").status_code, 200)
            numeric = client.get("/", base_url="http://127.0.0.1:8788")
            self.assertEqual((numeric.status_code, numeric.headers["Location"]), (302, "http://localhost:8788/"))
            local_headers = {"X-Rosterly-Request": "1", "Origin": "http://localhost:8788"}
            login = client.post("/api/auth/login", json=dict(email="nobody@example.com", password="wrong password here"),
                                headers=local_headers, base_url="http://localhost:8788")
            self.assertNotEqual(login.status_code, 403, login.json)
            crossed = client.post("/api/auth/login", json={}, headers=headers, base_url="http://localhost:8788")
            self.assertEqual(crossed.status_code, 403)
            self.assertEqual(client.get("/api/auth/status", base_url="http://localhost:8788").json["public_origin"], self.LINK)
            register = client.post("/api/auth/register", json=dict(company="X", name="Y", email="y@example.com",
                                   password=PASSWORD), headers=headers, base_url=self.LINK)
            self.assertEqual(register.status_code, 403)
            options = client.post("/api/auth/passkey/options", json={}, headers=headers, base_url=self.LINK).json
            self.assertEqual(options["rpId"], "quiet-river-1234.trycloudflare.com")
        with self.assertRaises(ValueError):
            create_app(dict(MODE="trial", ORIGIN="https://evil.example", DATABASE="/tmp/x/trial-data/registry.sqlite3"))
