#!/usr/bin/env bash
set -euo pipefail

# Farben für bessere Lesbarkeit
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

ENV_NAME="semantic_layer"

echo -e "${YELLOW}=== 1. Prüfe & konfiguriere Conda-Environment (${ENV_NAME}) ===${NC}"
if ! command -v conda >/dev/null 2>&1; then
    echo -e "${RED}✗ Fehler: 'conda' wurde nicht im PATH gefunden.${NC}"
    exit 1
fi

# Conda für nicht-interaktive Bash-Skripte initialisieren
eval "$(conda shell.bash hook)"

# Prüfen, ob das Environment bereits existiert
if conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
    echo -e "${GREEN}✓ Conda-Environment '${ENV_NAME}' existiert bereits.${NC}"
else
    echo "Erstelle Conda-Environment '${ENV_NAME}' (Python 3.12)..."
    conda create -y --name "$ENV_NAME" python=3.12
    echo -e "${GREEN}✓ Conda-Environment '${ENV_NAME}' erstellt.${NC}"
fi

echo "Aktiviere Conda-Environment '${ENV_NAME}'..."
conda activate "$ENV_NAME"

if [ -f "requirements.txt" ]; then
    echo "Installiere/aktualisiere Pakete aus requirements.txt..."
    pip install -q -r requirements.txt
    echo -e "${GREEN}✓ Requirements installiert.${NC}"
else
    echo -e "${RED}✗ Warnung: Keine requirements.txt gefunden!${NC}"
fi

echo -e "\n${YELLOW}=== 2. Prüfe Colima-Status ===${NC}"
if ! colima status >/dev/null 2>&1; then
    echo "Colima läuft nicht. Starte Colima (Apple Silicon vz + virtiofs)..."
    colima start --vm-type vz --vz-rosetta --mount-type virtiofs --cpu 4 --memory 4
else
    echo -e "${GREEN}✓ Colima läuft bereits.${NC}"
fi

echo -e "\n${YELLOW}=== 3. Starte RustFS via Docker Compose ===${NC}"
docker compose up -d rustfs

echo "Warte auf RustFS S3-Endpoint (http://localhost:9000)..."
MAX_RETRIES=30
COUNT=0
until curl -s -o /dev/null http://localhost:9000; do
    COUNT=$((COUNT + 1))
    if [ "$COUNT" -ge "$MAX_RETRIES" ]; then
        echo -e "${RED}✗ Fehler: RustFS ist nach ${MAX_RETRIES} Sekunden nicht erreichbar.${NC}"
        exit 1
    fi
    sleep 1
done
echo -e "${GREEN}✓ RustFS ist bereit.${NC}"

echo -e "\n${YELLOW}=== 4. Führe ETL-Python-Skripte aus (Bronze -> Silver) ===${NC}"
echo "-> Starte generate_bronze.py..."
python generate_bronze.py

echo "-> Starte transform_silver.py..."
python transform_silver.py
echo -e "${GREEN}✓ ETL-Pipeline erfolgreich durchlaufen.${NC}"

echo -e "\n${YELLOW}=== 5. End-to-End Integrationstest (DuckDB S3-Abfrage) ===${NC}"
python - <<'EOF'
import duckdb

con = duckdb.connect(":memory:")
con.execute("INSTALL httpfs; LOAD httpfs;")
con.execute("""
    CREATE SECRET rustfs_secret (
        TYPE s3,
        KEY_ID 'stackitadmin',
        SECRET 'stackitsecret123',
        REGION 'eu01',
        ENDPOINT 'localhost:9000',
        URL_STYLE 'path',
        USE_SSL false
    );
""")

# Prüfe Zeilenanzahl in allen 4 Silver-Tabellen
tables = [
    "dim_service_centers.parquet",
    "dim_employers.parquet",
    "dim_products.parquet",
    "fact_orders.parquet"
]

for tbl in tables:
    count = con.execute(f"SELECT COUNT(*) FROM read_parquet('s3://silver/{tbl}')").fetchone()[0]
    assert count > 0, f"Fehler: {tbl} ist leer!"
    print(f"  ✓ s3://silver/{tbl}: {count} Zeilen")

# Teste Star-Schema Join über alle 4 Parquet-Dateien
query = """
    SELECT
        sc.region,
        p.category,
        COUNT(o.order_id) AS anzahl_bestellungen,
        ROUND(SUM(o.total_amount_eur), 2) AS umsatz_eur
    FROM read_parquet('s3://silver/fact_orders.parquet') o
    JOIN read_parquet('s3://silver/dim_products.parquet') p ON o.product_id = p.product_id
    JOIN read_parquet('s3://silver/dim_employers.parquet') e ON o.employer_id = e.employer_id
    JOIN read_parquet('s3://silver/dim_service_centers.parquet') sc ON e.service_center_id = sc.center_id
    WHERE o.status = 'COMPLETED'
    GROUP BY sc.region, p.category
    ORDER BY umsatz_eur DESC
    LIMIT 5;
"""
results = con.execute(query).fetchall()
assert len(results) > 0, "Fehler: Join-Test lieferte keine Ergebnisse!"

print("\nTop 5 Umsatz-Kombinationen (Status = COMPLETED):")
for row in results:
    print(f"  Region: {row[0]:<10} | Kategorie: {row[1]:<15} | Bestellungen: {row[2]:<4} | Umsatz: {row[3]} €")
EOF

echo -e "\n${GREEN}=== Alle Tests erfolgreich bestanden! ===${NC}"
