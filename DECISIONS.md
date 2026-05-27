# Architecture & Engineering Decisions (DECISIONS.md)

This document records the major design, product, and engineering decisions made during the development of the Breathe-ESG platform, detailing why they were chosen, alternatives considered, and associated risks.

---

## 1. CSV Processing & Parsing Strategy

### Decision: Python `csv.DictReader` with Row-by-Row Exception Isolation
* **Approach**: Files are parsed using Python's standard `csv.DictReader`. If a row fails to parse or throws an arithmetic error, it is recorded as a `failed_row` in the batch logs. The ingestion loop continues, parsing subsequent rows.
* **Why**: Large corporate CSV exports often contain corrupt rows, trailing headers, or blank lines. Crashing the entire batch ingestion due to a single malformed row forces the user to manually edit and re-upload the file. Per-row isolation improves user experience by allowing partial batch success.
* **Alternative Considered**: Loading the entire CSV into memory using **Pandas**.
  * *Why Rejected*: Pandas adds ~100MB of dependency footprint to the backend container. It also reads the entire file into memory at once, which poses a memory-exhaustion risk for large datasets on standard cloud containers.
* **Risk/Limitation**: If a file has 10,000 rows and 9,999 fail, the batch succeeds with 1 row. In production, a batch failure threshold (e.g., aborting if failure rate exceeds 10%) should be implemented.

---

## 2. Dynamic ERP Header Mapping

### Decision: Soft Header Translation Supporting German ERP Localizations
* **Approach**: The platform maps headers dynamically using a lowercase, space/underscore-stripped regex matcher (`map_headers`). It explicitly maps localized German SAP ERP columns (e.g. `materialnummer`, `werk`, `kostenstelle`, `buchungsdatum`) and English synonyms.
* **Why**: Multinational enterprises often run centralized SAP instances located in Europe, where exports contain German column headers. By translating these columns automatically, the platform integrates with existing corporate ERP reports without requiring prior file manipulation.
* **Alternative Considered**: Enforcing a strict template schema where users must rename their CSV columns to match exact English keywords before uploading.
  * *Why Rejected*: Restricts flexibility. Users prefer systems that adapt to their existing files over systems that require manual formatting.
* **Risk/Limitation**: Stripping spaces/underscores could occasionally cause collisions between columns with similar names (e.g., `rateunit` and `rawunit`).

---

## 3. Scope Classification & Emission Factors

### Decision: Pre-Set Core Emission Factors and Haversine Distance Fallbacks
* **Approach**: 
  - Direct fuel combustion maps to **Scope 1**.
  - Electricity consumption maps to **Scope 2**.
  - Travel maps to **Scope 3**.
  - Standardized multipliers (e.g. `Diesel = 2.68`, `Petrol = 2.31`, `Grid = 0.38`) are hardcoded in the codebase.
  - Travel flights calculate airport-to-airport distances using coordinates of major airports (JFK, LHR, CDG, etc.) via the Haversine formula if distance is missing from the record.
* **Why**: Simplifies calculations while demonstrating the core engineering principles of carbon estimation.
* **Alternative Considered**: Integrating with a live external carbon database API (such as Climatiq or Greenhouse Gas Protocol API).
  * *Why Rejected*: Integrating live API calls within a synchronous row-by-row parsing loop introduces latency, potential timeouts, and external failure dependencies.
* **Risk/Limitation**: Hardcoded factors do not account for regional differences (e.g., electrical grids in coal-heavy regions have higher emission factors than grids in solar-heavy regions).

---

## 4. Logical Tenant Isolation

### Decision: Header-Based Multi-Tenancy (`X-Device-ID`)
* **Approach**: Client workspaces are isolated using the value of the `X-Device-ID` request header, which partitions data in shared database tables.
* **Why**: Simplifies development and testing, allowing users to switch workspaces dynamically without the overhead of managing user registration, invitations, and workspace tables.
* **Alternative Considered**: Subdomain-based routing or database-level schema separation.
  * *Why Rejected*: High setup complexity for a local evaluation project.
* **Risk/Limitation**: Relies entirely on the client passing the correct header. If the header is omitted, the user falls back to a default partition. In production, this must be replaced by a secure token-based user authentication system (like OAuth2 or JWT) where tenant IDs are embedded inside cryptographically signed session tokens.

---

## 5. Security & Authentication Gate

### Decision: Light-Theme Credentials Gate Saved to Local Storage
* **Approach**: Access to the console is gated by a login screen checking for `Admin` / `Admin@5583` credentials. The authenticated state is saved to `localStorage` under `esg_site_authenticated`.
* **Why**: Restricts visibility of the evaluation deployment to authorized users without the complexity of building database-backed session management, OAuth, or password reset services.
* **Alternative Considered**: Setting up Django standard session authentication.
  * *Why Rejected*: Django session cookies can trigger CORS configuration issues when serving requests across decoupled domains.
* **Risk/Limitation**: Anyone who inspects the frontend code can view the hardcoded password, and local storage values can be modified in the browser console. This is an intentional simplification for local verification.

---

## 6. PM/Stakeholder Questions for Production Transition

If this project were transitioning to a commercial product, the following clarifications would be raised with product management and stakeholders:

1. **Emission Factor Registry**: Will our clients require integration with specific government registries (e.g. DEFRA in the UK, EPA in the US, ADEME in France)? Should we implement historical tracking of emission factors (since multipliers vary by year)?
2. **Reviewer Approvals**: Can multiple users approve a single record? Do we need to support tiered approvals (e.g., Analyst reviews, Director approves, Auditor locks)?
3. **Data Corrections**: When an analyst edits a normalized quantity in the review queue, should we flag it as an "Analyst Override" in reports to remain compliant with audit standards?
4. **Audit Trail Retention**: What are the compliance requirements for storing audit trails? Do they need to be stored in immutable, cryptographically signed ledger formats?
