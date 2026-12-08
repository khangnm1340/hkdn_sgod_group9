# OCR + Face Annotation Platform
## Database Schema and API Contract — v1 proposal

**Status:** Draft for team review  
**Stack:** React + TypeScript · Django + Django REST Framework · PostgreSQL · local file storage

> **Update 08/12/2026.** All data is in **PostgreSQL** and all files in the local folder `backend/storage/` (MongoDB and MinIO were removed). Each app has one migration `0001_initial` for its current tables. There are no member roles (section 12.2). The image editor renders with **Three.js**. Section 11 is the storage design.


This document defines the first implementation contract for the platform. It is intentionally a modular monolith: one Django backend, one React frontend, one PostgreSQL database, and one local media-storage volume. It does not require microservices or a task queue for the first milestone.

---

## 1. Scope and assumptions

### In scope for v1

- User authentication.
- Dataset creation and membership/permissions.
- Uploading and displaying images.
- Drawing rectangular OCR regions and face boxes.
- Saving, editing, deleting, and retrieving annotations.
- Basic annotation review (pending, approved, rejected).
- Importing a ZIP of images, optionally with existing annotations.
- Exporting a dataset with its images and annotations.

### Explicitly out of scope for v1

- Running OCR or face-detection machine-learning models.
- Polygon, brush, keypoint, or video annotation.
- Cloud object storage.
- Real-time collaborative drawing on the same image.
- Background workers and asynchronous import/export. Add these only if synchronous processing becomes too slow.

### Decisions to confirm before implementation

1. This proposal uses **rectangular bounding boxes** for both OCR and face annotations.
2. It proposes a small, versioned JSON format named `annotation-platform` for import/export. It is not COCO or ICDAR. Add a COCO/ICDAR adapter if the course dataset requires one.
3. OCR transcription may be an empty string while work is in progress. Face annotations have no transcription.
4. ~~Dataset roles are `owner`, `annotator`, and `reviewer`.~~ Removed: there are no roles. The project owner (`created_by`) manages the project; a user given a job works on that job (section 12.2).
5. New accounts may self-register in a closed/demo environment; disable public registration and provision accounts through an administrator for a restricted deployment.

---

## 2. Architecture boundaries

```text
React + TypeScript
  ├── Login / account screens
  ├── Dataset and member management
  ├── Image viewer and annotation editor
  └── API client
          │ HTTPS / JSON / multipart uploads
          ▼
Django + Django REST Framework
  ├── accounts       authentication and user profile
  ├── datasets       datasets, members, and images
  ├── annotations    OCR regions, face boxes, review state
  └── imports        ZIP validation, import, and export
          │                         │
          ▼                         ▼
PostgreSQL                    Local file storage
users, datasets,              original image files,
members, images,              staged ZIP files,
annotations, imports          generated exports
```

The database stores image metadata and file paths. It does **not** store image bytes. Keep uploaded files in `MEDIA_ROOT` on a persistent disk/volume, and keep that directory out of Git.

Suggested Django apps:

```text
backend/
├── config/
├── accounts/
├── datasets/
├── annotations/
└── imports/
```

---

## 3. Database schema

Use UUID primary keys for domain records so IDs are not tied to sequential database counters. Use Django's custom user model from the very first migration; changing `AUTH_USER_MODEL` after creating migrations is difficult.

### 3.1 User

Use a custom Django user model derived from `AbstractUser` with email as the login identifier.

| Field | Type | Rules / purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `email` | Email, max 254 | Required, unique; login identifier |
| `password` | Django password field | Store only Django's password hash; never plaintext |
| `first_name` | varchar(150) | Optional |
| `last_name` | varchar(150) | Optional |
| `is_active` | boolean | Account enabled/disabled |
| `is_staff` | boolean | Django admin access; not the same as dataset owner |
| `date_joined` | datetime | Created timestamp |

Do not build a second password system. Use Django's built-in password hashing and authentication facilities.

### 3.2 Dataset

| Field | Type | Rules / purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `name` | varchar(150) | Required |
| `description` | text | Optional; blank allowed |
| `created_by_id` | FK → User | Original creator; protect from accidental deletion |
| `created_at` | datetime | Set automatically |
| `updated_at` | datetime | Updated automatically |

A dataset is the container for images and dataset membership. The creator is automatically added as an `owner` in `DatasetMembership` in the same database transaction that creates the dataset.

### 3.3 DatasetMembership (removed)

> **Đã bỏ:** không còn role (owner / annotator / reviewer) và bảng `dataset_members`. Owner của project là `datasets.created_by`; người được giao job (`jobs.assignee_id`) mở được project và làm trong job của mình. Xem mục 12.2.

This joins users to datasets and defines what each user can do.

| Field | Type | Rules / purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `dataset_id` | FK → Dataset | Cascade when dataset is deleted |
| `user_id` | FK → User | Cascade when account is deleted, subject to account-retention policy |
| `role` | varchar(20) | `owner`, `annotator`, or `reviewer` |
| `added_by_id` | FK → User | User who added this member; nullable for system-created membership |
| `created_at` | datetime | Membership creation time |

**Constraint:** unique `(dataset_id, user_id)`. Each dataset must retain at least one owner. Enforce that rule in the service/API layer when changing or deleting memberships.

Role permissions:

| Action | Owner | Annotator | Reviewer |
|---|:---:|:---:|:---:|
| View dataset and images | Yes | Yes | Yes |
| Upload/delete images | Yes | No | No |
| Add/remove members and change roles | Yes | No | No |
| Create annotations | Yes | Yes | No |
| Edit/delete pending annotations | Yes | Yes | No |
| Review (approve/reject) annotations | Yes | No | Yes |
| Delete dataset | Yes | No | No |
| Export dataset | Yes | Yes | Yes |

For v1, annotators may edit pending annotations in their dataset. Approved/rejected annotations are locked to annotators; an owner may correct them, which resets their review state to `pending`.

### 3.4 Image

