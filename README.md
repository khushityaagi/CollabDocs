# CollabDocs - Collaborative Document Platform API

API-only backend built with Django, Django REST Framework and PostgreSQL for workspaces, role-based membership, versioned documents, threaded comments, tags and audit logs.

**GitHub Repository:** https://github.com/khushityaagi/CollabDocs

**Live API:** https://collabdocs-ew36.onrender.com/api/

**Demo Video:** https://drive.google.com/file/d/1WRIxFpbZJAYwD7aak4ypSARdhSKTJfse/view?usp=sharing

**Postman Collection:** [Download API Collection](https://github.com/khushityaagi/CollabDocs/blob/main/CollabDocs%20API%20-%20Submission.postman_collection.json)

---

## 1. Setup and Installation

### Step 1: Clone the repository

```bash
git clone https://github.com/khushityaagi/CollabDocs.git
cd CollabDocs
```

### Step 2: Create and activate a virtual environment

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux/macOS:**

```bash
python -m venv .venv
source .venv/bin/activate
```

### Step 3: Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Configure PostgreSQL

Make sure PostgreSQL is running.

Create a PostgreSQL database using the database name specified in `.env.example`.

Copy the example environment file.

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**Linux/macOS:**

```bash
cp .env.example .env
```

Open `.env` and configure your PostgreSQL credentials and a secure Django `SECRET_KEY`.

### Step 5: Apply database migrations

```bash
python manage.py migrate
```

### Step 6: Start the development server

```bash
python manage.py runserver
```

**API Base URL:** `http://127.0.0.1:8000/api/`

### Step 7: Run automated tests

```bash
python manage.py test
```

The project includes 23 automated tests.

### Environment Variables

Configure the following variables in `.env`:

| Variable | Description |
|---|---|
| `SECRET_KEY` | Django secret key |
| `DEBUG` | Debug mode |
| `ALLOWED_HOSTS` | Allowed host names |
| `DB_ENGINE` | Database engine |
| `DB_NAME` | PostgreSQL database name |
| `DB_USER` | PostgreSQL username |
| `DB_PASSWORD` | PostgreSQL password |
| `DB_HOST` | Database host |
| `DB_PORT` | Database port |
| `DB_SSLMODE` | PostgreSQL SSL mode (`require` by default; `prefer` for local development if needed) |

The `.env` file is excluded from Git using `.gitignore`. Never commit real database credentials or secret keys.

---

## 2. Authentication

The API uses HTTP Basic Authentication (username and password).

In Postman, configure:

**Authorization → Basic Auth**

User registration (`POST /api/users/`) is public.

The provided Postman collection has collection-level authentication configured.

---

## 3. API Endpoints

The project implements 17 required API endpoints, along with additional functionality.

| # | Method | Endpoint | Description |
|---|---|---|---|
| 1 | POST | `/api/users/` | Register a user (public) |
| 2 | GET | `/api/users/{id}/` | Retrieve user details |
| 3 | POST | `/api/workspaces/` | Create workspace with admin membership and audit log atomically |
| 4 | GET | `/api/workspaces/` | List workspaces with filters and annotated member count |
| 5 | GET | `/api/workspaces/{id}/` | Retrieve workspace details |
| 6 | POST | `/api/workspaces/{id}/members/` | Add workspace member; 409 on duplicate and 404 for unknown user |
| 7 | GET | `/api/workspaces/{id}/stats/` | Aggregation: document counts by status, members by role and top authors |
| 8 | POST | `/api/documents/` | Create document with version 1 and audit log atomically |
| 9 | GET | `/api/documents/` | List documents with filters and search |
| 10 | GET | `/api/documents/{id}/` | Retrieve document details |
| 11 | PUT | `/api/documents/{id}/` | Update document with new version and audit log atomically |
| 12 | GET | `/api/documents/{id}/versions/` | Retrieve document version history |
| 13 | GET | `/api/documents/{id}/summary/` | Aggregation: versions, comments, unique commenters and tags |
| 14 | POST | `/api/comments/` | Create comments and threaded replies |
| 15 | GET | `/api/comments/` | List comments with filters |
| 16 | POST | `/api/documents/{id}/tags/` | Add tags to a document |
| 17 | GET | `/api/audit-logs/` | Retrieve audit logs with filters |

### Filtering and Search

**Workspace filters:**
- `is_active`
- `search`
- `created_after`
- `created_before`

**Document filters:**
- `workspace`
- `status` (CSV values using `__in`)
- `tag`
- `title` (`icontains`)
- `q` (Q-object OR search)
- `created_after`
- `created_before`
- `updated_after`
- `updated_before`

**Comment filters:**
- `document`
- `author`
- `top_level=true`
- `parent`
- `search`
- Date filters

**Audit log filters:**
- `model_name`
- `action` (CSV values)
- `object_id`
- `actor`
- `workspace`
- Date filters

### Additional Endpoints

- PATCH and DELETE on supported resources.
- Workspace deletion uses soft deletion through `is_active`.
- `GET /api/workspaces/{id}/members/`
- `GET /api/tags/`
- `GET /api/documents/{id}/tags/`

---

## 4. Role-Based Access Control

The project implements three workspace roles:

- **Admin**
- **Editor**
- **Viewer**

| Action | Admin | Editor | Viewer |
|---|:---:|:---:|:---:|
| Read workspace, documents and comments | Yes | Yes | Yes |
| Create comments | Yes | Yes | Yes |
| Create and update documents | Yes | Yes | No |
| Add tags | Yes | Yes | No |
| Delete documents | Yes | No | No |
| Edit or delete workspace | Yes | No | No |
| Add workspace members | Yes | No | No |

Non-members receive **404 Not Found** for workspace, document and comment lookups to prevent disclosure of resources they cannot access.

---

## 5. Error Response Format

API errors follow this structure:

```json
{
  "error": "<message>",
  "details": {},
  "status_code": 400
}
```

Supported HTTP error codes:

| Status Code | Meaning |
|---|---|
| 400 | Bad Request |
| 401 | Unauthorized |
| 403 | Forbidden |
| 404 | Not Found |
| 409 | Conflict |

---

## 6. Database Models and Architecture

The application contains eight database models:

1. User
2. Workspace
3. WorkspaceMember
4. Document
5. DocumentVersion
6. Comment
7. Tag
8. AuditLog

### Important Database Features

- UUID primary keys for all eight models.
- `TextChoices` for document status, workspace member roles and other enumerated fields.
- `UniqueConstraint` for workspace membership.
- Many-to-many relationship between documents and tags.
- Self-referencing foreign key for threaded comments.
- Document version history.
- Audit log records for document creation and updates.

---

## 7. Important Backend Implementations

| Requirement | Implementation |
|---|---|
| Database models and relationships | `collab/models.py` |
| UUID primary keys and constraints | `collab/models.py` |
| Request logging middleware | `collab/middleware.py` |
| Middleware registration | `config/settings.py` |
| Post-save signals | `collab/signals.py` |
| Signal registration through `ready()` | `collab/apps.py` |
| Atomic database transactions | `collab/views.py`, `collab/serializers.py` |
| SerializerMethodFields and custom validation | `collab/serializers.py` |
| Role-based permissions | `collab/permissions.py` |
| Query optimization and aggregation | `collab/views.py` |
| Error handling | `collab/exceptions.py` |

### Query Optimization

The project uses:

- `select_related()`
- `prefetch_related()`
- `Q` objects
- `Count()`
- `Max()`
- `aggregate()`
- `annotate()`
- `values_list()`

These techniques help reduce unnecessary database queries and support efficient filtering and aggregation.

---

## 8. Transaction Management

The project uses Django's `transaction.atomic()` to maintain database consistency.

Important transactional operations include:

1. Workspace creation and automatic admin membership.
2. Document creation and version creation.
3. Document updates and version history.
4. Audit log creation as part of the relevant atomic operation.

If an operation fails, the transaction is rolled back so incomplete changes are not committed.

Duplicate workspace membership is handled using `IntegrityError` and returns HTTP 409 Conflict.

Missing resources are handled with HTTP 404 Not Found.

---

## 9. Demo Helpers

These features can be demonstrated in the project video.

### Transaction Rollback Demonstration

With `DEBUG=True`, add the following request header:

```text
X-Simulate-Failure: true
```

Use it with either:

- `POST /api/workspaces/`
- `PUT /api/documents/{id}/`

The application performs database writes and then raises a simulated exception before the atomic transaction commits.

**Expected result:**

- HTTP 500 response.
- Workspace creation is rolled back.
- Workspace membership creation is rolled back.
- Audit log creation is rolled back.
- Failed document updates do not create a new version.

The header is ignored when `DEBUG=False`.

Both rollback demonstration requests are included in the Postman collection and labelled `DEMO`.

### Middleware Request Logs

Start the Django development server:

```bash
python manage.py runserver
```

Watch the terminal for request logs.

Example:

```text
[REQUEST] PUT /api/documents/<id>/ -> 200 (12.34 ms)
```

The middleware records:

- HTTP method
- Request path
- Response status code
- Request duration in milliseconds

---

## 10. Postman Collection

Import the following file into Postman:

`CollabDocs.postman_collection.json`

Run the folders in this order:

1. Users
2. Workspaces
3. Documents
4. Comments
5. Tags
6. Audit Logs

The Postman test scripts automatically save generated IDs in collection variables:

- `aliceId`
- `bobId`
- `workspaceId`
- `documentId`
- `commentId`

The collection uses Basic Authentication through the `username` and `password` variables.

Set your actual local password in Postman before running requests. Do not publish real passwords or credentials.

The default API base URL is:

```text
http://127.0.0.1:8000/api
```

Update the `baseUrl` collection variable if your server runs on a different address or port.

---

## 11. Project Structure

```text
CollabDocs/
│
├── collab/
│   ├── migrations/
│   ├── tests/
│   ├── admin.py
│   ├── apps.py
│   ├── exceptions.py
│   ├── middleware.py
│   ├── models.py
│   ├── permissions.py
│   ├── serializers.py
│   ├── signals.py
│   ├── urls.py
│   └── views.py
│
├── config/
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
├── .env.example
├── .gitignore
├── CollabDocs.postman_collection.json
├── manage.py
├── README.md
└── requirements.txt
```

---

## 12. Technology Stack

| Category | Technology |
|---|---|
| Programming Language | Python |
| Backend Framework | Django |
| API Framework | Django REST Framework |
| Database | PostgreSQL |
| Authentication | HTTP Basic Authentication |
| API Testing | Postman |
| Automated Testing | Django Test Framework |
| Version Control | Git |
| Repository Hosting | GitHub |

---

## 13. Testing

The project includes 24 automated tests covering API behavior and important backend functionality.

Run the complete test suite using:

```bash
python manage.py test
```

Expected result:

```text
Ran 24 tests

OK

