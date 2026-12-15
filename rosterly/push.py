"""Web Push reminders (RFC 8291 aes128gcm + VAPID) with no extra packages.

Phones get a reminder 2 minutes before clock-in, each break start and end, and
clock-out, even when Rosterly is closed. Only official push services are called.
"""

import base64
import json
import os
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PUSH_HOSTS = (
    "fcm.googleapis.com",
    "android.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "api.push.apple.com",
    ".notify.windows.com",
)


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def allowed_endpoint(endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 1000:
        return False
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and not parts.port and any(
        host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS
    )


def valid_subscription(data):
    keys = (data or {}).get("keys") or {}
    if not allowed_endpoint((data or {}).get("endpoint")):
        raise ValueError("This browser's notification service is not supported.")
    try:
        p256dh, auth = unb64url(keys["p256dh"]), unb64url(keys["auth"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("Invalid notification subscription.") from None
    if len(p256dh) != 65 or p256dh[0] != 4 or len(auth) != 16:
        raise ValueError("Invalid notification subscription.")
    return data["endpoint"], {"p256dh": keys["p256dh"], "auth": keys["auth"]}


class VapidKeys:
    def __init__(self, store):
        with store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS push_keys(id INTEGER PRIMARY KEY CHECK(id=1),private_pem TEXT NOT NULL)")
            row = db.execute("SELECT private_pem FROM push_keys WHERE id=1").fetchone()
            if not row:
                pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
                ).decode()
                db.execute("INSERT OR IGNORE INTO push_keys VALUES (1,?)", (pem,))
                row = db.execute("SELECT private_pem FROM push_keys WHERE id=1").fetchone()
        self.private = serialization.load_pem_private_key(row[0].encode(), None)
        self.public = b64url(self.private.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))

    def header(self, endpoint, contact):
        parts = urlsplit(endpoint)
        claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contact}
        signing = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}).encode()) + "." + b64url(json.dumps(claims).encode())
        r, s = decode_dss_signature(self.private.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
        token = signing + "." + b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={token}, k={self.public}"


def hkdf(salt, ikm, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload, p256dh, auth, salt=None, private=None):
    """RFC 8291 message encryption for one push message (single record)."""
    receiver = unb64url(p256dh)
    secret = unb64url(auth)
    private = private or ec.generate_private_key(ec.SECP256R1())
    sender = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver))
    ikm = hkdf(secret, shared, b"WebPush: info\x00" + receiver + sender, 32)
    salt = salt or os.urandom(16)
    key = hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(key).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack(">IB", 4096, len(sender)) + sender + body


def send(vapid, subscription, message, contact, ttl=300):
    """Send one notification. Returns the HTTP status (404/410 mean the phone unsubscribed)."""
    endpoint = subscription["endpoint"]
    if not allowed_endpoint(endpoint):
        return 400
    keys = subscription["keys"]
    body = encrypt(json.dumps(message).encode(), keys["p256dh"], keys["auth"])
    request = urllib.request.Request(endpoint, data=body, method="POST", headers={
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(ttl),
        "Urgency": "high",
        "Authorization": vapid.header(endpoint, contact),
    })
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return 0