| Field | Type | Rules / purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `dataset_id` | FK → Dataset | Parent dataset |
| `file` | ImageField | Local storage path; not a database blob |
| `original_filename` | varchar(255) | Filename supplied by uploader |
| `width` | positive integer | Actual pixel width, read from the image |
| `height` | positive integer | Actual pixel height, read from the image |
| `mime_type` | varchar(100) | Verified content type, not blindly trusted from filename |
| `size_bytes` | positive bigint | File size |
| `sha256` | char(64) | Content checksum for integrity/deduplication |
| `uploaded_by_id` | FK → User | User who uploaded the image |
| `created_at` | datetime | Upload time |

Indexes: `(dataset_id, created_at)` and `(dataset_id, original_filename)`. The stored file path should use a generated UUID, not the raw user-supplied filename, for example `datasets/<dataset-uuid>/images/<image-uuid>.jpg`.

Only accept supported raster image formats selected by the team (for example JPEG and PNG). Verify the actual file contents, decode the image, enforce upload size/dimension limits, and calculate dimensions/checksum on the server.

### 3.5 Annotation

Use one `Annotation` table with a `kind` field instead of separate OCR and face tables. Both annotation types share the same geometry and lifecycle; the type-specific difference is the OCR transcription.

| Field | Type | Rules / purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `image_id` | FK → Image | Image containing the region |
| `kind` | varchar(10) | `ocr` or `face` |
| `x1` | decimal(12,3) | Left coordinate in original-image pixels |
| `y1` | decimal(12,3) | Top coordinate in original-image pixels |
| `x2` | decimal(12,3) | Right coordinate in original-image pixels |
| `y2` | decimal(12,3) | Bottom coordinate in original-image pixels |
| `transcription` | text, nullable | OCR text; null for face; empty string allowed for unfinished OCR |
| `status` | varchar(10) | `pending`, `approved`, or `rejected`; default `pending` |
| `created_by_id` | FK → User | Original author |
| `updated_by_id` | FK → User | Most recent editor |
| `reviewed_by_id` | nullable FK → User | Reviewer, if reviewed |
| `reviewed_at` | nullable datetime | Review time |
| `review_comment` | text | Optional reviewer comment |
| `version` | positive integer | Starts at 1; increments on every successful edit/review update |
| `created_at` | datetime | Creation time |
| `updated_at` | datetime | Last update time |

Geometry convention:

- Origin `(0, 0)` is the top-left corner of the original image.
- `x1, y1` is the top-left of the box; `x2, y2` is the bottom-right.
- Require `0 <= x1 < x2 <= image.width` and `0 <= y1 < y2 <= image.height`.
- The frontend converts displayed canvas coordinates to original-image coordinates before sending the request. The backend repeats all validation.

Database check constraints should enforce non-negative `x1/y1`, `x2 > x1`, and `y2 > y1`. The serializer/service must enforce the upper bounds using the related image's width and height.

Type rules:

- `kind = ocr`: `transcription` must not be null; it may be `""` until transcribed.
- `kind = face`: `transcription` must be null.
- A change to geometry or transcription resets `status` to `pending` and clears reviewer fields.

Indexes: `(image_id, kind)`, `(image_id, status)`, and `(created_by_id, created_at)`.

### 3.6 ImportBatch

A small staging record makes the import preview/confirm workflow possible without creating half a dataset.

| Field | Type | Rules / purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `uploaded_by_id` | FK → User | User who submitted the ZIP |
| `dataset_name` | varchar(150) | Proposed dataset name |
| `archive_file` | FileField | ZIP in temporary local staging storage |
| `status` | varchar(12) | `validated`, `failed`, or `imported` |
| `validation_report` | JSONB | Summary, errors, and warnings from validation |
| `dataset_id` | nullable FK → Dataset | Set after successful confirmation |
| `created_at` | datetime | Upload time |
| `expires_at` | datetime | When unused staged files may be cleaned up |

Do not create the Dataset/Image/Annotation records until the user confirms a successful validation report. Confirmation should run in a transaction and clean up staged files on success or expiry.

### 3.7 Relationships overview

```text
User 1 ───── * Dataset (created_by)
User * ───── * Dataset (through DatasetMembership)
Dataset 1 ── * Image
Image 1 ──── * Annotation
User 1 ───── * Annotation (created_by / updated_by / reviewed_by)
User 1 ───── * ImportBatch
ImportBatch 0..1 ── 1 Dataset (after import)
```

### 3.8 Delete behavior

- Deleting a dataset deletes its membership, image records, and annotation records.
- Deleting an image deletes its annotations.
- Removing a member does not delete the user's account or their historical annotations.
- Deleting database rows does not automatically guarantee local files are removed. Use an explicit service or cleanup job to remove corresponding media files safely.
- Prefer deactivating user accounts over deleting accounts that have authored annotations.

---

## 4. API conventions

### Base URL

All endpoints are under `/api/v1/`.

### Content types

- JSON requests/responses: `application/json`.
- Image uploads and ZIP uploads: `multipart/form-data`.
- Dataset exports: `application/zip` download.

### Authentication

Use JWT access and refresh tokens, for example with `djangorestframework-simplejwt`.

Send the access token on protected requests:

```http
Authorization: Bearer <access-token>
```

The frontend should keep access tokens in memory where practical and handle refresh/expiry centrally. Do not put tokens or secrets in source control. A cookie-based session design is also valid, but choose one approach and use it consistently; this contract assumes JWT.

### Common response rules

- IDs are UUID strings.
- Timestamps are ISO-8601 UTC strings.
- List endpoints are paginated.
- Return `201 Created` for successful creation, `200 OK` for successful reads/updates, and `204 No Content` for successful deletion.
- Return `401` when unauthenticated, `403` when authenticated but not permitted, `404` when the resource does not exist or is not visible to the user, `400` for invalid input, and `409` for a stale annotation version.

Paginated list shape:

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": []
}
```

Error shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request contains invalid data.",
    "details": {
      "x2": ["Must be greater than x1."]
    }
  }
}
```

---

## 5. API endpoints

