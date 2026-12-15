"""Passkeys (Face ID, Touch ID, fingerprint, Windows Hello) with WebAuthn.

Only what Rosterly needs: platform passkeys with user verification, attestation
"none", and ES256 / RS256 / EdDSA public keys. The private key never leaves the
phone; the server stores the public key and checks each signed challenge.
"""

import base64
import hashlib
import json
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa

ALGORITHMS = (-7, -257, -8)
FLAG_UP, FLAG_UV, FLAG_AT = 0x01, 0x04, 0x40


class PasskeyError(ValueError):
    pass


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text):
    if not isinstance(text, str) or len(text) > 8192:
        raise PasskeyError("Invalid passkey data.")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        raise PasskeyError("Invalid passkey data.") from None


def cbor_decode(data, offset=0, depth=0):
    """Decode one CBOR item; returns (value, next_offset)."""
    if depth > 16 or offset >= len(data):
        raise PasskeyError("Invalid passkey data.")
    first = data[offset]
    major, info = first >> 5, first & 0x1F
    offset += 1
    if info < 24:
        value = info
    elif info in (24, 25, 26, 27):
        size = {24: 1, 25: 2, 26: 4, 27: 8}[info]
        if offset + size > len(data):
            raise PasskeyError("Invalid passkey data.")
        value = int.from_bytes(data[offset:offset + size], "big")
        offset += size
    else:
        raise PasskeyError("Unsupported passkey data.")
    if major == 0:
        return value, offset
    if major == 1:
        return -1 - value, offset
    if major in (2, 3):
        if offset + value > len(data):
            raise PasskeyError("Invalid passkey data.")
        chunk = data[offset:offset + value]
        return (bytes(chunk) if major == 2 else chunk.decode()), offset + value
    if major == 4:
        items = []
        for _ in range(value):
            item, offset = cbor_decode(data, offset, depth + 1)
            items.append(item)
        return items, offset
    if major == 5:
        result = {}
        for _ in range(value):
            key, offset = cbor_decode(data, offset, depth + 1)
            item, offset = cbor_decode(data, offset, depth + 1)
            result[key] = item
        return result, offset
    if major == 6:
        return cbor_decode(data, offset, depth + 1)
    if major == 7:
        return {20: False, 21: True, 22: None}.get(value), offset
    raise PasskeyError("Unsupported passkey data.")


def public_key(cose):
    key, _ = cbor_decode(cose)
    if not isinstance(key, dict):
        raise PasskeyError("Unsupported passkey key.")
    kty, alg = key.get(1), key.get(3)
    if kty == 2 and alg == -7 and key.get(-1) == 1:
        x, y = key.get(-2), key.get(-3)
        if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == len(y) == 32):
            raise PasskeyError("Unsupported passkey key.")
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04" + x + y)
    if kty == 3 and alg == -257:
        n, e = key.get(-1), key.get(-2)
        return rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(n, "big")).public_key()
    if kty == 1 and alg == -8 and key.get(-1) == 6:
        return ed25519.Ed25519PublicKey.from_public_bytes(key.get(-2))
    raise PasskeyError("This device's passkey type is not supported.")


def verify_signature(cose, signature, message):
    key = public_key(cose)
    try:
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        elif isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
        else:
            key.verify(signature, message)
    except InvalidSignature:
        raise PasskeyError("Face ID or fingerprint sign-in could not be verified.") from None


def client_data(raw, kind, challenge, origin):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise PasskeyError("Invalid passkey data.") from None
    if not isinstance(data, dict) or data.get("type") != kind:
        raise PasskeyError("Invalid passkey response.")
    if data.get("challenge") != challenge:
        raise PasskeyError("This sign-in request expired. Try again.")
    if data.get("origin") != origin:
        raise PasskeyError("This passkey was made for a different website.")
    return data


def auth_data(raw, rp_id):
    if len(raw) < 37:
        raise PasskeyError("Invalid passkey data.")
    if raw[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise PasskeyError("This passkey was made for a different website.")
    flags = raw[32]
    if not flags & FLAG_UP or not flags & FLAG_UV:
        raise PasskeyError("Face ID, fingerprint or device PIN is required.")
    (count,) = struct.unpack(">I", raw[33:37])
    return flags, count


def verify_registration(response, challenge, origin, rp_id):
    """Return (credential_id, cose_public_key, sign_count)."""
    raw_client = unb64url(response.get("clientDataJSON"))
    client_data(raw_client, "webauthn.create", challenge, origin)
    attestation, _ = cbor_decode(unb64url(response.get("attestationObject")))
    if not isinstance(attestation, dict) or not isinstance(attestation.get("authData"), bytes):
        raise PasskeyError("Invalid passkey data.")
    data = attestation["authData"]
    flags, count = auth_data(data, rp_id)
    if not flags & FLAG_AT or len(data) < 55:
        raise PasskeyError("Invalid passkey data.")
    (length,) = struct.unpack(">H", data[53:55])
    credential = data[55:55 + length]
    if len(credential) != length or not 16 <= length <= 1023:
        raise PasskeyError("Invalid passkey data.")
    _, end = cbor_decode(data, 55 + length)
    cose = bytes(data[55 + length:end])
    public_key(cose)  # rejects unsupported key types now, not at sign-in
    if b64url(credential) != response.get("id"):
        raise PasskeyError("Invalid passkey data.")
    return b64url(credential), cose, count


def verify_assertion(response, challenge, origin, rp_id, cose, stored_count):
    raw_client = unb64url(response.get("clientDataJSON"))
    client_data(raw_client, "webauthn.get", challenge, origin)
    data = unb64url(response.get("authenticatorData"))
    _, count = auth_data(data, rp_id)
    signature = unb64url(response.get("signature"))
    verify_signature(cose, signature, data + hashlib.sha256(raw_client).digest())
    if count and stored_count and count <= stored_count:
        raise PasskeyError("This passkey may have been copied. Sign in with your password.")
    return count
