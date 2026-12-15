#!/usr/bin/env bash
# Puts GymBase online. Run it in Azure Cloud Shell (Bash), from the project folder:
#   bash azure/deploy.sh
# It's safe to run again: it updates the same web app.
set -euo pipefail
cd "$(dirname "$0")/.."

RG="${RG:-gymbase-rg}"
SERVER="${SERVER:-gymbase-css475}"
PLAN="gymbase-plan"
# Regions an Azure for Students account may use, closest to the database first.
REGIONS="${REGIONS:-denmarkeast norwayeast francecentral northcentralus canadacentral}"

echo "Database server: $SERVER (resource group $RG)"
ADMIN_USER=$(az mysql flexible-server show -g "$RG" -n "$SERVER" --query administratorLogin -o tsv)
STATE=$(az mysql flexible-server show -g "$RG" -n "$SERVER" --query state -o tsv)
DB_HOST=$(az mysql flexible-server show -g "$RG" -n "$SERVER" --query fullyQualifiedDomainName -o tsv)

echo
echo "This will:"
echo "  - create a free (F1) web app in $RG"
echo "  - let Azure services reach the database (a password is still required)"
echo "  - reset the online gymbase data to the original sample rows"
read -r -p "Continue? (y/n) " ok
[ "$ok" = "y" ] || exit 1
read -r -s -p "MySQL password for $ADMIN_USER: " ADMIN_PASSWORD; echo

if [ "$STATE" = "Stopped" ]; then
  echo "Starting the database server (a few minutes)..."
  az mysql flexible-server start -g "$RG" -n "$SERVER" -o none
fi

echo "1/4 Opening the database to Azure services..."
az mysql flexible-server firewall-rule create -g "$RG" -n "$SERVER" \
  --rule-name AllowAzureServices --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0 -o none

echo "2/4 Setting up the app's database login and sample data..."
DB_USER=gymapp
DB_PASSWORD="Gb1-$(openssl rand -hex 16)"
RESET_CODE=$(openssl rand -hex 5)
export DB_HOST DB_USER DB_PASSWORD ADMIN_USER ADMIN_PASSWORD DB_NAME=gymbase DB_SSL="${DB_SSL:-true}"
python3 -m venv /tmp/gymbase-venv
/tmp/gymbase-venv/bin/pip install -q --disable-pip-version-check -r backend/requirements.txt
/tmp/gymbase-venv/bin/python azure/setup_db.py
unset ADMIN_PASSWORD

echo "3/4 Creating the web app..."
if ! az appservice plan show -g "$RG" -n "$PLAN" --query id -o tsv 2>/dev/null | grep -q .; then
  made=""
  for region in $REGIONS; do
    if az appservice plan create -g "$RG" -n "$PLAN" --is-linux --sku F1 -l "$region" -o none 2>/tmp/plan.err; then
      echo "    region: $region"; made=1; break
    fi
    echo "    $region isn't available, trying the next one"
  done
  if [ -z "$made" ]; then cat /tmp/plan.err; exit 1; fi
fi
APP=$(az webapp list -g "$RG" --query "[?starts_with(name,'gymbase-')].name | [0]" -o tsv)
if [ -z "$APP" ]; then
  APP="gymbase-$(openssl rand -hex 3)"
  az webapp create -g "$RG" -p "$PLAN" -n "$APP" --runtime "PYTHON:3.12" -o none
fi
az webapp update -g "$RG" -n "$APP" --https-only true -o none
az webapp config appsettings set -g "$RG" -n "$APP" -o none --settings \
  SCM_DO_BUILD_DURING_DEPLOYMENT=true DB_HOST="$DB_HOST" DB_PORT=3306 DB_USER="$DB_USER" \
  DB_PASSWORD="$DB_PASSWORD" DB_NAME=gymbase DB_SSL=true RESET_CODE="$RESET_CODE"
az webapp config set -g "$RG" -n "$APP" -o none \
  --startup-file "gunicorn --bind=0.0.0.0 --timeout 120 --workers=1 --threads=4 --chdir backend app:app"

echo "4/4 Uploading the code (a few minutes)..."
rm -f /tmp/gymbase-app.zip
zip -qr /tmp/gymbase-app.zip requirements.txt backend frontend database/sample_data.sql \
  -x 'backend/.env' '*__pycache__*'
az webapp deploy -g "$RG" -n "$APP" --src-path /tmp/gymbase-app.zip --type zip -o none

URL="https://$(az webapp show -g "$RG" -n "$APP" --query defaultHostName -o tsv)"
echo "Waiting for the site to start..."
for _ in $(seq 1 30); do
  if curl -fsS -m 20 "$URL/api/health" >/dev/null 2>&1; then
    echo; echo "GymBase is online:  $URL"
    echo "Reset page:         $URL/reset"
    echo "Reset code:         $RESET_CODE   (write this down)"
    exit 0
  fi
  sleep 10
done
echo "The site didn't start in time. See why with:"
echo "  az webapp log tail -g $RG -n $APP"
exit 1