### 5.1 Authentication and current user

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `POST` | `/auth/register/` | Create account (disable if registration is restricted) | Public, if enabled |
| `POST` | `/auth/token/` | Login and obtain access/refresh tokens | Public |
| `POST` | `/auth/token/refresh/` | Obtain a new access token | Public with refresh token |
| `GET` | `/auth/me/` | Get current user profile | Authenticated |
| `PATCH` | `/auth/me/` | Update permitted profile fields | Authenticated |

Login request:

```json
{
  "email": "annotator@example.com",
  "password": "example-password"
}
```

Login response:

```json
{
  "access": "<access-token>",
  "refresh": "<refresh-token>"
}
```

Current-user response:

```json
{
  "id": "7d5d7774-1a89-4d1b-9c1e-5e54853eb1d6",
  "email": "annotator@example.com",
  "first_name": "Alex",
  "last_name": "Example"
}
```

Do not return password hashes or refresh tokens from `/auth/me/`.

### 5.2 Datasets

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `GET` | `/datasets/` | List datasets the user belongs to | Dataset member |
| `POST` | `/datasets/` | Create dataset | Authenticated |
| `GET` | `/datasets/{dataset_id}/` | Get dataset details | Dataset member |
| `PATCH` | `/datasets/{dataset_id}/` | Update name/description | Owner |
| `DELETE` | `/datasets/{dataset_id}/` | Delete dataset | Owner |

Create dataset request:

```json
{
  "name": "Street Sign OCR",
  "description": "Images for OCR and face-box annotation."
}
```

Create dataset response:

```json
{
  "id": "31f9b7a2-c7f1-4ac0-9ba4-3b4f51a87c20",
  "name": "Street Sign OCR",
  "description": "Images for OCR and face-box annotation.",
  "created_by": "7d5d7774-1a89-4d1b-9c1e-5e54853eb1d6",
  "created_at": "2026-11-15T10:00:00Z",
  "updated_at": "2026-11-15T10:00:00Z",
  "is_owner": true,
  "image_count": 0,
  "annotation_count": 0,
  "total_size_bytes": 0
}
```

`total_size_bytes` is the sum of the dataset's original image sizes (shown as the approximate ZIP size in the export dialog). `annotation_count` feeds the "N images · M annotations" line on the project card. `GET /datasets/?search=<text>` filters by name (case-insensitive contains).

### 5.3 Dataset membership

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `GET` | `/datasets/{dataset_id}/members/` | List members | Dataset member |
| `POST` | `/datasets/{dataset_id}/members/` | Add an existing user to dataset | Owner |
| `PATCH` | `/datasets/{dataset_id}/members/{user_id}/` | Change member role | Owner |
| `DELETE` | `/datasets/{dataset_id}/members/{user_id}/` | Remove member | Owner |

Add member request:

```json
{
  "email": "reviewer@example.com",
  "role": "reviewer"
}
```

Member response:

```json
{
  "user_id": "b3bcf33e-26e5-4e5d-82b1-b039eb647a20",
  "email": "reviewer@example.com",
  "role": "reviewer",
  "created_at": "2026-11-15T10:10:00Z"
}
```

For v1, the user must already have an account before an owner can add them. Email invitations can be added later.

### 5.4 Images

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `GET` | `/datasets/{dataset_id}/images/` | List images in dataset | Dataset member |
| `POST` | `/datasets/{dataset_id}/images/` | Upload one or more images | Owner |
| `GET` | `/images/{image_id}/` | Get image metadata | Dataset member |
| `GET` | `/images/{image_id}/file/` | Retrieve image bytes | Dataset member |
| `DELETE` | `/images/{image_id}/` | Delete image and its annotations | Owner |

Upload uses multipart form data. A request may contain repeated `files` fields, one for each image. The server validates every file before saving it; return a clear per-file result if some uploads are rejected. For an atomic bulk upload, reject the entire request if any file is invalid.

Example image metadata response:

```json
{
  "id": "c59a1460-6e6b-4b68-8c04-e160d6d97285",
  "dataset_id": "31f9b7a2-c7f1-4ac0-9ba4-3b4f51a87c20",
  "filename": "street-001.jpg",
  "width": 1920,
  "height": 1080,
  "mime_type": "image/jpeg",
  "size_bytes": 283104,
  "annotation_count": 0,
  "created_at": "2026-11-15T10:20:00Z"
}
```

Do not expose an unrestricted filesystem path. Serve private image files through a permission-checked endpoint or another authenticated media mechanism.

### 5.5 Annotations

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `GET` | `/images/{image_id}/annotations/` | List annotations for an image | Dataset member |
| `POST` | `/images/{image_id}/annotations/` | Create OCR or face annotation | Owner or annotator |
| `GET` | `/annotations/{annotation_id}/` | Get one annotation | Dataset member |
| `PATCH` | `/annotations/{annotation_id}/` | Edit geometry/transcription | Owner or annotator, subject to review lock |
| `DELETE` | `/annotations/{annotation_id}/` | Delete annotation | Owner or annotator, subject to review lock |
| `POST` | `/annotations/{annotation_id}/review/` | Approve or reject annotation | Owner or reviewer |

Optional list filters: `?kind=ocr`, `?kind=face`, `?status=pending`.

Create OCR annotation:

```json
{
  "kind": "ocr",
  "geometry": {
    "x1": 100,
    "y1": 50,
    "x2": 300,
    "y2": 120
  },
  "transcription": "Hello world"
}
```

Create face annotation:

```json
{
  "kind": "face",
  "geometry": {
    "x1": 340,
    "y1": 80,
    "x2": 430,
    "y2": 210
  }
}
```

Annotation response:

```json
{
  "id": "88ec3109-45b1-4aa8-a8ec-054bc76bf938",
  "image_id": "c59a1460-6e6b-4b68-8c04-e160d6d97285",
  "kind": "ocr",
  "geometry": {
    "x1": 100,
    "y1": 50,
    "x2": 300,
    "y2": 120
  },
  "transcription": "Hello world",
  "status": "pending",
  "version": 1,
  "created_by": "7d5d7774-1a89-4d1b-9c1e-5e54853eb1d6",
  "updated_by": "7d5d7774-1a89-4d1b-9c1e-5e54853eb1d6",
  "reviewed_by": null,
  "reviewed_at": null,
  "review_comment": "",
  "created_at": "2026-11-15T10:30:00Z",
  "updated_at": "2026-11-15T10:30:00Z"
}
```

