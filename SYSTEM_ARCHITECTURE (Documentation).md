# Breathe-ESG Platform: System Architecture & Data Pipeline Guide

An audit-ready corporate ESG emissions ledger built with a **Django REST Framework** backend and a **Vite + React** frontend. This document details the end-to-end data pipeline, database models, normalizations, automated anomaly checks, and compliance workflows.

---

## 1. System Topology & Data Flow

Below is the conceptual architecture of the Breathe-ESG platform, demonstrating the flow of data from ingestion (CSV spreadsheets) through normalization and auditing to dashboard views.

```mermaid
graph TD
    A[CSV Spreadsheets: SAP, Utility, Travel] -->|1. Upload Gateway| B(Django Ingestion Engine)
    B -->|2. Header Verification| C{Verifies Headers?}
    C -->|No| D[Reject Upload & Show Column Error]
    C -->|Yes| E[Create UploadBatch Log]
    
    E -->|3. Row Parsing Loop| F[Create RawRecord JSON Backup]
    F -->|4. Normalize Row| G(NormalizationService)
    G -->|Convert Units| H[Recalculate CO₂e Output]
    H -->|5. Outlier Detection| I(AnomalyService)
    I -->|6. Save to DB| J[NormalizedRecord status='Pending']
    
    J -->|7. Display| K[Review Queue / Alerts Drawer]
    K -->|8. User Correction| L[Edit Quantities & Recalculate]
    K -->|9. Validate & Sign-off| M[Approve & Lock status='Approved']
    M -->|10. Centralized History| N[(AuditLog Table)]
    M -->|11. Aggregated Analytics| O[Dashboard KPI Charts]
```

---

## 2. Database Models & Schema Design

The backend uses a structured relational database (SQLite in development, PostgreSQL ready in production) to maintain database integrity and audit lineage.

### `UploadBatch`
*Tracks file ingestion history and metadata metrics for compliance auditing.*
- **`source_type`** (`CharField`): Gateway division (`SAP`, `Utility`, `Travel`).
- **`file_name`** (`CharField`): Uploaded spreadsheet file name.
- **`total_rows`** (`IntegerField`): Raw rows found in the file.
- **`processed_rows`** (`IntegerField`): Rows successfully mapped and imported.
- **`failed_rows`** (`IntegerField`): Rows rejected due to parser failures.
- **`flagged_rows`** (`IntegerField`): Rows flagged with warning anomalies.
- **`uploaded_at`** (`DateTimeField`): Automatic ingestion timestamp.

### `RawRecord`
*Maintains a write-once, immutable JSON copy of every imported spreadsheet row.*
- **`batch`** (`ForeignKey -> UploadBatch`): Link to the upload job.
- **`raw_data`** (`JSONField`): Raw column-to-value key pairs parsed directly from the CSV.
- **`created_at`** (`DateTimeField`): Record insertion time.

### `NormalizedRecord`
*The unified emissions ledger record, containing standardized quantities, converted units, and emissions weight.*
- **`batch`** (`ForeignKey -> UploadBatch`): Associated ingestion batch.
- **`raw_record`** (`OneToOneField -> RawRecord`): Direct trace link back to raw raw data.
- **`source_type`** (`CharField`): Ingesting gateway.
- **`activity_type`** (`CharField`): Description of emitting activity (e.g. Diesel, Electricity consumed).
- **`scope`** (`CharField`): Greenhouse Gas (GHG) regulatory scope classification:
  - **Scope 1**: Direct Combustion (e.g., Fuel burned in company vehicles).
  - **Scope 2**: Indirect Purchased Energy (e.g., Building grid electricity).
  - **Scope 3**: Value Chain Emissions (e.g., Employee air travel, hotel stays).
- **`normalized_quantity`** (`FloatField`): Amount of consumed resource standardized to common units.
- **`normalized_unit`** (`CharField`): Standardized units (`L`, `kWh`, `km`, `nights`).
- **`co2e_estimate`** (`FloatField`): Calculated carbon footprint weight in kg CO₂e.
- **`date`** (`DateField`): The posting date extracted and parsed from the record.
- **`suspicious`** (`BooleanField`): Boolean flag indicating if an anomaly was detected.
- **`suspicious_reason`** (`TextField`): Descriptive details of the flagged issue.
- **`status`** (`CharField`): State control (`Pending`, `Approved`, `Rejected`).
- **`approved_by`** / **`approved_at`** / **`locked`**: Controls for audit-readiness; locked records are write-protected.
- **`normalization_metadata`** (`JSONField`): Stores audit details including calculation formulas and emission factors.

