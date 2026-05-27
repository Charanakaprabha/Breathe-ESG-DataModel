# Engineering Tradeoffs & Limitations (TRADEOFFS.md)

This document outlines the design compromises, technical debt, and architectural tradeoffs made during the development of this platform. It highlights what would break in a real-world enterprise deployment and what requires refactoring for production.

---

## 1. Time vs. Scalability Tradeoffs

### Synchronous Ingestion Loop
* **The Tradeoff**: The CSV upload and processing pipeline runs entirely synchronously within the Django HTTP request-response cycle.
* **Why**: Synchronous processing is simpler to write, debug, and verify. It requires no background process manager or message queue.
* **Production Constraint**: If a user uploads a file with 10,000+ rows, the request will block the Django thread, leading to gateway timeouts (e.g., Nginx `504 Gateway Timeout`) and making the backend unresponsive to other users during ingestion.
* **Production Refactor**: Offload file parsing to **Celery** tasks with a **Redis** or **RabbitMQ** broker. The upload endpoint should immediately return a `202 Accepted` status with a batch task ID, and the frontend should poll the batch status or listen to a WebSocket connection for processing updates.

### SQLite Database Storage
* **The Tradeoff**: Using SQLite (`db.sqlite3`) as the central datastore.
* **Why**: Simplifies local deployment and setup by storing all tables in a single file, eliminating the need to install and configure Postgres, MySQL, or other database engines.
* **Production Constraint**: SQLite locks the entire database file during writes. If multiple users upload batches simultaneously, requests will fail with `Database is locked` exceptions.
* **Production Refactor**: Migrate to **PostgreSQL**. This enables row-level locking, high concurrency, and indexing on JSON columns to speed up querying normalization metadata.

---

## 2. Simplicity vs. Correctness Tradeoffs

### Hardcoded Emission Factors
* **The Tradeoff**: The backend hardcodes carbon conversion factors (e.g., diesel combustion = `2.68`, grid electricity = `0.38`).
* **Why**: Avoids the latency and complexity of integrating with live third-party carbon registries.
* **Production Constraint**: Carbon factors vary based on year, supplier, and region (e.g., electricity from a solar-heavy grid has a lower emission factor than electricity from a coal-heavy grid). Using static factors results in inaccurate calculations.
* **Production Refactor**: Implement an **Emission Factor Registry** table. This model would store localized, time-bound emission factors (e.g., DEFRA, US EPA eGRID factors) linked to specific countries, regions, and dates. The normalization engine would query this registry dynamically based on the location and date of each record.

### Haversine Distance Falling Back to 1500 km
* **The Tradeoff**: If a travel record contains airport codes but is missing a distance value, the engine uses the Haversine formula to compute coordinates. If the airport codes are unrecognized, it falls back to a standard distance of `1500 km`.
* **Why**: Prevents the record from failing to parse when minor airport codes are missing from the hardcoded dictionary.
* **Production Constraint**: A flat fallback of 1500 km introduces data errors, compromising the integrity of corporate carbon auditing.
* **Production Refactor**: Replace the hardcoded dictionary with an external integration or local database containing all global IATA airport codes. If coordinates are missing and cannot be resolved, the row should be marked as `failed` rather than using a static placeholder distance.

---

## 3. Security Simplifications

### Logical vs. Cryptographic Multi-Tenancy
* **The Tradeoff**: Workspace isolation relies on the client sending the correct `X-Device-ID` header.
* **Why**: Simplifies development and testing, allowing users to switch workspaces dynamically without the overhead of managing user accounts.
* **Production Constraint**: If a user modifies their `X-Device-ID` header in their browser console, they can view other workspaces' database records.
* **Production Refactor**: Implement standard **Role-Based Access Control (RBAC)** using JWT or OAuth2 tokens. The tenant ID should be embedded in the cryptographically signed user token, and the backend should extract it from the authenticated request object instead of an unverified header.

### Frontend Credentials Verification
* **The Tradeoff**: The login page verifies the hardcoded credentials `Admin` / `Admin@5583` directly in the React frontend.
* **Why**: Quick implementation of a security gate for preview deployments.
* **Production Constraint**: The credentials can be read in plain text by inspecting the compiled JavaScript bundle.
* **Production Refactor**: Move authentication entirely to the backend, validating credentials using hashed passwords in the database and returning secure HTTP-only session cookies.

---

## 4. Technical Debt

1. **Lack of Unit Tests**: Prioritized building the end-to-end data pipeline, anomaly service, and responsive frontend dashboard over writing a comprehensive unit test suite.
2. **Missing Master Data Management**: Standard conversion rates (e.g., miles to km) and airport coordinates are declared as constants inside the service files rather than managed in database tables.
3. **Audit Log Vulnerability**: The `AuditLog` model is a standard database table. Anyone with direct database access can modify or delete logs, compromising the audit trail's integrity. In production, audit logs should be exported to write-once-read-many (WORM) storage.
