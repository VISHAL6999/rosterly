"""CSV order-independent resolution, previews, atomic commits, and permissions."""

import copy
import json
import unittest
from rosterly.imports import prepare_import, fingerprint, ImportValidationError
from rosterly.service import change
from rosterly.scheduler import generate
import test_application as helpers

LOCATIONS = "name,area,shift,start,end,role,need\nCentral Depot,City,Day shift,09:00,17:00,Driver,1\nRiverside Depot,East,Day shift,09:00,17:00,Supervisor,1\nNorth Depot,North,,,,,\n"
EMPLOYEES = "employee_id,name,role,days,start,end,preferred_location_1,preferred_location_2,preferred_location_3\nE1,Nina New,Driver,Mon;Tue;Wed;Thu;Fri,08:00,18:00,Central Depot,Riverside Depot,North Depot\nE2,Oscar New,Supervisor,Mon;Tue;Wed;Thu;Fri,08:00,18:00,Riverside Depot,Central Depot,North Depot\n"


def files(employees=EMPLOYEES, locations=LOCATIONS):
    return [
        {"name": "people.csv", "kind": "employees", "content": employees},
        {"name": "places.csv", "kind": "locations", "content": locations},
    ]


def blank():
    return dict(
        company="Test",
        locations=[],
        employees=[],
        shifts=[],
        plans={},
        activity=[],
        version=0,
        sample=False,
    )