Update request must include the version the client last read:

```json
{
  "version": 1,
  "geometry": {
    "x1": 105,
    "y1": 50,
    "x2": 305,
    "y2": 120
  },
  "transcription": "Hello, world"
}
```

On success, the server saves the change and returns `version: 2`. If the stored version is no longer `1`, return `409 Conflict` and do not overwrite the newer annotation:

```json
{
  "error": {
    "code": "stale_version",
    "message": "This annotation was changed by someone else. Reload it before saving."
  }
}
```

Review request:

```json
{
  "version": 2,
  "decision": "approved",
  "comment": "Transcription and region are correct."
}
```

`decision` must be `approved` or `rejected`. A successful review increments `version`, sets `reviewed_by` and `reviewed_at`, and saves the comment. If an owner/annotator later changes the annotation, the review state returns to `pending` and review fields are cleared.

### 5.6 Import

Use a two-step validate-then-confirm process so malformed ZIP files do not create partially imported datasets.

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `POST` | `/imports/validate/` | Upload ZIP and return validation report | Authenticated |
| `GET` | `/imports/{import_id}/` | Retrieve validation status/report | Uploader |
| `POST` | `/imports/{import_id}/confirm/` | Create dataset from validated import | Uploader |

`POST /imports/validate/` uses multipart form data:

- `file`: ZIP archive.
- `dataset_name`: requested dataset name.

Proposed ZIP layout:

```text
my-dataset.zip
├── images/
│   ├── image-001.jpg
│   └── image-002.jpg
└── annotations.json   # optional
```

If `annotations.json` is included, it uses the versioned format in section 6. The server must inspect ZIP entries safely and reject path traversal, suspicious expansion ratios, unsupported files, duplicate paths, and archives that exceed configured size/file-count limits. Verify file contents rather than trusting extensions.

Validation response:

```json
{
  "import_id": "35d81b6d-74f9-429b-94b2-98c9a4caa6e4",
  "status": "validated",
  "summary": {
    "images_found": 2,
    "annotations_found": 3,
    "ocr_regions": 2,
    "face_regions": 1,
    "errors_count": 0,
    "warnings_count": 0
  },
  "errors": [],
  "warnings": [],
  "expires_at": "2026-11-16T10:00:00Z",
  "batch_name": "street-sign-batch-02.zip",
  "dataset_name": "Street Sign OCR - Batch 02"
}
```

Each entry of `errors` / `warnings` is an object, not a bare string:

```json
{
  "location": "annotations.json #12",
  "code": "bbox_out_of_bounds",
  "message": "Tọa độ bounding box vượt quá kích thước ảnh (x2=2040 > width=1920)."
}
```

`location` is the ZIP entry or `annotations.json #<1-based annotation index>`; `code` is stable and machine-readable; `message` is shown to the user. `errors` is capped at 200 entries; `summary.errors_count` always holds the true total.

Outcomes of `POST /imports/validate/`:

| Situation | Response |
|---|---|
| Archive is valid | `200`, `status: "validated"`; ZIP kept in staging until `expires_at` |
| Content problems (missing image, box out of bounds, bad JSON, bad image, unsupported file, ...) | `200`, `status: "failed"`; ZIP is **not** kept; no dataset is created |
| Archive rejected outright: not a ZIP, unsafe path (`..`, absolute, backslash), encrypted entry, suspicious compression ratio, too many files, over the size limits | `400` with the standard error shape (`code`: `invalid_archive`, `unsafe_path`, `encrypted`, `suspicious_ratio`, `too_many_files`, `too_large`, `archive_too_large`); nothing is stored |
| Missing/empty `dataset_name`, or neither `file` nor `files` | `400 validation_error` |
| `files` contains something other than JPG/PNG images and at most one `.json` | `400 unsupported_file` |

The upload is either one ZIP in `file`, or several loose files in `files` (images and/or one annotations `.json`). Loose files are packed server-side into `images/<name>` and `annotations.json` and then validated exactly like a ZIP.

Validation reads ZIP entries through bounded streams and never extracts to disk. Images are decoded with Pillow; only JPEG and PNG are accepted.

`POST /imports/{import_id}/confirm/` accepts an optional JSON body `{ "description": "..." }` (saved on the new dataset), re-validates the staged archive, then creates the dataset, the uploader's `owner` membership, all images and all annotations in one transaction. On any failure nothing is created and written image files are removed.

| Situation | Response |
|---|---|
| Success | `201` `{ "dataset": {"id", "name"}, "image_count": 2, "annotation_count": 3 }`; staged ZIP is deleted |
| Batch `failed` | `400 not_validated` |
| Batch expired or staged file gone | `400 import_expired` |
| Already imported | `409 already_imported` |
| Batch belongs to another user / unknown id | `404` |

Expired, unconfirmed staged ZIPs are removed the next time the same user calls `/imports/validate/`.

### 5.7 Export

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| `GET` | `/datasets/{dataset_id}/export/` | Download dataset ZIP | Dataset member |

For v1, export synchronously and return `application/zip`. Include all original images and one `annotations.json` file using the format in section 6. Add a configured size limit; introduce background export jobs only if real usage requires them.

`?include_images=false` returns only `annotations.json` (`application/json`, filename `<dataset-slug>-annotations.json`) and has no size limit; the default (`true`) returns the ZIP. Responses for the ZIP: `200` ZIP with `Content-Disposition: attachment; filename="<dataset-slug>.zip"`; `401` unauthenticated; `404` when the dataset does not exist **or the user is not a member** (existence is not leaked); `413 export_too_large` when the original images exceed `EXPORT_MAX_MB`. Only the project owner exports the whole project (`403` otherwise); an assignee exports their job from `/jobs/{id}/export/`.

Image entries are named `images/<image-uuid>_<original-filename>`. Importing an exported ZIP reproduces the same boxes and transcriptions (the re-imported image keeps the `<uuid>_` prefix in its `original_filename`).

---

## 6. Canonical import/export JSON format

