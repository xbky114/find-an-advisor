# Shared interface

Use Python 3.11+ and SQLite. From the repo root run `python -m advisor ACTION [JSON_FILE]` (one UTF-8 JSON object on stdin when no file), or `python -m advisor serve`. CLI prints a JSON result on stdout. The localhost-only server serves `www/index.html` at `/` and files under `www/`. `GET /api/state` is equivalent to `state`. `POST /api` accepts `{"action":"profile.update","data":{...}}` with application/json. Return the result object directly, errors as `{"error":"..."}` with non-2xx or nonzero exit. Reject cross-origin writes. No secrets in state.

01 owns `advisor/__init__.py`, `__main__.py`, `core.py` and server. `advisor.core.run(action: str, data: dict) -> dict` dispatches `discovery.*`, `materials.*`, `mail.*` via lazy imports of same-named modules, each exposing `handle(action, data) -> dict` with the full action string. Raise ValueError for input errors. Each backend owns its module, `references/<module>.md` with action inputs/outputs and use examples, and `tests/test_<module>*.py`. Use unittest discovery with temporary FAA_DB. Each owner records its own dependencies and install instructions. 06 consolidates docs.

## Shared persistence

01 supplies `advisor.core.connect()` returning an initialized sqlite3.Connection with sqlite3.Row, path from FAA_DB (default under user home). `advisor.core.list_records(db, kind) -> list[dict]`, `get_record(db, kind, id) -> dict | None`, `put_record(db, kind, record) -> dict` (replace/upsert full JSON, generate UUID string if no id), `delete_record(db, kind, id)`. Caller commits via `with db:` and closes connection. Use stable string ids, UTF-8, ISO timestamps. Extra fields allowed. No cross-module direct table dependencies.

`state` returns `{"profile":{...},"preferences":[],"interests":[],"experiences":[],"teachers":[],"coverage":[],"materials":[],"drafts":[],"contacts":[],"notes":[]}`. Keys are also exact record kinds. Singleton profile id `me` or {} if absent. Entries in lists have `id`. Minimum shared fields as applicable

- 01 profile has name, school, major, grade, email, phone, gpa, courses, skills, projects (list of objects), goals. `profile.update` merges direct fields. preferences, interests, experiences, contacts and notes owned by 01. Contacts reference teacher_id and/or name, email. Notes reference contact_id.
- 02 teachers have school, department, name, title, research (string), email, url (faculty page), homepage, match (`hit`|`miss`|`unknown`), directions and evidence (lists of strings), favorite (bool). Keep manual overrides effective in these fields. coverage per department. Actions include discovery.crawl, discovery.rematch, discovery.update.
- 03 materials have kind (`cv`|`letter`|`ppt`), path, optional teacher_id for personalized material. materials.create receives kind, requirements (verbatim), optional language and teacher_id. Document handoff to 04 for letter text. Use explicit allowlists for outward facts.
- 04 drafts have teacher_id, to, salutation, subject, body, attachments, status. mail.prepare uses explicit scope and effective teacher matches. Document review, confirmation, retry and export. No real sends in tests.

Coordinate additions through the action references. 05 owns `www/` and UI tests. 06 owns root SKILL.md, README, workflow references and end-to-end tests. Read spec.md for acceptance criteria.
