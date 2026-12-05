# Current status

_Last updated: 2026-12-05 (release 0.9.16)._

## 0.9.16 — real end for lingering abnormal cycles

- 0.9.15 set `ended_at = now` on every lingering abnormal cycle (some from June) → charts drew months of defrost on all units. Now `ended_at` = first persisted defrost `off` sample (by unit + role) within `LINGERING_MAX_SECONDS` (6 h) after `started_at`; without one: `now` only for the cycle whose defrost just ended (≤ 6 h old), otherwise `started_at` (zero length).
- Migration `0014_abnormal_cycle_end` repairs existing rows (abnormal, `recovery_started_at IS NULL`, ended) with the same rule.
- Tests: `test_old_abnormal_cycle_closed_at_its_real_defrost_end`, `test_old_abnormal_cycle_does_not_swallow_a_new_defrost`.

## 0.9.15 — one cycle per abnormal defrost

- `_evaluate_defrost`: a cycle marked `abnormal` while the defrost is still on (duration/envelope exceeded) has no `ended_at`; it is now kept as the cycle of that defrost (peaks tracked, `in_window`) instead of a new `reconstructed` cycle being opened every tick. Defrost off (or a persisted `off` sample after its start → a later defrost) sets `ended_at` on all lingering abnormal cycles.
- Trigger: Connies KH1 night defrosts (22–24 min) exceeded the approved summer model (1276 s); model re-approved 2026-12-05 with `max_defrost_seconds` 1800. Duplicate rows (e.g. cycles 1325–1329, 1334/1335) stay in the DB as history; they get `ended_at` on the first tick after upgrade.
- Tests: `test_abnormal_defrost_keeps_one_cycle_while_defrost_runs`, `test_next_defrost_after_abnormal_opens_new_cycle`.

## 0.9.14 — controller connection role (branch `fix/stale-connectivity`, not yet released)

- New optional entity role `connectivity` (stored as a string, no migration). Two kinds: on/off entity (connected while `on`, invert/value mapping honoured) or a sensor whose state is the ISO time of the last successful controller read (`%Y-%m-%dT%H:%M:%S%z`, `+02:00`, `Z`; connected while ≤ `link_max_age_seconds(offline_delay)` = max(offline delay, 120 s) old).
- With a link entity assigned, `sensor_stale` is never raised (link up: constant value is current; link down: reported as `sensor_unavailable` instead, offline/recovery delay). Without one, the 0.9.13 45-min rule is unchanged. `if not r.connected` (HA disconnect) handling unchanged.
- Shared helpers in `status_logic.py`: `parse_link_timestamp`, `link_connected`, `link_max_age_seconds`, `room_is_stale` — used by the incident engine and the dashboard (`is_stale`; link down shows status `unavailable`; timestamp link chip shows the derived connected state).
- Trigger: 2026-10-20 false `sensor_stale` alarm on unit 2 (−20.2 °C constant 18:41–19:36 while the Modbus gateway polled every 30 s).
- Tests: backend 494 passed, frontend 56 passed.
- Pending after install: assign `binary_sensor.kuche_kuhlhaus_N_modbus_verbunden` (or the planned `sensor.kuche_kuhlhaus_N_letzte_abfrage`) to units 1–3; temperature limits are still evaluated on the last (frozen) value while the link is down.

## 0.9.13 — false stale incidents, unconfirmed excursions

- Stale needs 45 min without a new reading (or the offline delay if longer) and honours `last_reported`; incident list hides unconfirmed excursions by default; re-violation of an unconfirmed incident no longer skips the violation delay.

## 0.9.12 — Home Assistant incident events

- Confirmed incidents are fired as `storage_controller_incident` events (`active`, then `closed`) so HA automations can notify; the App remains the single source of truth for incident decisions (delays, defrost grace, learned recovery).
- Outbox on the `incidents` table (`ha_notified_active_at` / `ha_notified_closed_at`, migration `0013_ha_incident_events`); delivery retried each evaluation tick while connected; pre-existing incidents backfilled as delivered.
- New module `app/ha_events.py`, `HomeAssistantRestClient.fire_event`, `HAConnectionManager._incident_tick`.
- Tests: `tests/test_ha_events.py` (10). Full suite: 476 passed.
- Also fixed: `SQLAlchemy[asyncio]>=2.0.30,<2.1` (2.1 dropped the implicit greenlet dependency → import error in CI / new images); `test_failed_scheduled_run_*` pinned to a mid-month clock (they failed on the 1st of a month before the scheduled fire time because "Run now" and the scheduler tick then target different periods — test-only issue, scheduler behaviour unchanged).
- Not yet verified on a real instance: event arrival in HA after an actual confirmed incident.