This is the application's own versioned interchange format. Keeping it explicit allows the backend to support COCO or ICDAR later through separate import/export adapters without changing the internal database model.

Example `annotations.json`:

```json
{
  "format": "annotation-platform",
  "version": 1,
  "images": [
    {
      "file_name": "images/image-001.jpg",
      "width": 1920,
      "height": 1080
    }
  ],
  "annotations": [
    {
      "id": "annotation-001",
      "image_file_name": "images/image-001.jpg",
      "kind": "ocr",
      "bbox": [100, 50, 200, 70],
      "transcription": "Hello world"
    },
    {
      "id": "annotation-002",
      "image_file_name": "images/image-001.jpg",
      "kind": "face",
      "bbox": [340, 80, 90, 130]
    }
  ]
}
```

In this format, `bbox` is `[x, y, width, height]` in original-image pixels. Convert it to database/API geometry as `x1=x`, `y1=y`, `x2=x+width`, `y2=y+height`. OCR annotations require a `transcription` string; face annotations must omit it. Image dimensions should be checked against the actual decoded image.

Export ZIP layout:

```text
<dataset-name>.zip
├── images/
│   ├── <image-id>_image-001.jpg
│   └── <image-id>_image-002.jpg
└── annotations.json
```

Use a unique image ID in exported filenames to avoid collisions when different uploaded files share the same original filename.

---

## 7. Validation and security requirements

These requirements are part of the contract, not optional frontend behavior:

1. Every dataset/image/annotation endpoint checks the requesting user's dataset membership and role.
2. The server validates bounding boxes against the actual image width and height.
3. Uploaded files are size-limited, content-checked, decoded, and stored under generated names.
4. ZIP extraction must prevent path traversal and archive expansion abuse. Never blindly extract untrusted paths.
5. Do not expose local media paths or allow arbitrary filesystem path access.
6. Use Django's password hashing; never store plaintext passwords.
7. Configure CORS to the known frontend origin(s), not `*` with credentials.
8. Keep `SECRET_KEY`, database credentials, and deployment secrets in environment variables; do not commit `.env` files.
9. Use database transactions for dataset creation plus owner membership, import confirmation, and annotation updates.
10. Use optimistic version checks to prevent one annotator silently overwriting another annotator's changes.
11. Keep private or real face images out of Git and use synthetic fixtures for tests unless the team has explicit permission to use the data.

---

## 8. Minimum acceptance tests

### Accounts and permissions

- A user can log in and retrieve their profile.
- A user cannot list or retrieve a dataset they do not belong to.
- A user given a job cannot create jobs, delete the project, delete images, or import / export the whole project.
- A job's assignee reviews only when the job is in the `reviewer` stage; the owner can always review.
- A user who neither owns the project nor has a job in it gets 404.
- A reviewer can review annotations but cannot change their geometry.
- A dataset cannot be left without an owner.

### Images and annotations

- An owner can upload a valid image and retrieve its metadata/file.
- A non-image file renamed to `.jpg` is rejected.
- An OCR annotation can be created with a Unicode transcription.
- A face annotation can be created without a transcription.
- An OCR annotation with null transcription and a face annotation with a transcription are rejected.
- Coordinates outside image boundaries are rejected.
- An annotation can be edited, saved, and retrieved with the new values.
- A stale version returns `409 Conflict` and does not overwrite newer data.
- Editing a reviewed annotation resets its review state to `pending`.

### Import/export

- A valid ZIP imports images and optional annotations correctly.
- Invalid ZIP paths, unsupported files, missing referenced images, and invalid boxes produce clear validation errors.
- A failed import does not create a partial dataset.
- Exported ZIP contains all images and annotations.
- Importing an exported ZIP reproduces the same annotation geometry and transcription (round-trip test).

---

## 9. Suggested implementation order

Implement one complete vertical slice at a time:

1. Create the custom User model and run the initial migrations.
2. Create Dataset and DatasetMembership; implement dataset CRUD and role checks.
3. Implement image upload, metadata extraction, and permission-checked image retrieval.
4. Implement Annotation model, serializer validation, CRUD endpoints, and version conflict handling.
5. Build the React image editor against the agreed annotation request/response format.
6. Implement review actions.
7. Implement ZIP validation, confirmation, and export.
8. Add CI and the acceptance tests above.

Do not build OCR/face model inference, microservices, Kubernetes, or background workers before this workflow works reliably.


---

## 10. Implementation notes - import/export slice

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `IMPORT_MAX_ZIP_MB` | 25600 (25 GB) | Max uploaded file (ZIP or image), like CVAT `TUS_MAX_FILE_SIZE` |
| `IMPORT_MAX_TOTAL_MB` | 51200 (50 GB) | Max total decoded bytes per ZIP (zip bomb guard) |
| `IMPORT_MAX_IMAGE_MB` | 100 | Max single image size |
| `IMPORT_MAX_JSON_MB` | 512 | Max `annotations.json` / XML size |
| `IMPORT_MAX_FILES` | 100000 | Max entries in a ZIP |
| `IMPORT_MAX_RATIO` | 200 | Max per-entry compression ratio |
| `IMPORT_MAX_IMAGE_SIDE` | 20000 | Max image width/height in pixels |
| `IMPORT_EXPIRY_HOURS` | 24 | Lifetime of a validated, unconfirmed batch |
| `EXPORT_MAX_MB` | 0 | Max original-image bytes in one export; 0 = no limit (CVAT has none) |
| `UPLOAD_CHUNK_MAX_MB` | 100 | Max body of one chunk (`PATCH /uploads/{id}/`); the web UI sends 16 MB |
| `UPLOAD_EXPIRY_HOURS` | 72 | Unfinished chunked uploads are deleted after this (CVAT keeps temp files 3 days) |
| `REQUESTS_TIMEOUT_HOURS` | 4 | A queued/started import or export older than this is marked failed (CVAT: 4h) |

### Chunked uploads (CVAT-style TUS)

Big dataset files are sent in chunks, so any size up to `IMPORT_MAX_ZIP_MB` works and a dropped
connection only costs the current chunk (`backend/imports/uploads.py`, table `uploads`):

