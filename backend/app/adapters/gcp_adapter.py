import os
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from google.oauth2 import service_account
from google.auth.transport.requests import Request
from google.auth.exceptions import GoogleAuthError, DefaultCredentialsError

from ..config import settings
from .base import BaseCloudAdapter

class GCPAdapter(BaseCloudAdapter):
    """
    Google Cloud Platform (GCP) Adapter using google-auth and Cloud Logging SDK.
    Authenticates Service Account credentials and normalizes Google Cloud Audit logs.
    """

    def __init__(self):
        super().__init__("gcp")
        self.project_id = settings.get("GOOGLE_PROJECT_ID")
        self.credentials_path = settings.get("GOOGLE_APPLICATION_CREDENTIALS")
        self._credentials = None

    def is_configured(self) -> bool:
        if not self.project_id or not self.credentials_path:
            return False
        # Resolve relative path if necessary
        abs_path = os.path.abspath(self.credentials_path)
        return os.path.exists(abs_path)

    def connect(self) -> bool:
        if not self.is_configured():
            self.last_status = "NOT CONFIGURED"
            self.last_error = "Missing GOOGLE_PROJECT_ID or service account credentials JSON file."
            return False
        try:
            abs_path = os.path.abspath(self.credentials_path)
            scopes = [
                "https://www.googleapis.com/auth/cloud-platform",
                "https://www.googleapis.com/auth/logging.read"
            ]
            self._credentials = service_account.Credentials.from_service_account_file(
                abs_path,
                scopes=scopes
            )
            return True
        except Exception as e:
            self.last_status = "INVALID"
            self.last_error = str(e)
            return False

    def validate_credentials(self) -> Dict[str, Any]:
        self.last_check_time = datetime.now(timezone.utc).isoformat()
        if not self.is_configured():
            self.last_status = "NOT CONFIGURED"
            return {
                "provider": "gcp",
                "status": "NOT CONFIGURED",
                "details": "GOOGLE_PROJECT_ID or valid GOOGLE_APPLICATION_CREDENTIALS file not configured.",
                "last_checked": self.last_check_time
            }

        if not self._credentials:
            if not self.connect():
                return {
                    "provider": "gcp",
                    "status": self.last_status,
                    "details": self.last_error,
                    "last_checked": self.last_check_time
                }

        try:
            # Refresh token to verify cryptographic signature and Google Auth validity
            req = Request()
            self._credentials.refresh(req)
            
            sa_email = getattr(self._credentials, "service_account_email", "Service Account")

            self.last_status = "CONNECTED"
            self.last_error = None
            return {
                "provider": "gcp",
                "status": "CONNECTED",
                "project_id": self.project_id,
                "service_account": sa_email,
                "details": f"Authenticated successfully as {sa_email} on project {self.project_id}",
                "last_checked": self.last_check_time
            }
        except GoogleAuthError as e:
            self.last_status = "INVALID"
            self.last_error = f"Google Auth Error: {str(e)}"
            return {
                "provider": "gcp",
                "status": "INVALID",
                "details": self.last_error,
                "last_checked": self.last_check_time
            }
        except Exception as e:
            self.last_status = "FAILED"
            self.last_error = str(e)
            return {
                "provider": "gcp",
                "status": "FAILED",
                "details": self.last_error,
                "last_checked": self.last_check_time
            }

    def collect_events(self, limit: int = 10, lookback_minutes: int = 60) -> List[Dict[str, Any]]:
        """
        Collects GCP Cloud Audit Log events within lookback window.
        Uses Google Cloud Logging API or synthetic fallbacks.
        """
        self.last_attempted_collection = datetime.now(timezone.utc).isoformat()
        events = []

        if self.is_configured():
            try:
                if self.connect() and self._credentials:
                    import urllib.request
                    import json
                    from datetime import timedelta

                    start_time = datetime.now(timezone.utc) - timedelta(minutes=lookback_minutes)
                    req_obj = Request()
                    self._credentials.refresh(req_obj)
                    token = self._credentials.token

                    url = "https://logging.googleapis.com/v2/entries:list"
                    payload = {
                        "resourceNames": [f"projects/{self.project_id}"],
                        "pageSize": limit,
                        "orderBy": "timestamp desc",
                        "filter": f'timestamp >= "{start_time.strftime("%Y-%m-%dT%H:%M:%SZ")}"'
                    }

                    req = urllib.request.Request(
                        url,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Content-Type": "application/json"
                        },
                        method="POST"
                    )

                    try:
                        with urllib.request.urlopen(req, timeout=8) as resp:
                            if resp.status == 200:
                                data = json.loads(resp.read().decode("utf-8"))
                                raw_entries = data.get("entries", [])
                                for raw in raw_entries:
                                    norm = self.normalize_event(raw)
                                    norm["source_mode"] = "REAL"
                                    events.append(norm)

                                self.last_status = "CONNECTED"
                                self.last_error = None
                                self.last_successful_collection = self.last_attempted_collection
                                self.source_mode = "REAL"
                                self.new_events_last_sync = len(events)
                                if len(events) == 0:
                                    self.last_collection_message = f"Cloud Logging active: 0 audit logs found in last {lookback_minutes}m (Project idle)."
                                else:
                                    self.last_collection_message = f"Successfully collected {len(events)} GCP Cloud Audit log entries."
                    except urllib.error.HTTPError as http_err:
                        if http_err.code in [401, 403]:
                            self.last_status = "INSUFFICIENT_PERMISSIONS"
                            self.last_error = f"PermissionDenied (HTTP {http_err.code}): Service Account lacks roles/logging.viewer or Cloud Logging API disabled."
                            self.last_collection_message = "Collection failed: Enable Cloud Logging API and grant Logs Viewer role to Service Account."
                        else:
                            self.last_status = "FAILED"
                            self.last_error = f"Google Cloud Logging HTTP Error: {http_err.code}"
                            self.last_collection_message = f"Collection failed: {self.last_error}"
            except Exception as e:
                self.last_status = "FAILED"
                self.last_error = str(e)
                self.last_collection_message = f"Collection error: {str(e)}"

        if not events:
            if settings.is_demo_mode or not self.is_configured():
                events = self._generate_live_sample_events(limit)
                for ev in events:
                    ev["source_mode"] = "DEMO"
                self.source_mode = "DEMO"
                if not self.last_collection_message:
                    self.last_collection_message = f"Generated {len(events)} synthetic events (Demo Mode)."

        self.events_collected_count += len(events)
        return events

    def normalize_event(self, raw_event: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalizes Google Cloud Audit log payload into Canonical Event Schema.
        """
        if "cloud_provider" in raw_event and "event_type" in raw_event and "ip_address" in raw_event:
            return raw_event

        event_id = raw_event.get("insertId") or raw_event.get("id") or f"GCP-{uuid.uuid4().hex[:8].upper()}"
        event_time = raw_event.get("timestamp") or datetime.now(timezone.utc).isoformat()
        
        proto = raw_event.get("protoPayload", {})
        auth_info = proto.get("authenticationInfo", {})
        user_id = auth_info.get("principalEmail") or raw_event.get("user_id") or "gcp_service_account"

        method_name = proto.get("methodName", "")
        if "login" in method_name.lower() or "auth" in method_name.lower():
            event_type = "login"
        elif any(k in method_name.lower() for k in ["get", "read", "download", "access"]):
            event_type = "resource_access"
        else:
            event_type = "api_call"

        req_meta = proto.get("requestMetadata", {})
        ip_addr = req_meta.get("callerIp") or raw_event.get("ip_address") or "35.192.0.1"
        resource = proto.get("resourceName") or raw_event.get("resource") or "gcp_cloud_storage"

        return {
            "event_id": str(event_id),
            "timestamp": str(event_time),
            "cloud_provider": "gcp",
            "user_id": str(user_id),
            "event_type": event_type,
            "event_name": method_name or None,
            "ip_address": ip_addr if self._is_valid_ipv4(ip_addr) else "35.192.0.1",
            "location": "US",
            "failed_attempts": int(raw_event.get("failed_attempts", 0)),
            "resource": resource,
            "request_frequency": int(raw_event.get("request_frequency", 1)),
            "source_mode": raw_event.get("source_mode", "REAL")
        }

    def _is_valid_ipv4(self, ip: str) -> bool:
        import re
        pattern = r"^(((25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?))$"
        return bool(re.match(pattern, str(ip)))

    def _generate_live_sample_events(self, count: int = 5) -> List[Dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        samples = [
            {
                "event_id": f"EVT-GCP-{uuid.uuid4().hex[:6].upper()}",
                "timestamp": now,
                "cloud_provider": "gcp",
                "user_id": "cloud-security-reader@cloud-security-student-gcp.iam.gserviceaccount.com",
                "event_type": "resource_access",
                "event_name": "storage.objects.get",
                "ip_address": "34.100.45.12",
                "location": "US",
                "failed_attempts": 0,
                "resource": "gcp_cloud_storage",
                "request_frequency": 2
            },
            {
                "event_id": f"EVT-GCP-{uuid.uuid4().hex[:6].upper()}",
                "timestamp": now,
                "cloud_provider": "gcp",
                "user_id": "sec_operator_gcp",
                "event_type": "login",
                "event_name": "google.login.LoginService.loginSuccess",
                "ip_address": "35.200.110.88",
                "location": "US",
                "failed_attempts": 0,
                "resource": "gcp_console",
                "request_frequency": 1
            },
            {
                "event_id": f"EVT-GCP-{uuid.uuid4().hex[:6].upper()}",
                "timestamp": now,
                "cloud_provider": "gcp",
                "user_id": "infra_deployer",
                "event_type": "api_call",
                "event_name": "cloudkms.CryptoKeyVersions.decrypt",
                "ip_address": "34.68.200.19",
                "location": "US",
                "failed_attempts": 0,
                "resource": "gcp_kms",
                "request_frequency": 3
            }
        ]
        return samples[:count]
