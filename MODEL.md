# ESG Platform Data Model & Architecture (MODEL.md)

This document provides a detailed technical breakdown of the architecture, database schema, and data processing pipeline implemented in the Breathe-ESG platform.

---

## 1. System Architecture Overview

The platform uses a decoupled client-server architecture designed to ingest, process, normalize, and visualize corporate ESG datasets. 

```mermaid
graph TD
    Client[React SPA Frontend] -->|REST API + X-Device-ID Header| Gateway[Django REST Framework API]
    Gateway -->|Authentication Gate| Auth[Local Auth Session Gate]
    Gateway -->|CSV Ingestion Flow| Ingest[File Upload & Ingestion Controller]
    Ingest -->|1. Translate Headers| HeaderMap[Header Mapping Service]
    Ingest -->|2. Convert Units & Calc CO2e| NormService[Normalization Service]
    Ingest -->|3. Evaluate Rules & Duplicates| AnomalyService[Anomaly Detection Service]
    Ingest -->|4. Write Transaction| DB[(SQLite Database db.sqlite3)]
    
    Gateway -->|Dashboard Metrics & Ledger API| Ledger[Ledger Controller]
    Ledger -->|Read Partitioned Data| DB
```

### Technical Stack
* **Frontend**: React (Vite-based SPA) styled with Vanilla CSS and using Lucide React for iconography. Dashboard charts are built dynamically using the Recharts library.
* **Backend**: Django & Django REST Framework (DRF) serving REST APIs.
* **Database**: SQLite (`db.sqlite3`) for development and simplified local state testing.

---

## 2. Database Choice & Tradeoffs
* **Selected Database**: SQLite.
* **Rationale**: Enables quick, zero-config local setup. Because the platform partitions database views per user using a custom header, a file-based SQLite database simplifies deployment for verification.
* **Production Recommendation**: PostgreSQL should replace SQLite to support concurrent write locks during batch processing, and to leverage indexing on `JSONField` columns (`normalization_metadata` and `raw_data`) via GIN indexes.

---

## 3. Database Schema & Main Entities

The data model is structured around four primary models declared in `esg_app/models.py`:

```mermaid
erDiagram
    UploadBatch ||--o{ RawRecord : "contains"
    UploadBatch ||--o{ NormalizedRecord : "contains"
    RawRecord ||--|| NormalizedRecord : "maps to"
    AuditLog }o--|| UploadBatch : "tracks (implicit)"
```

### 1. `UploadBatch`
Represents an uploaded CSV spreadsheet file. It stores processing statistics to track ingestion quality.
* `id` (Auto-Increment Primary Key)
* `source_type` (CharField: `SAP` | `Utility` | `Travel`) - Indicates the format/origin.
* `file_name` (CharField) - Name of the uploaded file.
* `total_rows` (IntegerField) - Total rows parsed in the file.
* `processed_rows` (IntegerField) - Rows successfully normalized.
* `failed_rows` (IntegerField) - Rows skipped due to parsing errors.
* `flagged_rows` (IntegerField) - Rows flagged as anomalous/suspicious.
* `uploaded_at` (DateTimeField) - Ingestion timestamp.
* `device_id` (CharField, Indexed) - Tenant identifier extracted from the `X-Device-ID` request header.

### 2. `RawRecord`
Stores a backup of the original raw CSV row as it was uploaded. This ensures complete audit lineage.
* `id` (Auto-Increment Primary Key)
* `batch` (ForeignKey to `UploadBatch`, cascade delete)
* `raw_data` (JSONField) - Key-value map of the raw CSV headers and values.
* `created_at` (DateTimeField)

### 3. `NormalizedRecord`
The primary ledger entity. Represents a standardized, categorized record with calculated emissions.
* `id` (Auto-Increment Primary Key)
* `batch` (ForeignKey to `UploadBatch`, cascade delete)
* `raw_record` (OneToOneField to `RawRecord`, null=True) - Direct link to raw lineage.
* `source_type` (CharField: `SAP` | `Utility` | `Travel`)
* `activity_type` (CharField) - Standardized activity name (e.g. `Fuel Combustion (Diesel)`).
* `scope` (CharField: `Scope 1` | `Scope 2` | `Scope 3`) - Automated GHG Protocol classification.
* `normalized_quantity` (FloatField) - Quantity converted to the platform's standard unit.
* `normalized_unit` (CharField) - Target units (e.g., `Liters`, `kWh`, `km`, `room-nights`).
* `co2e_estimate` (FloatField) - Calculated emissions weight in kg CO₂e.
* `date` (DateField, Nullable) - Transaction date parsed from the raw record.
* `suspicious` (BooleanField) - Anomaly indicator.
* `suspicious_reason` (TextField, Nullable) - Semicolon-separated list of triggered anomaly rules.
* `status` (CharField: `Pending` | `Approved` | `Rejected`) - Approval workflow status.
* `approved_by` (CharField, Nullable)
* `approved_at` (DateTimeField, Nullable)
* `locked` (BooleanField) - Compliance lock. Set to `True` when approved, blocking edits.
* `normalization_metadata` (JSONField, Nullable) - Ingestion metadata storing the original input values, conversion factors, and calculation formula for audit checks.
* `uploaded_at` (DateTimeField)