| Step | Request | Response |
|---|---|---|
| 1. Create | `POST /tasks/{id}/dataset/uploads/` with `Tus-Resumable: 1.0.0`, `Upload-Length: <bytes>`, `Upload-Metadata: filename <base64>` | `201`, `Location: /api/v1/uploads/{upload_id}/`, body `{id, offset: 0, length}`; `413` over the limit; `507` disk too small |
| 2. Send chunks | `PATCH /uploads/{upload_id}/` with `Upload-Offset: <bytes on server>`, `Content-Type: application/offset+octet-stream`, body = chunk | `204` + `Upload-Offset`; `409` + real `Upload-Offset` when the client is out of sync |
| 3. Resume | `HEAD` or `GET /uploads/{upload_id}/` | current `offset` / `length` |
| 4. Import | `POST /tasks/{id}/dataset/import/?format=…&upload_id=…` | `202 {rq_id}`; `409 upload_incomplete` before the last byte |
| Cancel | `DELETE /uploads/{upload_id}/` | `204` |

The bytes go to `storage/raw-images/staging/uploads/{upload_id}.upload`; the import request takes
the file over (no copy) and deletes it when it ends. Multipart `file` on the import endpoint still
works for small files and scripts.

### Request control and formats added after CVAT (imports/rq.py, imports/formats.py)

| Feature | API / setting | Behaviour |
|---|---|---|
| Cancel | `POST /requests/{rq_id}/cancel/` | `queued` → never runs (staged file deleted); `started` → stops at its next progress step and rolls back. Response = the request (`status: failed`, message "Đã hủy theo yêu cầu."); `409 not_cancellable` once finished/failed; `404` for another user's request. Every request JSON carries `cancellable`. |
| Restart | `REQUESTS_FAIL_ON_RESTART` (True) | First `/requests/` call of a new backend process marks queued/started requests created before it as failed. Assumes one backend process. |
| Export reuse | `EXPORT_REUSE` (True) | Same owner, target, format and `save_images`, finished after the project's `updated_at`, no import running, ZIP still stored with > 1 h left → `200 {rq_id, reused: true}` instead of `202`. Reviews and label changes also bump `updated_at`. |
| ICDAR Localization 1.0 | import + export | `text_localization/<subset>/gt_<image stem>.txt`; lines `x1,y1,x2,y2,"text"` (ICDAR 2013) or 8 corner values + text (ICDAR 2015, read as the bounding box). Label "text", remapped to the project's first OCR label. Export writes OCR boxes only. |
| WiderFace 1.0 | import + export | `WIDER_<subset>/images/…` + `wider_face_split/wider_face_<subset>_bbx_gt.txt` (path, count, `x y w h …` per face; zero-size boxes skipped with a warning). Export writes face boxes only. |

### Added endpoints (read-only part of 5.1/5.2 needed by the UI)

`POST /auth/token/`, `POST /auth/token/refresh/`, `GET|PATCH /auth/me/`, `GET /datasets/`, `GET /datasets/{id}/`. Dataset create/update/delete, members, image upload and annotation CRUD are still to be implemented (see section 9).

### Frontend routes

`/login` and `/projects` (everything else redirects to `/projects`). Import and export run in dialogs on the Projects page; see the CVAT-style section below.

### Annotation-only import (CVAT-style "Import annotations")

`POST /datasets/{dataset_id}/annotations/import/` - multipart: `file` (annotations.json, format `annotation-platform` v1) and `mode`.

| `mode` | Behaviour |
|---|---|
| `merge` (default) | Keep existing annotations; add new ones; exact duplicates (same image, kind, box, transcription) are skipped, so re-importing an export is idempotent |
| `replace` | Delete every annotation of the dataset first, then add the file's annotations |

Rules: project owner only (`403` for a job assignee, `404` for users with no access); an assignee imports into their job with `/jobs/{id}/annotations/import/`. The whole file is validated first with the same rules as ZIP import (box inside the **stored** image size, OCR needs `transcription`, face must not have one, ...); if anything is invalid **nothing is changed**, not even in `replace` mode. Annotation `image_file_name` is matched to an existing image by `images/<image-uuid>_<name>` (our export naming) or, failing that, by original file name when exactly one image has that name; unknown or ambiguous names are errors.

Response `200`:

```json
{
  "status": "imported",
  "mode": "merge",
  "summary": { "annotations_found": 3, "ocr_regions": 2, "face_regions": 1, "errors_count": 0 },
  "errors": [],
  "added": 1,
  "skipped_duplicates": 2,
  "deleted": 0
}
```

`status` is `"failed"` (with `errors`) when validation fails; `400` is used for malformed requests (missing file, bad `mode`, oversized file).

### Frontend (CVAT-style, matches the Projects / Create Project designs)

| UI | Behaviour |
|---|---|
| Projects page (`/projects`) | Search by name, project cards with `N images · M annotations`, `+ Create Project`, `Export ZIP`, `Import annotations` (hidden for reviewers) |
| Create New Project dialog | Name, description and Import File (ZIP, several images and/or one `.json`) -> validate -> Import Validation Report -> Confirm Import |
| Export dialog | "Include images" checked = ZIP; unchecked = `annotations.json` only |
| Import annotations dialog | `.json` file + Keep existing / Replace existing |

Not implemented: custom labels in Create Project (the model fixes `ocr` and `face`), Jobs (create, assign, status) and per-job import/export; the Jobs screens would reuse the same dialogs once a Job model exists.

---

## 11. Storage architecture: PostgreSQL + local file storage

(Earlier versions used MongoDB + MinIO; now everything is in PostgreSQL and files are kept on
the local disk. Migrations: one `0001_initial` per app (`datasets`, `annotations`, `imports`);
the old chain with the MongoDB step was removed, so an old local database must be recreated.)

### 11.1 Responsibilities

| Store | Holds | Does not hold |
|---|---|---|
| PostgreSQL (`DATABASE_URL`) | users, projects, members, image metadata, annotations, jobs, import batches, import/export requests | file bytes |
| Local folder (`STORAGE_DIR`, default `backend/storage/`) | original images, staged import ZIPs, a JSON copy of each image's annotations, export ZIPs | anything queried by the app |

