# Aggregate clearance-day observation schema

The accompanying CSV is synthetic. Its thirty rows describe simulated clearance cohorts, not students or observations collected from an institution. The first twenty are calibration days and the last ten are held out. Five days contain permanent registrar closure. It contains 715 arrivals, 1,997 admissions and 567 completions.

## Reproduction
From the project root: set `PYTHONPATH=backend` and run `python -m campusflow.operations` to regenerate the demonstration CSV. It uses a fixed configuration-generation seed (10102026), profile seeds 620000–620029, Adaptive routing, service multipliers in [1.17, 1.33], walking-pace multipliers in [0.80, 0.90], varied arrival patterns/demand/deadlines/capacities and scheduled incidents. These values are generator metadata, **not** measured real parameters. Calibration replications use separate seed bands starting at 950000 (fit) and 960000 (holdout).

## Required columns, in order

| Column | Meaning |
|---|---|
| day_id | Anonymous unique code, 1–32 ASCII letters/digits/hyphen/underscore, first character alphanumeric. |
| split | fit or holdout. Use genuinely separate dates/cohorts. At least three rows per split, 36 total maximum. |
| preset | standard (spread arrivals) or peak (arrival surge). |
| students | Number of arrivals in this modeled cohort, integer 4–36. |
| incident | none, finance_closure, library_closure, registrar_closure. Use only if the actual disruption pattern corresponds to the model's documented schedule. |
| deadline | Minutes after start of the modeled day, integer 20–220. |
| capacity_delta | Uniform baseline counter adjustment from catalog capacity, integer -1–2; use only for days with this staffing pattern. |
| observed_wait | Mean observed queue-to-admission wait across *admitted visits*, finite numeric 0–240 minutes. |
| observed_visits | Number of admitted visits with measured waits, integer 1–3×students and at least 3×observed_completed. A completed clearance requires finance (or authorized backup), library and registrar. |
| observed_completed | Students who obtained all approvals by the 240-minute horizon, 0–students. |
| observed_on_time | Completed by the specified global deadline, 0–observed_completed. |

For actual campus validation, obtain authorization, define an observation protocol, collect deidentified aggregate data at matching offices/conditions, account for missing queue observations and incomplete clearance, and reserve separate dates before fitting. Do not include private names, IDs, document contents, case notes or raw tracking data. The demo's simplified clearance rules and arrival patterns may be inadequate for a real campus; do not coerce incompatible records into this schema. Imported observations are not verified as genuine simply because they pass schema validation.
