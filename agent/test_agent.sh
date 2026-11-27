#!/usr/bin/env bash
# Smoke-Test für Agent + Chat-Client: Health, Katalog, eine NL-Frage pro Modell
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="${SCRIPT_DIR}/../docker-compose.yml"
BASE_URL="${BASE_URL:-http://localhost:3000/api}"   # über nginx-Proxy; direkt: http://localhost:8080
QUESTION="${1:-Welcher Umsatz wurde pro Region mit abgeschlossenen Bestellungen erzielt?}"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}=== 1. Starte Agent und Chat-Client ===${NC}"
docker compose -f "$COMPOSE_FILE" up -d --build agent chat-client

COUNT=0
until curl -sf "${BASE_URL}/health" >/dev/null 2>&1; do
    COUNT=$((COUNT + 1))
    if [ "$COUNT" -ge 30 ]; then
        echo -e "${RED}✗ Agent nicht erreichbar. Prüfe: docker logs agent${NC}"; exit 1
    fi
    sleep 1
done

echo -e "\n${YELLOW}=== 2. Health & Katalog ===${NC}"
BASE_URL="$BASE_URL" QUESTION="$QUESTION" python3 - <<'EOF'
import json, os, urllib.request

base = os.environ["BASE_URL"]

def get(path):
    with urllib.request.urlopen(base + path, timeout=30) as r:
        return json.loads(r.read())

health = get("/health")
assert all(v == "ok" for v in health.values()), f"Health nicht ok: {health}"
print(f"  ✓ Health: {health}")

catalog = get("/catalog")
names = [c["name"] for c in catalog["cubes"]]
assert names, "Katalog ist leer!"
print(f"  ✓ Katalog: {len(names)} Cubes {names}")

print("\n=== 3. NL -> Cube-Query je Modell ===")
for model in get("/models")["models"]:
    req = urllib.request.Request(
        base + "/chat",
        data=json.dumps({"question": os.environ["QUESTION"], "model": model}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read())
    assert d["results"], f"{model}: keine erfolgreiche Cube-Query! Schritte: {d['steps']}"
    q = d["results"][-1]["query"]
    print(f"  ✓ {model} ({d['duration_s']}s, {len(d['attempts'])} Versuch(e))")
    print(f"      Query: {json.dumps(q, ensure_ascii=False)}")
    print(f"      Antwort: {d['answer'][:160].replace(chr(10), ' ')}")
EOF

echo -e "\n${GREEN}=== Agent-Smoke-Test erfolgreich ===${NC}"
echo "Chat-Client: http://localhost:3000"