```
Frontend (TypeScript + Three.js)
        |
     Django API (JWT)
        |
   +----+-------------+
   |                  |
PostgreSQL         backend/storage/
all tables         images, ZIPs, annotation JSON copies
```

### 11.2 Tables

| Table (model) | Main columns |
|---|---|
| `datasets` (`datasets.Dataset`) | id (uuid), name, description, labels (json: name/shape/color), created_by → user, created_at, updated_at, job_seq, media_seq |
| `media` (`Media`) | id, dataset → datasets, order, original_filename, width, height, mime_type, size_bytes, sha256, **file_path** (path in STORAGE_DIR), job → jobs (null = unassigned), review_status, uploaded_by, import_batch_id, created_at |
| `annotations` (`annotations.Annotation`) | id, dataset, media → media, n, kind (ocr/face), label, x1, y1, x2, y2, transcription, status, reviewed_by, reviewed_at, version, source, import_batch_id, created_by, updated_by, timestamps |
| `jobs` (`Job`) | id, dataset, seq (unique per dataset), assignee → user, stage, status, quantity, created_by, timestamps |
| `import_batches` (`imports.ImportBatch`) | id, user, dataset_name, original_filename, status, report (json), staged_key, dataset, created_at, expires_at, confirmed_at |
| `requests` (`imports.BackgroundRequest`) | id (= rq_id), owner, status, progress, message, op_type, target, project → datasets, job_id, format, save_images, filename, created/started/finished/expiry dates, staged_key, result_key, result_id, report (json) |

Deleting a project deletes its rows in every table (`ON DELETE CASCADE`); the API then deletes its files.

### 11.3 File layout (inside STORAGE_DIR)

| Folder | File | Content | Lifecycle |
|---|---|---|---|
| `raw-images/` | `{project_id}/{media_id}.{jpg\|png}` | original images | until the image or project is deleted |
| `raw-images/staging/` | `{rq_id or batch_id}.zip` | uploaded file waiting to be imported | deleted when the import ends |
| `annotations/` | `{project_id}/{media_id}.json` | readable copy of the image's boxes (PostgreSQL stays the source of truth) | rewritten on every save |
| `exports/` | `{rq_id}.zip` | export result | 24 hours (`REQUESTS_EXPIRY_HOURS`) |

### 11.4 Consistency

* An import inserts media + annotations in **one transaction**; on failure it is rolled back and the files already written are deleted.
* Job creation locks the project row (`SELECT … FOR UPDATE`) so two jobs never get the same image or number.
* Background requests run on a thread pool inside Django (`REQUESTS_WORKERS`); each worker thread uses its own database connection.

## 12. Jobs, Job views, image editor and review (implemented)

A **job** is a slice of 1 to 100 images of one dataset handed to one user. Jobs never share images: creating a job locks the dataset row and assigns the oldest images that have no job yet.

### 12.1 Data model additions (jobs)

| Model | Field | Notes |
|---|---|---|
| Dataset | `job_seq` | Counter behind "Job #1, #2 ..."; next job number is `job_seq + 1` |
| Job | `dataset`, `seq`, `assignee`, `stage` (`worker` \| `reviewer`), `status` (`in_progress` \| `rejected` \| `completed`), `quantity` (1 to 100), `created_by`, timestamps | unique `(dataset, seq)`; check `1 <= quantity <= 100` |
| Image | `job` (nullable), `review_status` (`unlabeled` \| `pending` \| `approved` \| `rejected`) | existing images that already have annotations are migrated to `pending` |

Review status rules: saving boxes in the editor or importing annotations moves an image to `pending` (or back to `unlabeled` if it has no box); a reviewer sets `approved` / `rejected`. A job becomes `completed` automatically when all its images are approved and returns to `in_progress` if that stops being true; its status can also be set by hand.

### 12.2 Permissions

| Action | Who |
|---|---|
| See the project | its owner, and any user given a job in it (others get 404) |
| See jobs and their images | the owner sees every job of the project; an assignee sees only their own jobs |
| Create a job, change its stage or assignee, delete an image, delete the project | project owner |
| Import / export the whole project | project owner |
| Change a job's status, edit boxes, import / export annotations of a job | project owner or the job's assignee |
| Approve / reject an image | project owner, or the assignee of a job whose stage is `reviewer` |

There are **no roles** (no `dataset_members` table). Owning the project (`datasets.created_by`) and being the assignee of a job are the only things that decide access; giving a user a job is what lets them open the project.

### 12.3 Endpoints

| Method and path | Body / query | Response |
|---|---|---|
| `GET /users/?search=` | | active users `[{id, email, name}]` (max 200) for "Select User" |
| `GET /jobs/?dataset=<id>` | | jobs of the user's datasets, newest first: `id, seq, dataset{id,name}, assignee{id,email,name}, stage, status, quantity, image_count, approved_count, is_owner, can_manage, can_edit, created_at, updated_at` |
| `POST /jobs/` | `{dataset, assignee, stage, status, quantity}` | `201` job; `400 validation_error` (quantity outside 1-100, unknown user...), `400 not_enough_images`, `403` not owner, `404` not a member |
| `GET /jobs/{id}/` | | job |
| `PATCH /jobs/{id}/` | `{status}` or (owner) `{stage, assignee}` | job; `400`, `403` |
| `GET /jobs/{id}/images/?status=` | | `{job, results: [{id, original_filename, width, height, size_bytes, review_status, ocr_count, face_count, can_edit, can_review, can_delete}]}` |
| `GET /jobs/{id}/export/?include_images=` | | same as dataset export, limited to the job's images; file `<dataset>-job-<n>.zip` / `-annotations.json` |
| `POST /jobs/{id}/annotations/import/` | multipart `file`, `mode` | same as dataset import; only the job's images are matched |
| `GET /images/{id}/file/` | | the original image (members only); the browser fetches it with the Bearer token |
| `DELETE /images/{id}/` | | `204`; deletes its annotations, the file is removed after commit |
| `GET /images/{id}/annotations/` | | `{image, annotations: [{id, kind, bbox:[x,y,w,h], transcription?, status}]}` |
| `PUT /images/{id}/annotations/` | `{annotations: [{kind, bbox, transcription?}]}` | replaces all boxes of the image in one transaction; `400` with `error.details[]` located as `annotations.json #n`, nothing saved |
| `POST /images/{id}/review/` | `{decision: approved \| rejected}` | `{id, review_status, job_status}`; also sets `status`, `reviewed_by`, `reviewed_at` on the image's annotations |