### 4. `AuditLog`
An immutable action ledger tracking all user actions in the workspace.
* `id` (Auto-Increment Primary Key)
* `action` (CharField) - Action name (e.g. `Upload`, `Approve`, `Reject`, `Reset Timeline`).
* `user_name` (CharField) - Simulated user username.
* `user_role` (CharField) - Simulated user role (e.g. `Super Admin`).
* `timestamp` (DateTimeField)
* `details` (TextField) - Textual description of changes.
* `record_id` (IntegerField, Nullable)
* `record_category` (CharField, Nullable)
* `record_scope` (CharField, Nullable)
* `device_id` (CharField, Indexed) - Workspace/tenant identifier.

---

## 4. Multi-Tenancy Strategy

Multi-tenancy is handled via **logical partition separation** in the software layer rather than separate databases:
* Every client request sends an `X-Device-ID` header.
* The backend helper function `get_device_id(request)` extracts this header.
* All database queries (such as listing records, loading dashboard metrics, showing audit logs, and running duplicate checks) apply a filter on the partitioned `device_id`:
  ```python
  queryset = NormalizedRecord.objects.filter(batch__device_id=device_id)
  ```
This ensures different workspaces are isolated from each other in shared-table storage.

---

## 5. Scope Categorization & Normalization Pipeline

The ingestion pipeline maps, normalizes, and validates records using the following multi-stage workflow:

```
[Uploaded CSV]
      │
      ▼
[Header Verification] ──(Fails if no overlapping keywords found)──► [Block Ingestion]
      │
      ▼
[DictReader Loop] (Per row)
      │
      ├──► [Backup Raw Data] ──► Create RawRecord (DB)
      │
      ▼
[Header Translation] (Translate German ERP or English keywords to unified keys)
      │
      ▼
[Unit Conversion & CO2e Calculation]
      │
      ▼
[Anomaly Scanning] (Evaluate spikes, missing fields, and DB duplicates)
      │
      ▼
[Write Normalized Record] ──► Create NormalizedRecord (DB)
```

### 1. Ingestion & Header Verification
The endpoint `upload_csv` enforces high-level columns check before parsing:
* If the uploaded headers share no common keywords with the expected schema for the selected source type, the backend blocks the file and returns a `400 Bad Request`.

### 2. Flexible Date Parsing
The helper `parse_flexible_date` attempts to resolve dates in the following order:
1. `YYYY-MM-DD`
2. `DD.MM.YYYY`
3. `MM/DD/YYYY`
4. `DD/MM/YYYY`
5. `YYYY/MM/DD`
* If all formats fail, it defaults to the current system date (`datetime.now().date()`) to prevent batch failures.

### 3. Source Normalization Rules (GHG Protocol Mapping)

| Source Type | Auto-Assigned Scope | Target Unit | Emission Multiplier | Formats Supported |
| :--- | :--- | :--- | :--- | :--- |
| **SAP** | Scope 1 (Direct) | `Liters` or `kg` | Diesel = `2.68`<br>Petrol/Gasoline = `2.31`<br>Gas = `2.02` | Gallons, Liters, Kiloliters, kg, lbs |
| **Utility** | Scope 2 (Indirect) | `kWh` | Grid factor = `0.38` | kWh, MWh |
| **Travel** | Scope 3 (Travel) | `km` or `room-nights` | Flight (Economy) = `0.10`<br>Flight (Business) = `0.29`<br>Flight (First Class) = `0.40`<br>Hotel = `20.00` per night<br>Ground (Taxi) = `0.17` | miles, km, hotel-nights, airport-to-airport (Haversine fallback) |

### 4. Anomaly Service Rules
Before saving a normalized record, it passes through the `AnomalyService.detect_anomalies` scan. An entry is flagged as `suspicious` if it triggers any of the following rules:
* **Missing Fields**: Row is missing critical inputs (e.g. no fuel type for SAP; no meter ID for Utility; no employee ID for Travel).
* **Missing Dates**: The raw row has no date, causing a fallback.
* **Outlier Spikes**:
  * SAP: Quantity exceeds `15,000 Liters`.
  * Utility: Grid consumption exceeds `50,000 kWh`.
  * Travel Flights: Distance exceeds `10,000 km`.
  * Travel Ground: Distance exceeds `500 km` for a single taxi/car trip.
* **Duplicate Detection**: Evaluates if a record with the same source type, activity type, normalized quantity, and date already exists in the workspace.

---

## 6. Auditability & Compliance Life Cycle

### Audit Lineage Trace
Every `NormalizedRecord` contains:
* A direct link to its source `RawRecord` backup. This allows auditing the raw input rows exactly as they came from the source file.
* A `normalization_metadata` column that logs the specific emission factors, original units, and conversion factors applied.

### Compliance Lock
1. Ingested records default to `status='Pending'` and `locked=False`.
2. Reviewers can approve or reject records in the review queue.
3. Approving a record transitions its status to `Approved` and sets `locked=True`.
4. Once `locked=True`, the record is marked read-only. The platform blocks further updates or deletions, safeguarding the data against adjustments after verification.
5. Rejected records transition to `status='Rejected'` but remain unlocked so they can be modified or re-ingested.

---

## 7. Future Scalability Considerations
1. **Asynchronous Ingestion**: Ingesting large files (>10,000 rows) synchronously in the request-response cycle causes gateway timeouts. Transitioning to Celery tasks with a Redis broker is recommended.
2. **Database Partitioning**: As datasets grow, the logical partition using `device_id` should be moved to PostgreSQL database schemas or database-level row partitioning to optimize performance.
3. **Audit Trails**: Storing audit logs in a standard relational table is prone to modification. In production, these should be streamed to a write-once-read-many (WORM) storage service like AWS CloudTrail or a dedicated security information ledger.
