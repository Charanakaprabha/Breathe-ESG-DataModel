# ESG Ingestion Sources & Data Quality (SOURCES.md)

This document discusses the real-world ESG data sources that this platform is designed to ingest (Utility/Electricity consumption, SAP ERP Fuel procurement, and Travel expenses), analyzing their typical structures, inconsistencies, and how the platform's normalization engine handles them.

---

## 1. Utility & Electricity Consumption Data (Scope 2)

### Real-World Ingest Characteristics
* **Common Formats**: Monthly CSV exports from utility providers (e.g., PG&E, National Grid, EDF), smart meter interval logs, or Green Button XML data.
* **Standard Fields**: `Meter ID`, `Account Number`, `Billing Period Start/End`, `Active Consumption (kWh or MWh)`, `Tariff Rate Code`, `Facility Name/ID`, `Total Cost`.

### Common Data Inconsistencies & Challenges
1. **Inconsistent Billing Cycles**: Billing cycles rarely align with calendar months (e.g., a bill spanning from December 12 to January 14).
2. **Mixed Units**: Facilities report in both `kWh` and `MWh`. Some bills use therms (for gas) or BTUs, which must be standardized.
3. **Estimated vs. Actual Readings**: Utility files often mix estimated values and actual meter reads, which can skew tracking.
4. **Missing Location Context**: Knowing the consumption quantity is insufficient; the regional grid where the consumption occurred is required to select the correct grid emission factor.

### Current Implementation vs. Limitations
* **What is Supported**:
  - Translates headers like `meterid`, `kwhconsumed`, `tariff`, and `billingperiodstart`.
  - Normalizes unit conversions, converting `MWh` (using a `1000.0` multiplier) to standard `kWh`.
  - Flags abnormal grid consumption spikes exceeding `50,000 kWh` as suspicious anomalies.
* **What is NOT Supported Yet**:
  - **No Billing Period Proration**: The platform associates the consumption with the transaction start date. In production, a billing period crossing months should be split and prorated across those months to ensure accurate annual reporting.
  - **No Grid Factor Mapping**: Uses a static global grid multiplier of `0.38` instead of mapping the facility location to localized grid factors.

---

## 2. Procurement & Supply-Chain ERP Fuel Data (Scope 1)

### Real-World Ingest Characteristics
* **Common Formats**: Material ledger exports from centralized ERP systems (e.g., SAP, Oracle Financials) in German or English CSV/Excel formats.
* **Standard Fields**: `Document Number`, `Material Number/Code`, `Plant Code (Werk)`, `Quantity (Menge)`, `Unit (Einheit)`, `Vendor (Lieferant)`, `Cost Center (Kostenstelle)`, `Posting Date (Buchungsdatum)`, `Currency`.

### Common Data Inconsistencies & Challenges
1. **Localized German Headers**: Centralized ERPs frequently export column headers in German (e.g., `Menge` for quantity, `Werk` for plant, `Buchungsdatum` for posting date).
2. **Mixed Units**: Liquid fuels are reported in Liters, Kiloliters, or US Gallons. Gaseous/solid fuels are reported in kg, lbs, or metric tons.
3. **Inconsistent Nomenclature**: Fuel types are entered in free-text fields with varying naming conventions (e.g., "Diesel Fuel", "DIESEL", "Diesel-Premium", "Kraftstoff-Diesel").

### Current Implementation vs. Limitations
* **What is Supported**:
  - Translates localized German ERP headers (e.g. `materialnummer`, `werk`, `menge`, `einheit`, `buchungsdatum`) to internal keys.
  - Converts various units (US Gallons, Liters, Kiloliters, lbs, kg) to standardized target metrics (`Liters` or `kg`).
  - Matches fuel types using substring searches (e.g. searching for "diesel", "petrol", "gasoline", "gas") to apply specific emission factors (Diesel = `2.68`, Petrol = `2.31`, Gas = `2.02`).
  - Flags quantity spikes exceeding `15,000 Liters` as anomalies.
* **What is NOT Supported Yet**:
  - **No Material Code Validation**: Real-world ERP files identify materials by internal codes (e.g. `MAT_400192`) rather than plain text names. A production system requires a mapping table that links these material codes to standardized fuel types.

---

## 3. Business Travel Expense Data (Scope 3)

### Real-World Ingest Characteristics
* **Common Formats**: Monthly exports from travel expense management software (e.g., SAP Concur, Expensify) in CSV or JSON.
* **Standard Fields**: `Employee ID`, `Transaction Date`, `Expense Category`, `Origin Airport Code`, `Destination Airport Code`, `Cabin Class`, `Hotel Room-Nights`, `Distance Travelled`, `Distance Unit`, `Amount`, `Currency`.

### Common Data Inconsistencies & Challenges
1. **Missing Distances**: Flight records often omit distance, leaving only the origin and destination airport codes.
2. **Multi-Leg Layovers**: A booking might list the starting origin and final destination, ignoring layovers (e.g., LHR-DXB-SIN is longer than LHR-SIN direct).
3. **Mixed Cabin Class Values**: Cabin classes are recorded in various formats (e.g., "Economy", "Y", "Coach", "Business", "J", "First").
4. **Hotel vs. Flight Splitting**: Travel expense reports group different types of travel (flights, hotels, taxi rides) into a single file, requiring the system to split and categorize them during processing.

### Current Implementation vs. Limitations
* **What is Supported**:
  - Automatically splits travel records into **Flights**, **Hotels**, and **Ground** activities.
  - Parses cabin classes and applies GHG Protocol class multipliers (Economy = `0.10`, Business = `0.29`, First = `0.40`).
  - If flight distance is missing, it calculates the distance between airport codes (JFK, LHR, CDG, SIN, DXB, HND, BOM, SFO) using the **Haversine formula**.
  - Standardizes distance units, converting miles to kilometers (using a `1.60934` factor).
  - Normalizes hotel nights to standardized `room-nights` and calculates emissions using a factor of `20.0 kg CO2e` per night.
  - Normalizes ground travel (e.g., taxis) using a factor of `0.17 kg CO2e` per kilometer.
* **What is NOT Supported Yet**:
  - **Limited Airport Database**: The Haversine calculator only supports a small hardcoded set of major international airports. If an unrecognized airport code is uploaded without a distance value, the system falls back to a default distance of `1500 km`.
  - **No Layover Support**: The system assumes direct routes between origin and destination airports, underestimating emissions for multi-leg journeys.