### `AuditLog`
*Centralized system compliance log tracking all write operations.*
- **`action`** (`CharField`): Operation type (`upload`, `approve`, `reject`, `edit`).
- **`user_name`** (`CharField`): User who executed the action.
- **`user_role`** (`CharField`): Simulated role of the user (e.g., ESG Analyst, Auditor).
- **`timestamp`** (`DateTimeField`): Log write time.
- **`details`** (`TextField`): Explanatory log text (e.g. "Ingested 10 rows").
- **`record_id`** / **`record_category`** / **`record_scope`**: Trace indicators pointing to the normalized records.

---

## 3. Data Processing & Normalization Engine

When a spreadsheet is sent to an ingestion gateway, the backend routes the file data through the `NormalizationService`.

### Step 1: Flexible Header Mapping
The service maps localized or system-specific source columns (e.g. German ERP headers or utility formats) to standard internal fields:
- `Menge` / `kwhconsumed` / `Distance` $\rightarrow$ `quantity`
- `Einheit` / `Unit` $\rightarrow$ `unit`
- `Buchungsdatum` / `billingperiodstart` / `Date` $\rightarrow$ `date`
- `Kraftstofftyp` / `Tariff` / `TravelCategory` $\rightarrow$ `activity_type`

### Step 2: Emission Calculations & Converted Units
Once headers are mapped, raw quantities are parsed and converted to standard units. Carbon weight is calculated using verified emission factor multipliers:

$$\text{CO}_2\text{e Estimate (kg)} = \text{Standardized Quantity} \times \text{Emissions Factor}$$

| Gateway / Activity | Converted Unit | Emission Factor Multiplier | Scope |
| :--- | :--- | :--- | :--- |
| **SAP: Diesel** | Liters (`L`) | $2.68$ kg CO₂e / L | Scope 1 |
| **SAP: Petrol** | Liters (`L`) | $2.31$ kg CO₂e / L | Scope 1 |
| **Utility: Electricity** | Kilowatt-hours (`kWh`) | $0.38$ kg CO₂e / kWh | Scope 2 |
| **Travel: Flight** | Kilometers (`km`) | $0.15$ kg CO₂e / km | Scope 3 |
| **Travel: Taxi** | Kilometers (`km`) | $0.20$ kg CO₂e / km | Scope 3 |
| **Travel: Hotel** | Nights (`nights`) | $15.0$ kg CO₂e / night | Scope 3 |

---

## 4. Automated Anomaly Detection (AI & Statistical Filters)

Before any record is saved, the `AnomalyService` runs automated checks to protect the ledger from human entry errors or source system corruptions.

1. **Logical Integrity Filters**:
   - Checks if quantities or estimates are negative or zero (e.g. negative energy meter readings).
2. **Outlier Boundaries**:
   - Scans consumption data against historical averages. If a single billing period is **5x greater** than the running historical mean for that specific activity type, it is marked as `suspicious=True`.
3. **Missing Critical Data**:
   - Flags entries that have missing critical columns (e.g. empty dates or missing travel categories).

Flagged records are saved to the database with a `Pending` status and display an amber anomaly tag in the **Review Queue** dashboard tab.

---

## 5. Webpage Navigation Flow

The frontend features 6 navigation sections that form the user experience:

1. **Executive Dashboard**:
   - Displays real-time aggregated metrics (`Approved` CO₂e footprint).
   - Generates interactive, dynamic Recharts visuals (emissions share by Scope, monthly ingestion timelines).
   - Highlights data quality alerts (Pending counts, Suspicious anomaly alerts).
   - Features a **Right-Side Upload Ingestion Shortcut** containing micro-animations.
2. **Upload Ingestion Gateway**:
   - Interactive drag-and-drop file selectors for SAP, Utility, and Travel.
   - Shows active upload jobs and processed vs. failed row counts.
3. **Review Queue**:
   - Structured search-and-filter table showcasing all imported database records.
   - Expandable **Explore Details Drawer** to edit quantity errors or inspect calculation formulas.
   - Quick Action triggers (Approve & Lock, Reject).
4. **Audit Logs Timeline**:
   - Chronological change log showing user, role, action detail, and record ID.
5. **Organizations Workspace**:
   - Tenant workspace switcher to isolate regional grid factors and emission rules.
6. **Settings console**:
   - System configs and active user persona switches (e.g. Viewer/Auditor role testing).
