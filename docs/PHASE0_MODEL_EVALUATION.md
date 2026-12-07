# Phase 0 Model Evaluation Report

**Date:** 2026-12-07  
**Model:** `RandomForestClassifier(n_estimators=50, random_state=42)`  
**Features (6):** `failed_attempts`, `request_frequency`, `is_login`, `is_sensitive_resource`, `is_unusual_location`, `is_api_or_resource_access`

---

## 1. Changes Evaluated

1. **Location handling fix (`backend/app/modules/module2_preprocessing.py`)**:
   - Removed `"UNKNOWN"` (and null/empty strings) from `UNUSUAL_LOCATIONS`.
   - Added `get_location_status()` returning `"known"` or `"unknown"`.
   - `is_location_unusual()` now returns `0` for `"unknown"` locations and `1` only for known locations in `{"CN", "RU", "KP", "IR", "SY"}`.
2. **Training data shortcut removal (`data/generate_data.py`)**:
   - Previously, `generate_data.py` never emitted `"Unknown"` for `normal` events, allowing the model to treat `"Unknown"` as a malicious shortcut.
   - Updated `normal` event generation to include `"Unknown"` alongside `["US", "UK", "IN", "DE", "FR"]`.
3. **Held-out harder evaluation set (`data/raw/security_events_hard_eval.csv`)**:
   - Generated 150 overlapping and borderline events (seed `999`) via `data/generate_hard_eval.py`: normal events with `"Unknown"` locations, travel to `CN`/`RU`, 2–4 login failures, and moderate API bursts; slower brute-force (`3–8` failures); and low-velocity unauthorized access (`5–18` req/min) from normal/`Unknown` locations.
   - **Never used for training.**

---

## 2. BEFORE vs AFTER Results

### Original Evaluation Set (`data/raw/security_events_eval.csv`, n=150)

| Metric | BEFORE (old model + old `Unknown=1` code) | AFTER (retrained + `Unknown=0` code) |
|---|---|---|
| Accuracy | 1.0000 | 1.0000 |
| Macro Precision | 1.0000 | 1.0000 |
| Macro Recall | 1.0000 | 1.0000 |
| Macro F1 | 1.0000 | 1.0000 |

- **BEFORE per-class** (`n=14` brute_force, `120` normal, `16` unauthorized_access): 1.0000 P/R/F1 across all classes.
- **AFTER per-class** (`n=19` brute_force, `116` normal, `15` unauthorized_access): 1.0000 P/R/F1 across all classes.

### Held-Out Harder Evaluation Set (`data/raw/security_events_hard_eval.csv`, n=150)

| Metric | BEFORE | AFTER |
|---|---|---|
| Accuracy | **0.8200** | **0.7800** |
| Macro Precision | 0.8184 | 0.7930 |
| Macro Recall | 0.8563 | 0.8312 |
| Macro F1 | **0.8240** | **0.7902** |

#### Per-Class Breakdown on `security_events_hard_eval.csv`

| Class (n) | BEFORE P / R / F1 | AFTER P / R / F1 |
|---|---|---|
| `brute_force` (32) | 0.8438 / 0.8438 / 0.8438 | 0.8438 / 0.8438 / 0.8438 |
| `normal` (80) | 0.9206 / 0.7250 / 0.8112 | 0.9123 / 0.6500 / 0.7591 |
| `unauthorized_access` (38) | 0.6909 / 1.0000 / 0.8172 | 0.6230 / 1.0000 / 0.7677 |

**Confusion Matrix (`[brute_force, normal, unauthorized_access]`):**
- **BEFORE:** `[[27, 5, 0], [5, 58, 17], [0, 0, 38]]`
- **AFTER:** `[[27, 5, 0], [5, 52, 23], [0, 0, 38]]`

---

## 3. Observations

- On the original synthetic eval set, accuracy remains `1.0000` because its classes remain cleanly separated by `failed_attempts` and `request_frequency`.
- On the held-out harder eval set, accuracy **dropped from 0.8200 to 0.7800** after removing the `Unknown` shortcut and retraining. With `Unknown` no longer acting as an indicator, the tree splits more heavily on `request_frequency` (`0.3674`), `failed_attempts` (`0.2580`), `is_sensitive_resource` (`0.1834`), and `is_unusual_location` (`0.1053`), causing 23 borderline `normal` events (up from 17) to be flagged as `unauthorized_access` while `unauthorized_access` recall stays `1.0000`.
- This confirms the original 100% accuracy was an artifact of separable synthetic generation rules, and justifies using Module 6's multi-factor deterministic risk scoring (rather than raw ML classification alone) to separate Low/Medium/High/Critical alerts.
