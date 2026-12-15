"""Exact approved company-domain policy; syntax is not mailbox verification."""

import re

PERSONAL_DOMAINS = frozenset("""
gmail.com googlemail.com outlook.com hotmail.com live.com msn.com yahoo.com
ymail.com rocketmail.com aol.com icloud.com me.com mac.com proton.me protonmail.com
pm.me mail.com gmx.com gmx.net yandex.com yandex.ru tutanota.com tuta.com hey.com
fastmail.com hushmail.com zoho.com qq.com 163.com 126.com rediffmail.com
mailinator.com guerrillamail.com yopmail.com 10minutemail.com temp-mail.org
""".split())


class EmailPolicy:
    def __init__(self, domains, *, testing=False):
        self.testing = testing
        if isinstance(domains, str):
            domains = domains.split(",")
        self.domains = frozenset(self.domain(d) for d in domains if d.strip())
        if self.domains & PERSONAL_DOMAINS:
            raise ValueError(
                "Personal email providers cannot be approved company domains."
            )

    def domain(self, value):
        if not isinstance(value, str):
            raise ValueError("Enter a valid corporate domain.")
        raw = value.strip().lower()
        try:
            value = raw.encode("idna").decode("ascii")
        except UnicodeError:
            raise ValueError("Enter a valid corporate domain.") from None
        labels = value.split(".")
        if (
            len(value) > 253
            or len(labels) < 2
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                for x in labels
            )
        ):
            raise ValueError(
                "Enter a valid corporate domain without @, a URL, or a wildcard."
            )
        if not self.testing and (
            labels[-1] in {"test", "example", "invalid", "localhost", "local"}
            or value in {"example.com", "example.net", "example.org"}
        ):
            raise ValueError(
                "Reserved example domains cannot be used for company accounts."
            )
        return value

    def normalize_email(self, value):
        if (
            not isinstance(value, str)
            or len(value) > 254
            or value != value.strip()
            or value.count("@") != 1
        ):
            raise ValueError("Enter a valid corporate email address.")
        local, domain = value.rsplit("@", 1)
        # Deliberately support conventional ASCII mailbox names only; reject parser ambiguities.
        if len(local) > 64 or not re.fullmatch(
            r"[A-Za-z0-9!#$%&\'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&\'*+/=?^_`{|}~-]+)*",
            local,
        ):
            raise ValueError(
                "Enter a conventional corporate email address without spaces or display names."
            )
        domain = self.domain(domain)
        return local.lower() + "@" + domain

    def email(self, value, company_domain=None):
        normalized = self.normalize_email(value)
        domain = normalized.rsplit("@", 1)[1]
        if domain in PERSONAL_DOMAINS:
            raise ValueError(
                "Personal and disposable email providers are not permitted. Use your corporate email."
            )
        if domain not in self.domains:
            raise ValueError(
                "This corporate email domain is not approved. Contact the service administrator."
            )
        if company_domain and domain != company_domain:
            raise ValueError(
                "Team members must use the corporate domain approved for this company."
            )
        return normalized
