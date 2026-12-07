# Common Event Schema Documentation

This schema defines the structured JSON/CSV format representing cloud security events, agreed upon by **Module 1 (Collection)**, **Module 2 (Preprocessing)**, and **Module 3 (Detection)**.

---

## 1. Schema Fields & Actual Origin in Code

This table documents the canonical schema fields, their data types, and how they are actually populated in the current codebase (`backend/app/adapters/`, `data/generate_data.py`, and `backend/app/modules/module1_event_collection.py`).

| Field Name | Data Type | Meaning | Required | Origin in Current Implementation |
| :--- | :--- | :--- | :--- | :--- |
| `event_id` | String | A unique identifier for the event (e.g., `EVT00001`). | Yes | Extracted from `EventId`/`eventID` (AWS), `id`/`correlationId` (Azure), `insertId` (GCP), `eventID`/`id` (OCI), or generated as a UUID/timestamp ID in demo/synthetic generators. |
| `timestamp` | String | ISO 8601 formatted timestamp of the event (e.g., `2026-08-27T22:30:00`). | Yes | Extracted from `EventTime` (AWS), `eventTimestamp` (Azure), `timestamp` (GCP), `eventTime` (OCI), or generated at runtime. |
| `cloud_provider` | String | Cloud provider identifier: `aws`, `azure`, `gcp`, or `oci`. | Yes (default `aws`) | Set by the normalizing adapter (`aws`, `azure`, `gcp`, `oci`) or provided in the raw event. |
| `user_id` | String | The identifier of the IAM user/role/principal initiating the event. | Yes | Extracted from `Username` (AWS), `caller`/`claims.name` (Azure), `protoPayload.authenticationInfo.principalEmail` (GCP), `data.identity.principalName` (OCI), or synthetic user IDs. |
| `event_type` | String | Normalized activity category: `login`, `resource_access`, or `api_call`. | Yes | Mapped from the provider's raw action name (`EventName`, `operationName`, `methodName`, `eventType`/`eventName`) inside each adapter's `normalize_event()`. |
| `event_name` | String | Original provider action name (e.g., `ConsoleLogin`, `storage.objects.get`). | No | Preserved from the raw provider log (`EventName`, `operationName`, `methodName`, `eventType`/`eventName`) when available. |
| `ip_address` | String | Source IPv4 address of the actor. | Yes | Extracted from `CloudTrailEvent.sourceIPAddress` (AWS), `callerIpAddress` (Azure), `protoPayload.requestMetadata.callerIp` (GCP), `data.request.callerIp` (OCI), or synthetic IPv4 fallback. |
| `location` | String | Geographic origin code (e.g., `US`, `IN`, `CN`, `Unknown`). | No (default `Unknown`) | **Not GeoIP-resolved in current code.** Live adapters currently default to `"IN"` (AWS) or `"US"` (Azure/GCP/OCI); synthetic datasets, `DEMO_SCENARIOS`, and the stream simulator supply varied codes including unusual locations (`CN`, `RU`, `KP`) and `Unknown`. |
| `failed_attempts` | Integer | Count of failed authentication attempts associated with the event. | Yes (default `0`) | **Not Redis-aggregated in current code.** Defaults to `0` in `AWSAdapter` and falls back to `raw_event.get("failed_attempts", 0)` in Azure/GCP/OCI adapters; populated in synthetic datasets and demo scenarios. |
| `resource` | String | Target cloud resource (e.g., `cloud_console`, `s3_bucket_finance`). | Yes | Extracted from `Resources` (AWS), `resourceId` (Azure), `protoPayload.resourceName` (GCP), `data.resourceName` (OCI), or synthetic resource names. |
| `request_frequency` | Integer | Request rate value (requests per minute). | Yes (default `1`) | **Not sliding-window aggregated in current code.** Defaults to `1` in `AWSAdapter` and falls back to `raw_event.get("request_frequency", 1)` in Azure/GCP/OCI adapters; populated in synthetic datasets and demo scenarios. |

---

## 2. Current Ingestion Flow

In the current implementation, each provider adapter (`AWSAdapter`, `AzureAdapter`, `GCPAdapter`, `OCIAdapter`) or synthetic/demo generator produces a dictionary matching the canonical schema above, which is validated by `SecurityEvent` in Module 1 and transformed into the 6-feature vector in Module 2 (`location` is mapped to `is_unusual_location` and `location_status`, where `Unknown` does not count as unusual).

---

## 3. Future Work (Not Yet Implemented)

The following ingestion-time enrichments are planned as future enhancements and are **not** present in the current codebase:

1. **GeoIP Resolution**: Resolving `ip_address` to `location` via a GeoIP database lookup (e.g., MaxMind GeoIP2) instead of adapter defaults/synthetic values.
2. **Stateful Login Tracking**: Computing `failed_attempts` in a stateful window cache (e.g., Redis) across recent failed login logs from the same user/IP.
3. **Sliding-Window Rate Aggregation**: Computing `request_frequency` over a sliding 1-minute ingestion window in a shared queue/cache.