`GET /datasets/` and `/datasets/{id}/` now also return `unassigned_count`, `job_count` and `job_seq`.

Known limit: the editor saves the whole image at once, so two people editing the same image at the same moment means the last save wins.

### 12.4 Frontend routes

| Route | Screen (Figma) |
|---|---|
| `/projects` | 04 Projects Dashboard: Open Jobs, Export ZIP |
| `/jobs?project=<id>` | 07 Jobs Management, + Create Job, status dropdown, Import / Export annotations per job |
| `/jobs/<id>` | 08 Jobs views: image grid, Open Editor, Delete image, Export ZIP |


## 13. Import / Export dataset kiểu CVAT (request chạy nền)

Làm theo CVAT (`cvat/apps/engine/views.py` `ProjectViewSet.dataset`, `mixins.py` `DatasetMixin`):
import và export không trả kết quả ngay mà tạo **request** chạy nền, client hỏi trạng thái mỗi giây.

| Bước | API | Kết quả |
|---|---|---|
| Danh sách format | `GET /server/annotation/formats/` | `{importers[], exporters[]}`: `Label Space 1.0`, `COCO 1.0` |
| Tạo project | `POST /tasks/` `{name, description, labels[]}` | 201 project (chưa có ảnh) |
| Import dataset | `POST /tasks/{id}/dataset/import/?format=&filename=` multipart `file` (.zip) hoặc `files[]` (ảnh + 1 .json, chỉ Label Space) | 202 `{rq_id}`; 403 reviewer; 405 format sai |
| Export dataset | `POST /tasks/{id}/dataset/export/?format=&save_images=&filename=` | 202 `{rq_id}` (export giống hệt đang chạy → trả lại rq_id cũ) |
| Trạng thái | `GET /requests/{rq_id}/`, `GET /requests/` | `{status: queued\|started\|finished\|failed, progress 0..1, message, operation, result_url, result_id, report, expiry_date}` |
| Tải kết quả | `GET /tasks/{id}/dataset/download/?rq_id=` (= `result_url`) | ZIP; 410 khi hết hạn |

Lưu trữ: bảng PostgreSQL `requests`; file upload tạm `raw-images/staging/` (xóa khi xong), file export `exports/{rq_id}.zip` (giữ `REQUESTS_EXPIRY_HOURS`, mặc định 24h) trong `backend/storage/`.
Worker: thread pool trong tiến trình Django (`REQUESTS_WORKERS`, mặc định 2); CVAT dùng RQ + Redis. Request đang chạy sẽ mất nếu tắt server.

Quy tắc import (giống CVAT): mọi label trong tệp phải có trong project, nếu không request `failed` với lỗi `unknown_label` và không ghi gì. Label `face` → khung khuôn mặt, label khác → vùng chữ OCR. Ảnh được **thêm** vào project (thứ tự tiếp nối), lỗi giữa chừng thì xóa sạch phần đã ghi.

Format:
- **Label Space 1.0**: `images/…` + `annotations.json` (`format: annotation-platform, version: 1`, mỗi annotation thêm `label`, tài liệu có `labels`).
- **COCO 1.0**: `images/…` + `annotations/instances_default.json`; `categories` = labels, `bbox = [x, y, w, h]`, chữ OCR ở `attributes.transcription`.

### 13.1 Các format (giống danh sách của CVAT) và Auto

| Format | Cấu trúc ZIP | Ghi chú |
|---|---|---|
| `auto` (chỉ import, mặc định) | nhận diện theo tên tệp: `annotations.xml` → CVAT, `Annotations/*.xml` → VOC, `obj.names` → YOLO, `wider_face_*_bbx_gt.txt` → WiderFace, `gt_*.txt` → ICDAR, `annotations/instances_*.json` → COCO, còn lại → Label Space | báo cáo trả `report.format` = format đã nhận diện |
| Label Space 1.0 | `images/…` + `annotations.json` | |
| COCO 1.0 | `images/…` + `annotations/instances_default.json` | chữ OCR ở `attributes.transcription` |
| CVAT 1.1 | `images/…` + `annotations.xml` | chỉ đọc `<box>`; polygon/points bị bỏ qua (cảnh báo); XML có DOCTYPE/ENTITY bị từ chối |
| YOLO 1.1 | `obj.names`, `obj.data`, `train.txt`, `obj_train_data/<ảnh>` + `<ảnh>.txt` | toạ độ chuẩn hoá 0..1; không có thuộc tính nên mất chữ OCR |
| Pascal VOC 1.1 | `JPEGImages/…`, `Annotations/<ảnh>.xml`, `ImageSets/Main/default.txt`, `labelmap.txt` | chữ OCR ở `<attributes><attribute><name>transcription</name>` |
| ICDAR Localization 1.0 | `images/default/…`, `text_localization/default/gt_<ảnh>.txt` (mỗi dòng `x1,y1,x2,y2,"chữ"`; đọc được cả 8 tọa độ ICDAR 2015) | chỉ khung OCR; nhãn `text` được đổi sang nhãn OCR đầu tiên của project; khung face không được export |
| WiderFace 1.0 | `WIDER_<subset>/images/…`, `wider_face_split/wider_face_<subset>_bbx_gt.txt` (đường dẫn ảnh, số mặt, rồi mỗi mặt `x y w h …`) | mọi khung là `face`; khung rộng/cao bằng 0 bị bỏ qua (cảnh báo); export chỉ ghi khung face |

Import nhận **đúng 1 tệp**: một `.zip` (theo format ở trên) hoặc một ảnh JPG/PNG (được import như ảnh chưa có nhãn, format Label Space).