## Phases

| Phase | Scope | Status |
|------|-------|--------|
| 1 + 2 | App structure, Ingress, storage-unit CRUD, role assignment | shipped, verified on real HA |
| 3 | Independent sample collector + operational dashboard | shipped, verified |
| 4 | Incident engine + defrost-aware evaluation | shipped, verified |
| 4.5–4.7 | Retention/aggregation/storage, defrost learning + diagnostics (0.1.9–0.1.12) | shipped |
| 5 | Compact 2-page monthly PDF report (`report_mockup.png`) (0.2.x) | shipped, verified |
| 5.1 | HA history import (embedded, resumable, chunked) (0.3.0–0.3.2) | shipped |
| 5.2 | State-change state semantics + report chart redesign (0.3.3) | shipped |
| **6** | **Report scheduling + SMTP email delivery (0.4.0)** | **this release (real-SMTP verify pending)** |

## Phase 6 — scheduling & email (0.4.0)

Generates existing report types automatically and delivers them by email. No
redesign of the PDF, charts, history import, incidents, or defrost learning.

- **Tables (migration 0011):** `smtp_settings` (single row), `report_schedules`,
  `schedule_runs` (states + `UNIQUE(schedule, period)` for no-duplicate-runs + lock
  columns), `email_deliveries` (`UNIQUE(delivery_key)` + bounded retries +
  per-recipient outcome).
- **Scheduler** (`scheduler.py`, ticks every 60 s + startup catch-up): one due run
  per (schedule, period); execution lock with stale-lock recovery; restart-safe and
  idempotent (reuses immutable report artifacts via `reporting.service.generate`);
  catch-up of one missed period; `next_run_utc` kept current.
- **Period math** (`scheduling.py`): previous complete calendar month in the
  schedule's IANA timezone (DST-correct, never day subtraction).
- **SMTP** (`mailer.py`, stdlib `smtplib` in a thread): STARTTLS / implicit TLS /
  plain (opt-in insecure); cert verification on by default; mode never inferred
  from the port. Password is app-private — never returned/logged/in diagnostics;
  blank on edit preserves it, explicit clear removes it.
- **Delivery** (`delivery.py`): idempotent on `delivery_key`; retries immediate /
  +5 m / +30 m / +2 h then failed; permanent errors don't retry; per-recipient
  accepted/rejected; **a generated report is preserved even if delivery fails**.
- **States:** pending · generating · generated · sending · completed ·
  partially_failed · failed · skipped · cancelled. Generation and delivery success
  are tracked separately.
- **UI:** "Schedules & Email" page — SMTP settings (+ test connection / test email),
  schedule list, schedule editor, execution history with masked recipients and
  per-run resend/send/cancel. Full EN/DE.
- **Tests:** 231 backend (incl. `test_scheduling_math`, `test_email_transport` with a
  local fake SMTP server, `test_phase6_integration`, `test_phase6_api`), 52 frontend.

**Not yet verified on a real instance:** real SMTP delivery + a forced delivery
failure. See the Phase 6 real-instance checklist below.

## Phase 6 real-instance verification checklist

1. Enter SMTP settings (host, port, security mode, sender, credentials).
2. **Test connection** → expect success (no message sent).
3. **Send test email** to yourself → arrives, clearly labelled.
4. Create a **disabled** test schedule for one unit, recipient = yourself.
5. **Run now** → confirm it states the previous complete month, generates, and sends.
6. Verify the **PDF attachment** opens and matches the report.
7. Verify the **German subject/body** (`HACCP-Temperaturbericht – … – <Monat Jahr>`).
8. Force a delivery failure (wrong port/host) and **Run now (send)** → status shows
   `generated, delivery failed`; the report stays **downloadable**.
9. Fix SMTP and **Resend** → delivery completes; no duplicate logical delivery.
10. Confirm retry timing in execution history after a transient failure.
11. Enable the real monthly schedule.

## Earlier-phase notes

State-change semantics, defrost processing, and diagnostics are unchanged from
0.3.3; see CHANGELOG.md for the full history.
