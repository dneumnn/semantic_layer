###############################################################################
#
# Dieses Skript legt automatisch die Buckets bronze und silver an 
# (falls noch nicht vorhanden) und erzeugt die 4 CSV-Dateien direkt im 
# Arbeitsspeicher ohne lokale Temporaerdateien.
#
###############################################################################
import csv
import io
import random
from datetime import datetime, timedelta
import boto3
from botocore.client import Config

# RustFS / STACKIT S3 Konfiguration
S3_ENDPOINT = "http://localhost:9000"
ACCESS_KEY = "stackitadmin"
SECRET_KEY = "stackitsecret123"
REGION = "eu01"

s3 = boto3.client(
    "s3",
    endpoint_url=S3_ENDPOINT,
    aws_access_key_id=ACCESS_KEY,
    aws_secret_access_key=SECRET_KEY,
    region_name=REGION,
    config=Config(signature_version="s3v4"),
)


def ensure_buckets(buckets: list[str]):
    existing = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
    for bucket in buckets:
        if bucket not in existing:
            s3.create_bucket(Bucket=bucket)
            print(f"Bucket '{bucket}' erstellt.")


def upload_csv(bucket: str, key: str, headers: list[str], rows: list[list]):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(headers)
    writer.writerows(rows)

    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=buffer.getvalue().encode("utf-8"),
        ContentType="text/csv",
    )
    print(f"Hochgeladen: s3://{bucket}/{key} ({len(rows)} Zeilen)")


def main():
    ensure_buckets(["bronze", "silver"])

    # 1. Service-Center Data
    service_centers = [
        ["SC-01", "  Berlin Mitte ", "DE", "Nord-Ost"],
        ["SC-02", "München Süd", "de", "Süd"],
        ["SC-03", "Stuttgart West ", "DE", "Süd-West"],
        ["SC-04", "Hamburg Hafen", "DE", "Nord"],
    ]
    upload_csv(
        "bronze",
        "service_centers.csv",
        ["center_id", "center_name", "country_code", "region"],
        service_centers,
    )

    # 2. Employer (Mitarbeiter) Data
    first_names = ["Anna", "Lukas", "Mia", "Jonas", "Elena", "Paul"]
    last_names = ["Müller", "Schmidt", "Weber", "Wagner", "Becker", "Hoffmann"]
    employers = []
    for i in range(1, 21):
        emp_id = f"EMP-{i:03d}"
        name = f" {random.choice(first_names)} {random.choice(last_names)} "
        sc_id = random.choice(service_centers)[0]
        hire_date = (datetime(2021, 1, 1) + timedelta(days=random.randint(0, 1500))).strftime("%Y-%m-%d")
        employers.append([emp_id, name, sc_id, hire_date])

    upload_csv(
        "bronze",
        "employers.csv",
        ["employer_id", "full_name", "service_center_id", "hire_date"],
        employers,
    )

    # 3. Product Data
    products = [
        ["PROD-100", "Cloud Server S", "Infrastructure", "29.90"],
        ["PROD-101", "Cloud Server M", "Infrastructure", "59.90"],
        ["PROD-102", "Managed Kubernetes", "Platform", "149.00"],
        ["PROD-103", "S3 Object Storage 1TB", "Storage", "19.50"],
        ["PROD-104", "Managed PostgreSQL", "Database", "89.00"],
    ]
    upload_csv(
        "bronze",
        "products.csv",
        ["product_id", "product_name", "category", "unit_price_eur"],
        products,
    )

    # 4. Order Data (500 Bestellungen)
    statuses = ["COMPLETED", "completed ", "PENDING", "CANCELLED"]
    orders = []
    base_date = datetime(2026, 1, 1)
    for i in range(1, 501):
        order_id = f"ORD-{i:05d}"
        emp_id = random.choice(employers)[0]
        prod = random.choice(products)
        qty = random.randint(1, 10)
        order_ts = (base_date + timedelta(hours=random.randint(0, 7000))).isoformat()
        status = random.choice(statuses)
        orders.append([order_id, emp_id, prod[0], qty, order_ts, status])

    upload_csv(
        "bronze",
        "orders.csv",
        ["order_id", "employer_id", "product_id", "quantity", "order_timestamp", "status"],
        orders,
    )


if __name__ == "__main__":
    main()
