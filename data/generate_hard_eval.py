"""
Generates a held-out harder evaluation dataset with overlapping and borderline events.
This file is NEVER used for training.
"""
import csv
import os
import random
from datetime import datetime, timedelta


def generate_ip() -> str:
    return f"{random.randint(1, 223)}.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"


def generate_hard_eval(filename: str = "data/raw/security_events_hard_eval.csv", num_records: int = 150, seed: int = 999) -> None:
    random.seed(seed)

    users = [f"user_{i:03d}" for i in range(1, 50)]
    attacker_users = [f"attacker_{i:03d}" for i in range(1, 10)]
    normal_locations = ["US", "UK", "IN", "DE", "FR"]
    unusual_locations = ["CN", "RU", "KP"]
    normal_resources = ["ec2_dashboard", "s3_public_assets", "lambda_logging", "dynamodb_cache"]
    sensitive_resources = ["s3_bucket_finance", "ec2_admin_portal", "iam_policy_manager", "kms_keys"]

    start_time = datetime(2026, 9, 1, 0, 0, 0)
    fieldnames = [
        "event_id", "timestamp", "user_id", "event_type",
        "ip_address", "location", "failed_attempts", "resource",
        "request_frequency", "label"
    ]

    os.makedirs(os.path.dirname(filename), exist_ok=True)
    with open(filename, mode="w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()

        for i in range(num_records):
            event_id = f"HARD{i:05d}"
            timestamp = (start_time + timedelta(seconds=random.randint(0, 86400))).isoformat()
            choice = random.random()

            if choice < 0.55:
                # Harder normal: includes Unknown locations, occasional travel to CN/RU,
                # moderate API bursts, or 2-3 login typos.
                user = random.choice(users)
                event_type = random.choice(["login", "resource_access", "api_call"])
                ip = generate_ip()
                location = random.choice(normal_locations + ["Unknown", "Unknown", "CN", "RU"])
                if event_type == "login":
                    failed_attempts = random.choice([0, 0, 1, 2, 3, 4])
                    resource = "cloud_console"
                    request_frequency = random.randint(1, 6)
                else:
                    failed_attempts = 0
                    # Occasional legitimate access to a sensitive resource at low frequency
                    resource = random.choice(normal_resources + sensitive_resources[:1])
                    request_frequency = random.randint(1, 12)
                label = "normal"

            elif choice < 0.80:
                # Harder brute_force: slower/borderline failed_attempts (3-7) and mixed locations
                user = random.choice(attacker_users + users)
                event_type = "login"
                ip = generate_ip()
                location = random.choice(normal_locations + unusual_locations + ["Unknown"])
                failed_attempts = random.randint(3, 8)
                resource = "cloud_console"
                request_frequency = random.randint(3, 10)
                label = "brute_force"

            else:
                # Harder unauthorized_access: attackers using normal or Unknown locations,
                # lower request_frequency (5-18) overlapping with normal bursts
                user = random.choice(attacker_users)
                event_type = random.choice(["resource_access", "api_call"])
                ip = generate_ip()
                location = random.choice(normal_locations + unusual_locations + ["Unknown"])
                failed_attempts = random.choice([0, 0, 1, 2])
                resource = random.choice(sensitive_resources)
                request_frequency = random.randint(5, 18)
                label = "unauthorized_access"

            writer.writerow({
                "event_id": event_id,
                "timestamp": timestamp,
                "user_id": user,
                "event_type": event_type,
                "ip_address": ip,
                "location": location,
                "failed_attempts": failed_attempts,
                "resource": resource,
                "request_frequency": request_frequency,
                "label": label,
            })

    print(f"Generated {num_records} hard eval events in {filename}")


if __name__ == "__main__":
    generate_hard_eval()
