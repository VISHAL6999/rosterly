"""Extra verification codes for admins: email, text message (SMS) or an authenticator app.

Authenticator codes follow RFC 6238 (TOTP, SHA-1, 6 digits, 30 seconds), which Google
Authenticator, Microsoft Authenticator, 1Password and others read from a QR code.
The QR encoder below is a small, dependency-free implementation (byte mode, level M).
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
import urllib.parse
import urllib.request

METHODS = {"email": "Email code", "sms": "Text message code", "totp": "Authenticator app"}
CODE_SECONDS = 600


# Authenticator app (TOTP) ------------------------------------------------------

def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp(secret, at=None, step=30, digits=6):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    counter = int((time.time() if at is None else at) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def check_totp(secret, code, at=None, window=1):
    code = clean_code(code)
    now = time.time() if at is None else at
    return bool(code) and any(hmac.compare_digest(totp(secret, now + 30 * d), code) for d in range(-window, window + 1))


def otpauth_uri(secret, account, issuer="Rosterly"):
    label = urllib.parse.quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={urllib.parse.quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def clean_code(code):
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    return code if len(code) == 6 else ""


def new_code():
    return str(secrets.randbelow(10 ** 6)).zfill(6)


def code_hash(code):
    return hashlib.sha256(("rosterly-code:" + code).encode()).hexdigest()


def mask_phone(phone):
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return "•••-•••-" + digits[-4:] if len(digits) >= 4 else ""


def mask_email(email):
    name, _, domain = str(email or "").partition("@")
    return (name[:1] + "•••@" + domain) if domain else ""


def normalize_phone(phone):
    raw = str(phone or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not 10 <= len(digits) <= 15:
        raise ValueError("Enter a mobile number with area code, for example (213) 555-0147.")
    if raw.startswith("+"):
        return "+" + digits
    return "+1" + digits if len(digits) == 10 else "+" + digits


# Text messages ------------------------------------------------------------------

def sms_ready():
    return all(os.getenv(k) for k in ("ROSTERLY_TWILIO_SID", "ROSTERLY_TWILIO_TOKEN", "ROSTERLY_TWILIO_FROM"))


def send_sms(phone, text):
    """Send through Twilio's REST API over verified HTTPS. Raises RuntimeError on failure."""
    sid, token, sender = (os.getenv(k, "") for k in ("ROSTERLY_TWILIO_SID", "ROSTERLY_TWILIO_TOKEN", "ROSTERLY_TWILIO_FROM"))
    if not (sid and token and sender):
        raise RuntimeError("Text message codes need an SMS service. Ask your IT team to set it up, or choose email or an authenticator app.")
    body = urllib.parse.urlencode({"To": phone, "From": sender, "Body": text}).encode()
    request = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(sid)}/Messages.json",
                                     data=body, method="POST")
    request.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            json.loads(response.read() or b"{}")
    except Exception:
        raise RuntimeError("The text message could not be sent. Try again, or use another method.") from None


# QR code (byte mode, error correction level M, versions 1-10) --------------------

# version: (ec codewords per block, [(block count, data codewords per block), ...])
_LEVEL_M = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
          9: [6, 26, 46], 10: [6, 28, 50]}


def _gf_mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _gf_mul(coef, factor)
    return result


def qr_matrix(text):
    data = text.encode("utf-8")
    for version in range(1, 11):
        ec_len, groups = _LEVEL_M[version]
        capacity = sum(n * k for n, k in groups)
        count_bits = 8 if version < 10 else 16
        if 4 + count_bits + 8 * len(data) <= capacity * 8:
            break
    else:
        raise ValueError("Text too long for a QR code.")
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in reversed(range(count_bits))]
    for byte in data:
        bits += [(byte >> i) & 1 for i in reversed(range(8))]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(codewords) < capacity:
        codewords.append(pad)
        pad ^= 0xEC ^ 0x11
    blocks, pos = [], 0
    for n, k in groups:
        for _ in range(n):
            blocks.append(codewords[pos:pos + k])
            pos += k
    divisor = _rs_divisor(ec_len)
    ecc = [_rs_remainder(b, divisor) for b in blocks]
    final = []
    for i in range(max(len(b) for b in blocks)):
        final += [b[i] for b in blocks if i < len(b)]
    for i in range(ec_len):
        final += [e[i] for e in ecc]

    size = version * 4 + 17
    modules = [[False] * size for _ in range(size)]
    function = [[False] * size for _ in range(size)]

    def setf(x, y, dark):
        modules[y][x] = dark
        function[y][x] = True

    for i in range(size):
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    setf(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    align = _ALIGN[version]
    last = len(align) - 1
    for i, ax in enumerate(align):
        for j, ay in enumerate(align):
            if (i, j) in ((0, 0), (0, last), (last, 0)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def format_bits(mask):
        value = (0 << 3) | mask  # level M = 0b00
        rem = value
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        out = ((value << 10) | rem) ^ 0x5412
        bit = lambda i: (out >> i) & 1 == 1
        for i in range(6):
            setf(8, i, bit(i))
        setf(8, 7, bit(6))
        setf(8, 8, bit(7))
        setf(7, 8, bit(8))
        for i in range(9, 15):
            setf(14 - i, 8, bit(i))
        for i in range(8):
            setf(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, bit(i))
        setf(8, size - 8, True)

    format_bits(0)
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        vbits = (version << 12) | rem
        for i in range(18):
            dark = (vbits >> i) & 1 == 1
            a, b = size - 11 + i % 3, i // 3
            setf(a, b, dark)
            setf(b, a, dark)

    i = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = size - 1 - vert if upward else vert
                if not function[y][x] and i < len(final) * 8:
                    modules[y][x] = (final[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2

    masks = [
        lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
        lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
        lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
        lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
    ]

    def apply(mask):
        for y in range(size):
            for x in range(size):
                if not function[y][x] and masks[mask](x, y):
                    modules[y][x] = not modules[y][x]

    def penalty():
        score = 0
        for line in modules + [list(col) for col in zip(*modules)]:
            run, prev = 0, None
            for cell in line:
                if cell == prev:
                    run += 1
                else:
                    if run >= 5:
                        score += run - 2
                    run, prev = 1, cell
            if run >= 5:
                score += run - 2
            text = "".join("1" if c else "0" for c in line)
            score += 40 * (text.count("10111010000") + text.count("00001011101"))
        for y in range(size - 1):
            for x in range(size - 1):
                if modules[y][x] == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                    score += 3
        dark = sum(map(sum, modules))
        score += (abs(dark * 20 - size * size * 10) + size * size - 1) // (size * size) * 10 - 10
        return score

    best = None
    for mask in range(8):
        apply(mask)
        format_bits(mask)
        score = penalty()
        if best is None or score < best[0]:
            best = (score, mask)
        apply(mask)  # undo (XOR)
    apply(best[1])
    format_bits(best[1])
    return modules


def qr_svg(text, scale=6, border=4):
    modules = qr_matrix(text)
    size = len(modules)
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y in range(size) for x in range(size) if modules[y][x])
    full = size + 2 * border
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {full} {full}" width="{full * scale}" '
            f'height="{full * scale}" shape-rendering="crispEdges" role="img" aria-label="QR code">'
            f'<rect width="100%" height="100%" fill="#fff"/><path d="{path}" fill="#000" stroke="none"/></svg>')