class BatchValidationTests(unittest.TestCase):
    def test_employee_first_resolves_batch_locations_and_ranked_preferences(self):
        before = blank()
        after, summary = prepare_import(before, files())
        self.assertEqual(before, blank())
        self.assertEqual(
            [
                summary[k]
                for k in ["locations_added", "shifts_added", "employees_added"]
            ],
            [3, 2, 2],
        )
        self.assertEqual(
            summary["employees"][0]["preferences"],
            ["Central Depot", "Riverside Depot", "North Depot"],
        )
        self.assertEqual(after["employees"][0]["external_id"], "E1")
        self.assertEqual(
            len(generate(after["employees"], after["shifts"], "2026-12-07")), 2
        )

    def test_level_requirements_drive_role_specific_assignments(self):
        employees = "name,role,days,start,end,preferred_location_1\nA,L1,Mon,09:00,17:00,Central\nB,L2,Mon,09:00,17:00,Central\nC,L1,Mon,09:00,17:00,Central\nD,L2,Mon,10:00,17:00,Central\n"
        locations = dict(
            name="levels.csv",
            kind="locations",
            content="Location,Required L1,required L2\nCentral,1,2\nUnused,0,0\n",
            staffing_start="09:00",
            staffing_end="17:00",
        )
        after, summary = prepare_import(
            blank(),
            [locations, dict(name="people.csv", kind="employees", content=employees)],
        )
        self.assertEqual(
            [(s["role"], s["need"]) for s in after["shifts"]], [("L1", 1), ("L2", 2)]
        )
        self.assertEqual(summary["locations_added"], 2)
        assignments = generate(after["employees"], after["shifts"], "2026-12-07")
        people = {e["id"]: e for e in after["employees"]}
        self.assertEqual(
            len(assignments), 2
        )  # One L2 vacancy; extra L1 cannot fill it.
        for slot, person in assignments.items():
            shift = next(s for s in after["shifts"] if slot.startswith(s["id"] + ":"))
            self.assertIn(shift["role"], people[person]["skills"])

    def test_level_requirement_errors_are_atomic(self):
        for content in [
            "Location,Required L1,Required L2\nCentral,1,-1",
            "Location,Required L1,Required L2\nCentral,1,",
            "Location,Required L1,Required L2\nCentral,1,1.5",
            "Location,Required L1,Required L2\nCentral,1,51",
            "Location,Required L1\nCentral,1",
            "Location,Required L1,Required L2\nCentral,1,0\ncentral,0,2",
            "Location,Required L1,Required L2,role\nCentral,1,0,L1",
        ]:
            with self.subTest(content=content):
                before = blank()
                with self.assertRaises(ImportValidationError):
                    prepare_import(
                        before,
                        [
                            dict(
                                name="levels.csv",
                                kind="locations",
                                content=content,
                                staffing_start="09:00",
                                staffing_end="17:00",
                            )
                        ],
                    )
                self.assertEqual(before, blank())
        for hours in [{}, dict(staffing_start="09:00", staffing_end="09:00")]:
            with self.assertRaises(ImportValidationError):
                prepare_import(
                    blank(),
                    [
                        dict(
                            name="levels.csv",
                            kind="locations",
                            content="Location,Required L1,Required L2\nCentral,1,1",
                            **hours
                        )
                    ],
                )

    def test_multiple_files_of_each_kind(self):
        input_files = [
            {
                "name": "p1.csv",
                "kind": "employees",
                "content": "name,role,days,start,end\nA,Driver,Monday,9:00,17:00",
            },
            {
                "name": "p2.csv",
                "kind": "employees",
                "content": "name,role,days,start,end\nB,Driver,Tue,09:00,17:00",
            },
            {"name": "l1.csv", "kind": "locations", "content": "name\nCentral"},
            {"name": "l2.csv", "kind": "locations", "content": "name\nNorth"},
        ]
        after, summary = prepare_import(blank(), input_files)
        self.assertEqual(summary["employees_added"], 2)
        self.assertEqual(summary["locations_added"], 2)
        self.assertEqual(after["employees"][0]["start"], "09:00")
        self.assertEqual(after["employees"][0]["days"], ["Mon"])

    def test_validation_errors_include_file_row_and_save_nothing(self):
        before = blank()
        original = copy.deepcopy(before)
        with self.assertRaises(ImportValidationError) as caught:
            prepare_import(
                before,
                files(employees=EMPLOYEES.replace("Central Depot", "Missing site")),
            )
        self.assertEqual(before, original)
        self.assertEqual(caught.exception.errors[0]["file"], "people.csv")
        self.assertEqual(caught.exception.errors[0]["row"], 2)

    def test_duplicate_people_and_files_are_rejected(self):
        after, _ = prepare_import(blank(), files())
        with self.assertRaises(ImportValidationError):
            prepare_import(after, files())
        with self.assertRaises(ImportValidationError):
            prepare_import(blank(), [files()[0], dict(files()[0], name="renamed.csv")])

    def test_distinct_ids_support_people_with_identical_names(self):
        data = "employee_id,name,role,days,start,end\nA,Jordan Lee,Driver,Mon,09:00,17:00\nB,Jordan Lee,Driver,Mon,09:00,17:00"
        after, summary = prepare_import(
            blank(), [{"name": "staff.csv", "kind": "employees", "content": data}]
        )
        self.assertEqual(summary["employees_added"], 2)
        with self.assertRaises(ImportValidationError):
            prepare_import(
                blank(),
                [
                    {
                        "name": "staff.csv",
                        "kind": "employees",
                        "content": data.replace("B,Jordan", "A,Jordan"),
                    }
                ],
            )

    def test_legacy_employee_columns_and_csv_quoted_names(self):
        data = 'name,skills,days,start,end,prefs\n"Lee, Alex",Driver,Mon,09:00,17:00,Central Depot;North Depot'
        _, summary = prepare_import(blank(), files(employees=data))
        self.assertEqual(summary["employees"][0]["name"], "Lee, Alex")
        self.assertEqual(
            summary["employees"][0]["preferences"], ["Central Depot", "North Depot"]
        )

    def test_headers_and_utf8_bom(self):
        data = "\ufeffEmployee Name,Role,Available Days,Start Time,End Time\nNina,Driver,Monday,9:00,17:00"
        after, _ = prepare_import(
            blank(), [{"name": "staff.csv", "kind": "employees", "content": data}]
        )
        self.assertEqual(after["employees"][0]["name"], "Nina")
        for content in [
            "name,name\nA,A",
            "name,typo\nA,B",
            'name\n"unclosed',
            "name,area\nA,B,C",
        ]:
            with self.subTest(content=content), self.assertRaises(
                ImportValidationError
            ):
                prepare_import(
                    blank(),
                    [{"name": "site.csv", "kind": "locations", "content": content}],
                )

    def test_existing_locations_reused_without_overwrite(self):
        after, _ = prepare_import(blank(), [files()[1]])
        original = copy.deepcopy(after["locations"])
        result, summary = prepare_import(
            after,
            [
                {
                    "name": "reuse.csv",
                    "kind": "locations",
                    "content": "name\nCentral Depot",
                }
            ],
        )
        self.assertEqual(summary["locations_added"], 0)
        self.assertEqual(summary["locations_reused"], 1)
        self.assertEqual(result["locations"], original)
        with self.assertRaises(ImportValidationError):
            prepare_import(
                after,
                [
                    {
                        "name": "reuse.csv",
                        "kind": "locations",
                        "content": "name,area\nCentral Depot,New area",
                    }
                ],
            )

    def test_repeat_location_with_distinct_shifts_supported_duplicate_shift_rejected(
        self,
    ):
        data = "name,shift,start,end,role,need\nCentral,Day,09:00,17:00,Driver,1\nCentral,Evening,17:00,21:00,Driver,1"
        after, summary = prepare_import(
            blank(), [{"name": "locations.csv", "kind": "locations", "content": data}]
        )
        self.assertEqual(summary["locations_added"], 1)
        self.assertEqual(len(after["shifts"]), 2)
        with self.assertRaises(ImportValidationError):
            prepare_import(
                blank(),
                [
                    {
                        "name": "locations.csv",
                        "kind": "locations",
                        "content": data.replace(
                            "Evening,17:00,21:00", "Day,09:00,17:00"
                        ),
                    }
                ],
            )

    def test_preference_duplicates_gaps_and_unknown_locations(self):
        for content in [
            EMPLOYEES.replace(
                "Riverside Depot,North Depot", "Central Depot,North Depot"
            ),
            EMPLOYEES.replace(
                "Central Depot,Riverside Depot,North Depot",
                ",Riverside Depot,North Depot",
            ),
            EMPLOYEES.replace("North Depot", "Unknown"),
        ]:
            with self.subTest(content=content), self.assertRaises(
                ImportValidationError
            ):
                prepare_import(blank(), files(employees=content))

    def test_batch_limits_and_bad_staffing(self):
        for batch in [
            [],
            files() * 5,
            [dict(files()[0], content="x" * 500001)],
            files(locations=LOCATIONS.replace(",Driver,1", ",Driver,1.5")),
            files(locations=LOCATIONS.replace("09:00,17:00", "09:00,09:00")),
        ]:
            with self.subTest(batch=str(batch)[:60]), self.assertRaises(
                ImportValidationError
            ):
                prepare_import(blank(), batch)

    def test_commit_requires_matching_preview_and_preserves_approved_records(self):
        state = blank()
        state["plans"] = {
            "2026-12-07": {"status": "approved", "sentinel": True},
            "2026-12-08": {"status": "draft"},
        }
        data = {
            "files": files(),
            "preview_version": 0,
            "fingerprint": fingerprint(files(), 0),
        }
        change(state, "import_batch", data)
        self.assertEqual(
            state["plans"], {"2026-12-07": {"status": "approved", "sentinel": True}}
        )
        self.assertFalse(state["sample"])
        with self.assertRaises(ValueError):
            change(blank(), "import_batch", dict(data, fingerprint="wrong"))
        with self.assertRaises(ValueError):
            change(blank(), "import_batch", dict(data, preview_version=1))

    def test_manual_edits_keep_external_employee_id(self):
        after, _ = prepare_import(blank(), files())
        person = dict(after["employees"][0], name="Updated name")
        change(after, "employee", person)
        self.assertEqual(after["employees"][0]["external_id"], "E1")


