"""Synthetic multi-location pilot, role restrictions, and full offline restore drill."""

import csv
import io
from pathlib import Path
import subprocess
import sys
import unittest
from rosterly.scheduler import eligible, slots_for, validate_assignments
import test_application as helpers

ROOT = Path(__file__).resolve().parents[1]


def pilot_files():
    sites = io.StringIO()
    writer = csv.writer(sites)
    writer.writerow(["Location", "Required L1", "Required L2"])
    labels = [f"Depot {i+1:02}" for i in range(12)]
    for label in labels:
        writer.writerow([label, 2, 1])
    people = io.StringIO()
    writer = csv.writer(people)
    writer.writerow(
        [
            "employee_id",
            "name",
            "role",
            "days",
            "start",
            "end",
            "preferred_location_1",
            "preferred_location_2",
            "preferred_location_3",
            "blocked",
            "off",
            "active",
        ]
    )
    for i in range(60):
        preferred = [labels[(i + j) % 12] for j in range(3)]
        writer.writerow(
            [
                f"PILOT-{i+1:03}",
                f"Synthetic Employee {i+1:03}",
                "L1" if i < 40 else "L2",
                "Mon;Tue;Wed;Thu;Fri",
                "10:00" if i % 10 == 0 else "08:00",
                "18:00",
                *preferred,
                labels[(i + 7) % 12],
                "2026-12-10" if i < 8 else "",
                "true" if i < 56 else "false",
            ]
        )
    return [
        dict(
            name="locations.csv",
            kind="locations",
            content=sites.getvalue(),
            staffing_start="09:00",
            staffing_end="17:00",
        ),
        dict(name="employees.csv", kind="employees", content=people.getvalue()),
    ]


class PilotAcceptanceTests(unittest.TestCase):
    setUp = helpers.ApplicationTests.setUp
    tearDown = helpers.ApplicationTests.tearDown
    post = helpers.ApplicationTests.post
    get = helpers.ApplicationTests.get
    login = helpers.ApplicationTests.login
    action = helpers.ApplicationTests.action

    def load_pilot(self):
        files = pilot_files()
        version = self.get(self.a, "/api/workspace").json["version"]
        p = self.post(
            self.a,
            "/api/import/preview",
            dict(version=version, files=files),
            self.csrf_a,
        )
        self.assertEqual(p.status_code, 200, p.json)
        result = self.post(
            self.a,
            "/api/action",
            dict(
                version=version,
                action="import_batch",
                data=dict(
                    files=files,
                    preview_version=version,
                    fingerprint=p.json["fingerprint"],
                ),
            ),
            self.csrf_a,
        )
        self.assertEqual(result.status_code, 200, result.json)
        return result.json

    def test_weekday_pilot_enforces_rules_and_keeps_other_company_empty(self):
        state = self.load_pilot()
        self.assertEqual(
            (len(state["employees"]), len(state["locations"]), len(state["shifts"])),
            (60, 12, 24),
        )
        for day in [
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
            "2026-12-10",
            "2026-12-11",
        ]:
            result = self.action(self.a, self.csrf_a, "generate", dict(date=day))
            self.assertEqual(result.status_code, 200, result.json)
            state = result.json
            assigned = state["plans"][day]["assignments"]
            self.assertEqual(len(assigned), 36)
            self.assertEqual(len(set(assigned.values())), 36)
            validate_assignments(state["employees"], state["shifts"], day, assigned)
            people = {e["id"]: e for e in state["employees"]}
            slots = {s["key"]: s for s in slots_for(state["shifts"])}
            for key, person in assigned.items():
                self.assertTrue(eligible(people[person], slots[key], day))
            approved = self.action(self.a, self.csrf_a, "approve", dict(date=day))
            self.assertEqual(approved.status_code, 200, approved.json)
            self.assertEqual(
                self.action(
                    self.a, self.csrf_a, "generate", dict(date=day)
                ).status_code,
                400,
            )
        saturday = self.action(
            self.a, self.csrf_a, "generate", dict(date="2026-12-12")
        ).json
        self.assertEqual(saturday["plans"]["2026-12-12"]["assignments"], {})
        self.assertEqual(
            self.action(
                self.a, self.csrf_a, "approve", dict(date="2026-12-12")
            ).status_code,
            400,
        )
        self.assertEqual(self.get(self.b, "/api/workspace").json["employees"], [])
        self.assertEqual(self.get(self.b, "/api/workspace").json["locations"], [])
        self.assertEqual(len(self.get(self.a, "/api/revisions").json["revisions"]), 5)

    def test_full_platform_cli_backup_restore_preserves_approvals_and_revokes_sessions(
        self,
    ):
        original = self.load_pilot()
        self.assertEqual(
            self.action(
                self.a, self.csrf_a, "generate", dict(date="2026-12-09")
            ).status_code,
            200,
        )
        self.assertEqual(
            self.action(
                self.a, self.csrf_a, "approve", dict(date="2026-12-09")
            ).status_code,
            200,
        )
        original = self.get(self.a, "/api/workspace").json
        snapshot = Path(self.temp.name) / "full-backup"
        database = Path(self.temp.name) / "registry.sqlite3"

        def cli(*arguments):
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "manage.py"),
                    "--database",
                    str(database),
                    *map(str, arguments),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result

        self.assertEqual(self.get(self.b, "/api/workspace").status_code, 200)
        cli("backup-all", "--output", snapshot)
        for path in snapshot.rglob("*.sqlite3"):
            cli("verify-backup", path)
        self.assertEqual(len(list(snapshot.rglob("workspace.sqlite3"))), 2)
        self.assertEqual(
            self.action(
                self.a, self.csrf_a, "company", dict(company="Changed after backup")
            ).status_code,
            200,
        )
        cli("restore", "--backup", snapshot / "registry.sqlite3", "--confirm")
        for cid in (self.company_a, self.company_b):
            cli(
                "restore",
                "--backup",
                snapshot / "companies" / cid / "workspace.sqlite3",
                "--company-id",
                cid,
                "--confirm",
            )
        self.assertEqual(self.get(self.a, "/api/workspace").status_code, 401)
        self.assertEqual(self.get(self.b, "/api/workspace").status_code, 401)
        self.csrf_a = self.login(self.a, "alice@example.test")
        self.csrf_b = self.login(self.b, "bob@example.test")
        self.assertEqual(self.get(self.a, "/api/workspace").json, original)
        self.assertEqual(len(self.get(self.a, "/api/revisions").json["revisions"]), 1)
        self.assertEqual(self.get(self.b, "/api/workspace").json["employees"], [])
        self.assertTrue(list(database.parent.glob("*.before-restore-*")))
