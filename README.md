# CollabDocs - Collaborative Document Platform API

API-only backend (Django + Django REST Framework + PostgreSQL) for workspaces, role-based
membership, versioned documents, threaded comments, tags and audit logs.

**Demo video:** <paste your Loom / Google Drive link here>

## Setup

```bash
git clone <your-repo-url> && cd collabdocs
python -m venv venv && source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

# create the database (PostgreSQL must be running)
createdb collabdocs                                    # or: psql -U postgres -c "CREATE DATABASE collabdocs;"

cp .env.example .env                                   # then edit .env with your DB password + a SECRET_KEY
python manage.py migrate                               # applies all migrations from scratch
python manage.py runserver                             # http://127.0.0.1:8000/api/
python manage.py test collab                           # optional: 23 tests
```

Environment variables (see `.env.example`): `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `DB_ENGINE`,
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`. `.env` is git-ignored.

## Authentication
HTTP Basic auth (username + password) - in Postman use *Authorization -> Basic Auth*.
Registering (`POST /api/users/`) is public. The Postman collection sets auth for you.

## Endpoints (17 required + a few extras)

| # | Method & path | Notes |
|---|---|---|
| 1 | `POST /api/users/` | register (public) |
| 2 | `GET /api/users/{id}/` | |
| 3 | `POST /api/workspaces/` | atomic: workspace + admin member + audit log |
| 4 | `GET /api/workspaces/` | filters: `is_active`, `search`, `created_after`, `created_before`; annotated member count |
| 5 | `GET /api/workspaces/{id}/` | |
| 6 | `POST /api/workspaces/{id}/members/` | 409 on duplicate (IntegrityError), 404 unknown user |
| 7 | `GET /api/workspaces/{id}/stats/` | aggregation: doc counts by status, members by role, top authors |
| 8 | `POST /api/documents/` | atomic: document + version 1 + audit log |
| 9 | `GET /api/documents/` | filters: `workspace`, `status` (csv -> `__in`), `tag`, `title` (`icontains`), `q` (Q-object OR), `created_after/before`, `updated_after/before` |
| 10 | `GET /api/documents/{id}/` | |
| 11 | `PUT /api/documents/{id}/` | atomic: update + new version + audit log |
| 12 | `GET /api/documents/{id}/versions/` | `?version_number__gte=` |
| 13 | `GET /api/documents/{id}/summary/` | aggregation: versions, comments, unique commenters, tags |
| 14 | `POST /api/comments/` | `parent` for threaded replies |
| 15 | `GET /api/comments/` | `document`, `author`, `top_level=true`, `parent`, `search`, dates |
| 16 | `POST /api/documents/{id}/tags/` | body `{"tags": ["a","b"]}` -> get_or_create + `doc.tags.add()` |
| 17 | `GET /api/audit-logs/` | `model_name`, `action` (csv), `object_id`, `actor`, `workspace`, dates |

Extras: `PATCH/DELETE` on most resources (workspace delete = soft delete via `is_active`),
`GET /workspaces/{id}/members/`, `GET /tags/`, `GET /documents/{id}/tags/`.

## Roles (WorkspaceMember.role)
| Action | admin | editor | viewer |
|---|:-:|:-:|:-:|
| Read workspace / documents / comments | yes | yes | yes |
| Comment | yes | yes | yes |
| Create / update documents, add tags | yes | yes | no |
| Delete documents, edit / delete workspace, add members | yes | no | no |

Non-members get **404** on workspace/document/comment lookups (they can't even see they exist).

## Error format
Every error is `{"error": "<message>", "details": {...}, "status_code": <n>}` with 400 / 401 / 403 / 404 / 409.

## Where the brief's requirements live
| Requirement | File |
|---|---|
| 8 models, UUID PKs, TextChoices, `UniqueConstraint`, M2M, self-FK | `collab/models.py` |
| Request logging middleware | `collab/middleware.py` (registered in `config/settings.py`) |
| `post_save` signal -> AuditLog (`_state.adding`) | `collab/signals.py`, connected in `collab/apps.py::ready()` |
| `transaction.atomic()` for workspace+member, document+version, audit | `collab/views.py`, `collab/serializers.py` |
| `SerializerMethodField` x4, custom validation x5 | `collab/serializers.py` |
| `select_related`, `Q`, `Count`/`Max`/`aggregate`/`annotate`, `values_list` | `collab/views.py`, `collab/permissions.py` |
| IntegrityError -> 409, DoesNotExist -> 404 | `collab/views.py`, `collab/exceptions.py` |

## Demo helpers (for the video)
* **Rollback demo** - with `DEBUG=True`, add header `X-Simulate-Failure: true` to `POST /api/workspaces/`
  or `PUT /api/documents/{id}/`. The writes happen, then an exception fires *before* the atomic block commits.
  You get a 500 and nothing is saved (no workspace/member/audit row; no new version).
  The header is ignored when `DEBUG=False`. Both requests are in the Postman collection, labelled `DEMO`.
* **Middleware logs** - watch the `runserver` terminal: `[REQUEST] PUT    /api/documents/<id>/ -> 200 (12.34 ms)`.

## Postman
Import `CollabDocs.postman_collection.json`. Run the folders top-to-bottom
(Users -> Workspaces -> Documents -> Comments -> Tags -> Audit Logs); ids are stored in collection variables
by test scripts. Change `baseUrl` if your server is not on port 8000.