class BatchAPITests(unittest.TestCase):
    setUp = helpers.ApplicationTests.setUp
    tearDown = helpers.ApplicationTests.tearDown
    post = helpers.ApplicationTests.post
    get = helpers.ApplicationTests.get
    login = helpers.ApplicationTests.login

    def preview(self, batch=None):
        version = self.get(self.a, "/api/workspace").json["version"]
        return self.post(
            self.a,
            "/api/import/preview",
            {"version": version, "files": batch or files()},
            self.csrf_a,
        )

    def commit(self, batch, preview):
        return self.post(
            self.a,
            "/api/action",
            {
                "version": preview["version"],
                "action": "import_batch",
                "data": {
                    "files": batch,
                    "preview_version": preview["version"],
                    "fingerprint": preview["fingerprint"],
                },
            },
            self.csrf_a,
        )

    def test_level_import_preview_binds_hours_and_commits_counts(self):
        batch = [
            dict(
                name="levels.csv",
                kind="locations",
                content="Location,Required L1,Required L2\nCentral,4,2",
                staffing_start="08:00",
                staffing_end="16:00",
            )
        ]
        p = self.preview(batch)
        self.assertEqual(p.status_code, 200, p.json)
        self.assertEqual(
            [(s["role"], s["need"], s["start"]) for s in p.json["summary"]["shifts"]],
            [("L1", 4, "08:00"), ("L2", 2, "08:00")],
        )
        changed = [dict(batch[0], staffing_end="17:00")]
        self.assertEqual(self.commit(changed, p.json).status_code, 400)
        committed = self.commit(batch, p.json)
        self.assertEqual(committed.status_code, 200, committed.json)
        self.assertEqual(sum(s["need"] for s in committed.json["shifts"]), 6)

    def test_preview_is_read_only_then_commit_is_atomic_and_company_scoped(self):
        before = self.get(self.a, "/api/workspace").json
        r = self.preview()
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(self.get(self.a, "/api/workspace").json, before)
        r = self.commit(files(), r.json)
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(len(r.json["employees"]), 2)
        self.assertEqual(len(r.json["locations"]), 3)
        self.assertEqual(self.get(self.b, "/api/workspace").json["employees"], [])
        events = self.get(self.a, "/api/audit").json["events"]
        self.assertTrue(any(e["action"] == "import_batch" for e in events))

    def test_invalid_batch_returns_structured_errors_and_no_writes(self):
        before = self.get(self.a, "/api/workspace").json
        r = self.preview(files(employees=EMPLOYEES.replace("North Depot", "Missing")))
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json["errors"][0]["file"], "people.csv")
        self.assertEqual(self.get(self.a, "/api/workspace").json, before)

    def test_stale_preview_and_changed_files_cannot_commit(self):
        p = self.preview().json
        modified = files(employees=EMPLOYEES.replace("Nina New", "Different Name"))
        self.assertEqual(self.commit(modified, p).status_code, 400)
        self.app.extensions["tenant_store"](self.company_a).update(
            p["version"], lambda s: s.update(company="Changed")
        )
        self.assertEqual(self.commit(files(), p).status_code, 409)

    def test_viewer_and_anonymous_cannot_preview(self):
        self.auth.create_user(
            "Viewer",
            "view@example.test",
            helpers.PASSWORD,
            "viewer",
            company_id=self.company_a,
        )
        c = self.app.test_client()
        token = self.login(c, "view@example.test")
        for client, csrf, status in [
            (c, token, 403),
            (self.app.test_client(), None, 401),
        ]:
            self.assertEqual(
                self.post(
                    client,
                    "/api/import/preview",
                    {"version": 0, "files": files()},
                    csrf,
                ).status_code,
                status,
            )

    def test_downloaded_templates_import_together(self):
        batch = []
        for kind in ["employees", "locations"]:
            r = self.get(self.a, "/api/template?kind=" + kind)
            self.assertEqual(r.status_code, 200)
            batch.append(
                {
                    "name": kind + ".csv",
                    "kind": kind,
                    "content": r.data.decode("utf-8-sig"),
                    "staffing_start": "09:00",
                    "staffing_end": "17:00",
                }
            )
        p = self.preview(batch)
        self.assertEqual(p.status_code, 200, p.json)
        self.assertEqual(p.json["summary"]["employees_added"], 2)
        self.assertEqual(self.commit(batch, p.json).status_code, 200)
