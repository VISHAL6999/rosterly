# Manager review and absence replacement

## Daily workflow

1. Import employee availability, skills, restrictions and ranked locations, along with location staffing requirements. Review and fix validation errors before committing. CSV and reviewed document conversion use the same import validator.
2. Select a date and **Generate schedule**. Coverage is optimized before ranked preferences; earlier approved assignments break ties. L1/L2 eligibility still requires the exact configured skill.
3. Select **Review schedule**. Each shift shows filled/requested counts, assignment eligibility checks and ranked location fit. Expand **Candidate and constraint details** to see available candidates and counts of excluded employees. Counts can overlap because a person can fail multiple requirements.
4. For an absence on a generated draft, select **Record absence**, choose the assigned employee, then review replacement options. Choose an eligible unassigned person or explicitly leave the position open. Save to mark the absent person unavailable for the entire selected date and update that one position. Other assignments remain in place.
5. Review coverage and **Approve**. Open positions require explicit gap acceptance. The approved snapshot is retained in Approval revisions.
6. Use **Export → Download CSV** or **Print / Save PDF** to distribute the approved schedule through the company's normal channel. Rosterly does not send employee notifications in this release.

Approved schedules are locked. To change one, use the existing **Reopen** action and regenerate before recording an absence. Reopening clears assignments in the draft, while the earlier approved revision remains retained. The absence operation itself does not edit approved history.

## Review behavior

The review reports actual eligibility and preference fit for current assignments. It does not reconstruct why the optimizer or a manager originally chose one person. Approved reviews use their retained roster/location snapshot. Draft reviews use the current roster. Candidate suggestions are direct replacements; they do not move someone from another position. The first ten eligible unassigned candidates are shown, ordered by preference cost, then earlier approved work, with stable name/ID tie ordering. No automatic L2-to-L1 substitution is introduced.

Gaps distinguish three situations: nobody meets the requirements; qualified people are already assigned elsewhere; or unassigned eligible people are available. A manager may need to regenerate or change assignments when coverage requires rearranging people. These facts describe the current allocation, not a legal staffing recommendation.

Absences are stored as an unavailable date on the employee record. No medical explanation is collected. Correct an accidental date through the employee editor, then regenerate/review; removing the date does not automatically reverse replacement assignments. The current model supports one daytime shift per employee per date, not partial-day absences or multiple assignments.

## Access and concurrency

Admins and schedulers can record absences; viewers can read their company's review but cannot change schedules. Save rechecks all assignments against availability, restrictions and skills, and rejects duplicate assignments or an absent/ineligible replacement. Changes are atomic; stale workspace versions are rejected. Audit events record the date and referenced employee/replacement IDs. No employee notification is implied.

## Verified on 11 December 2026

All 102 backend tests passed on Python 3.11.18, 3.13.18 and 3.14. Seven frontend workflow/rendering groups passed. Added tests cover exclusion explanations, preserved history and other assignments, date-specific unavailability, valid replacements, explicit gaps, invalid/self/double-booked replacements, stale edits, viewer/anonymous/tenant boundaries, approval and CSV export.

A disposable browser company completed review → inspect constraints → record Employee A absent → choose eligible Employee B → save → approve → download CSV. The resulting approved review showed Employee B and excluded Employee A for that date. All records were synthetic. The existing email configuration/inbox verification and public-host deployment gates remain unresolved; this release does not add a general AI assistant, employee portal, SSO, labor-rule engine or automatic publication/notifications.
