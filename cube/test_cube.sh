#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
COMPOSE_FILE="${PROJECT_ROOT}/docker-compose.yml"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}=== 1. Starte Apache Cube Container ===${NC}"
docker compose -f "$COMPOSE_FILE" up -d cube

echo "Warte auf Apache Cube API (http://localhost:4000/readyz)..."
MAX_RETRIES=40
COUNT=0
until curl -sf http://localhost:4000/readyz >/dev/null 2>&1; do
    COUNT=$((COUNT + 1))
    if [ "$COUNT" -ge "$MAX_RETRIES" ]; then
        echo -e "${RED}✗ Fehler: Apache Cube ist nach ${MAX_RETRIES} Sekunden nicht bereit.${NC}"
        echo "Prüfe Logs mit: docker logs cube"
        exit 1
    fi
    sleep 1
done
echo -e "${GREEN}✓ Apache Cube ist bereit.${NC}"

echo -e "\n${YELLOW}=== 2. Teste Star-Schema Query gegen Cube REST-API ===${NC}"
eval "$(conda shell.bash hook)"
conda activate semantic_layer

python - <<'EOF'
import json
import urllib.request

CUBE_URL = "http://localhost:4000/cubejs-api/v1/load"

query_payload = {
    "query": {
        "measures": [
            "Orders.count",
            "Orders.total_revenue"
        ],
        "dimensions": [
            "ServiceCenters.region",
            "Products.category"
        ],
        "filters": [
            {
                "member": "Orders.status",
                "operator": "equals",
                "values": ["COMPLETED"]
            }
        ],
        "order": {
            "Orders.total_revenue": "desc"
        },
        "limit": 5
    }
}

req = urllib.request.Request(
    CUBE_URL,
    data=json.dumps(query_payload).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "Authorization": "dev-token"
    },
    method="POST"
)

with urllib.request.urlopen(req) as resp:
    assert resp.status == 200, f"HTTP-Fehler: {resp.status}"
    result = json.loads(resp.read().decode("utf-8"))

rows = result.get("data", [])
assert len(rows) > 0, "Fehler: Cube-Abfrage lieferte keine Daten zurück!"

print("✓ Cube Semantic Query erfolgreich ausgeführt!\n")
print("Top 5 Umsatz-Kombinationen über Apache Cube (Status = COMPLETED):")
for r in rows:
    region = r["ServiceCenters.region"]
    category = r["Products.category"]
    count = r["Orders.count"]
    revenue = round(float(r["Orders.total_revenue"]), 2)
    print(f"  Region: {region:<10} | Kategorie: {category:<15} | Bestellungen: {count:<4} | Umsatz: {revenue} €")
EOF

echo -e "\n${GREEN}=== Cube Integrationstest erfolgreich bestanden! ===${NC}"
