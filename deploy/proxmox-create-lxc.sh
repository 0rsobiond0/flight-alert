#!/usr/bin/env bash
# Flight Alert — Community Script per Proxmox VE
#
# Esegui dal nodo Proxmox (shell o noVNC):
#   bash <(curl -fsSL https://raw.githubusercontent.com/0rsobiond0/flight-alert/main/deploy/proxmox-create-lxc.sh)
#
# Crea un container LXC Debian 12, installa il bot, configura le notifiche email
# e avvia il timer systemd ogni 6 ore.

set -euo pipefail

# ── Colori ────────────────────────────────────────────────────────────────────
YW="\033[33m"; GN="\033[32m"; RD="\033[31m"; BL="\033[36m"; CL="\033[0m"

header_info() {
  clear
  echo -e "${BL}"
  echo "  ╔══════════════════════════════════════════════════╗"
  echo "  ║           ✈  Flight Alert LXC Setup  ✈           ║"
  echo "  ║   Voli low-cost da Milano e Londra via Email     ║"
  echo "  ║   github.com/0rsobiond0/flight-alert             ║"
  echo "  ╚══════════════════════════════════════════════════╝"
  echo -e "${CL}"
}

msg()  { echo -e "  ${GN}✔${CL}  $*"; }
warn() { echo -e "  ${YW}⚠${CL}  $*"; }
err()  { echo -e "  ${RD}✘${CL}  $*" >&2; exit 1; }
ask()  { printf "  ${YW}?${CL}  %s " "$*"; }

# ── Requisiti ─────────────────────────────────────────────────────────────────
[[ "$(id -u)" -ne 0 ]]        && err "Eseguire come root sul nodo Proxmox"
command -v pct  >/dev/null    || err "'pct' non trovato — eseguire sul nodo Proxmox"
command -v pvesh >/dev/null   || err "'pvesh' non trovato — eseguire sul nodo Proxmox"

header_info

# ── Configurazione container ──────────────────────────────────────────────────
echo -e "  ${BL}── Configurazione container ─────────────────────────${CL}"

ask "ID container [invio = prossimo disponibile]:"; read -r CT_ID
[[ -z "$CT_ID" ]] && CT_ID=$(pvesh get /cluster/nextid 2>/dev/null || echo "200")

ask "Nome host [flight-alert]:"; read -r CT_HOSTNAME
CT_HOSTNAME="${CT_HOSTNAME:-flight-alert}"

ask "RAM in MB [512]:"; read -r CT_RAM
CT_RAM="${CT_RAM:-512}"

ask "Disco in GB [4]:"; read -r CT_DISK
CT_DISK="${CT_DISK:-4}"

ask "Bridge di rete [vmbr0]:"; read -r CT_BRIDGE
CT_BRIDGE="${CT_BRIDGE:-vmbr0}"

ask "IP del container (es. 192.168.1.50/24) oppure invio per DHCP:"; read -r CT_IP

ask "Password root del container:"; read -rs CT_PASSWORD; echo
[[ -z "$CT_PASSWORD" ]] && err "La password non può essere vuota"

# ── Configurazione email ──────────────────────────────────────────────────────
echo
echo -e "  ${BL}── Notifiche Email ──────────────────────────────────${CL}"
echo    "  Il bot invia le offerte via SMTP con STARTTLS."
echo    "  Per Gmail: Account Google → Sicurezza → Password per le app"
echo

ask "SMTP host [smtp.gmail.com]:"; read -r SMTP_HOST
SMTP_HOST="${SMTP_HOST:-smtp.gmail.com}"

ask "SMTP port [587]:"; read -r SMTP_PORT
SMTP_PORT="${SMTP_PORT:-587}"

ask "Email mittente (SMTP_USER):"; read -r SMTP_USER
[[ -z "$SMTP_USER" ]] && err "SMTP_USER obbligatorio"

ask "Password app SMTP:"; read -rs SMTP_PASSWORD; echo
[[ -z "$SMTP_PASSWORD" ]] && err "SMTP_PASSWORD obbligatoria"

ask "Email destinatario (dove ricevere le offerte):"; read -r EMAIL_TO
[[ -z "$EMAIL_TO" ]] && err "EMAIL_TO obbligatorio"

# ── Configurazione ricerca ────────────────────────────────────────────────────
echo
echo -e "  ${BL}── Parametri di ricerca ─────────────────────────────${CL}"
echo    "  Milano (MXP/BGY/LIN): cerca voli sotto budget."
echo    "  Londra (STN/LGW/LHR/LTN/LCY): invia sempre l'offerta più economica."
echo

ask "Aeroporti di partenza, separati da virgola [MXP,BGY,LIN,STN,LGW,LHR,LTN,LCY]:"; read -r ORIGINS
ORIGINS="${ORIGINS:-MXP,BGY,LIN,STN,LGW,LHR,LTN,LCY}"

ask "Budget massimo EUR per 2 persone, solo per origini italiane [100]:"; read -r MAX_EUR
MAX_EUR="${MAX_EUR:-100}"

ask "Notti minime [2]:"; read -r MIN_NIGHTS
MIN_NIGHTS="${MIN_NIGHTS:-2}"

ask "Notti massime [4]:"; read -r MAX_NIGHTS
MAX_NIGHTS="${MAX_NIGHTS:-4}"

ask "Cerca voli fino a data YYYY-MM-DD [2027-07-31]:"; read -r SEARCH_UNTIL
SEARCH_UNTIL="${SEARCH_UNTIL:-2027-07-31}"

echo
echo -e "  ${BL}── Vincoli voli da Londra ───────────────────────────${CL}"
echo    "  Andata entro questa data, ritorno dopo questa data."

ask "Data spartiacque Londra [2027-07-03]:"; read -r LONDON_DATE
LONDON_DATE="${LONDON_DATE:-2027-07-03}"

# ── Trova storage e template ───────────────────────────────────────────────────
echo
msg "Cerco storage disponibile..."
STORAGE=$(pvesm status -content rootdir 2>/dev/null | awk 'NR>1 && $3=="active" {print $1; exit}')
[[ -z "$STORAGE" ]] && STORAGE="local-lvm"
msg "Storage: $STORAGE"

msg "Cerco template Debian 12..."
TEMPLATE=$(pveam list local 2>/dev/null | awk '/debian-12/{print $1; exit}')
if [[ -z "$TEMPLATE" ]]; then
  msg "Template non trovato, scarico Debian 12..."
  pveam update >/dev/null 2>&1
  AVAILABLE=$(pveam available --section system 2>/dev/null | awk '/debian-12/{print $2; exit}')
  [[ -z "$AVAILABLE" ]] && err "Impossibile trovare un template Debian 12 — eseguire 'pveam update' e riprovare"
  pveam download local "$AVAILABLE"
  TEMPLATE="local:vztmpl/$AVAILABLE"
fi
msg "Template: $TEMPLATE"

# ── Crea il container ─────────────────────────────────────────────────────────
echo
msg "Creo container LXC $CT_ID ($CT_HOSTNAME)..."

NET_CONFIG="name=eth0,bridge=${CT_BRIDGE}"
if [[ -n "$CT_IP" ]]; then
  GW=$(echo "$CT_IP" | awk -F'[./]' '{print $1"."$2"."$3".1"}')
  ask "Gateway [${GW}]:"; read -r CT_GW
  CT_GW="${CT_GW:-$GW}"
  NET_CONFIG="${NET_CONFIG},ip=${CT_IP},gw=${CT_GW}"
else
  NET_CONFIG="${NET_CONFIG},ip=dhcp"
fi

pct create "$CT_ID" "$TEMPLATE" \
  --hostname   "$CT_HOSTNAME"   \
  --password   "$CT_PASSWORD"   \
  --memory     "$CT_RAM"        \
  --rootfs     "${STORAGE}:${CT_DISK}" \
  --net0       "$NET_CONFIG"    \
  --unprivileged 1              \
  --features   nesting=1        \
  --start      1                \
  --ostype     debian

msg "Container $CT_ID avviato"
sleep 5   # attende che systemd sia pronto

# ── Installa dipendenze ───────────────────────────────────────────────────────
msg "Installo dipendenze (git, python3, pip)..."
pct exec "$CT_ID" -- bash -c "
  set -euo pipefail
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
    git python3 python3-venv python3-pip ca-certificates
"

# ── Clona il repository ───────────────────────────────────────────────────────
msg "Clono il repository da GitHub..."
pct exec "$CT_ID" -- bash -c "
  git clone --quiet https://github.com/0rsobiond0/flight-alert /opt/flight-alert
"

# ── Setup utente, directory e virtualenv ──────────────────────────────────────
msg "Configuro utente di sistema e virtualenv..."
pct exec "$CT_ID" -- bash -c "
  set -euo pipefail
  useradd --system --home-dir /opt/flight-alert --shell /usr/sbin/nologin flight-alert 2>/dev/null || true
  mkdir -p /var/lib/flight-alert /etc/flight-alert
  chown flight-alert:flight-alert /var/lib/flight-alert
  chmod 750 /var/lib/flight-alert
  chmod 750 /etc/flight-alert
  python3 -m venv /opt/flight-alert/.venv
  /opt/flight-alert/.venv/bin/pip install -q --upgrade pip
  /opt/flight-alert/.venv/bin/pip install -q /opt/flight-alert
"

# ── Scrivi configurazione ─────────────────────────────────────────────────────
msg "Scrivo /etc/flight-alert/flight-alert.env..."
pct exec "$CT_ID" -- bash -c "cat > /etc/flight-alert/flight-alert.env" <<EOF
# Generato da proxmox-create-lxc.sh il $(date +%Y-%m-%d)
ORIGINS=${ORIGINS}
PASSENGERS=2
MIN_NIGHTS=${MIN_NIGHTS}
MAX_NIGHTS=${MAX_NIGHTS}
MAX_TOTAL_EUR=${MAX_EUR}
SEARCH_UNTIL=${SEARCH_UNTIL}
CHECK_INTERVAL_HOURS=6
PROVIDER=ryanair
STATE_DB=/var/lib/flight-alert/offers.db

# Londra: andata entro questa data, ritorno dopo
LONDON_OUTBOUND_BEFORE=${LONDON_DATE}
LONDON_INBOUND_AFTER=${LONDON_DATE}

# Email via SMTP
DRY_RUN=false
SMTP_HOST=${SMTP_HOST}
SMTP_PORT=${SMTP_PORT}
SMTP_USER=${SMTP_USER}
SMTP_PASSWORD=${SMTP_PASSWORD}
EMAIL_TO=${EMAIL_TO}
EOF
pct exec "$CT_ID" -- chmod 600 /etc/flight-alert/flight-alert.env
pct exec "$CT_ID" -- chown root:flight-alert /etc/flight-alert/flight-alert.env

# ── Installa systemd units ────────────────────────────────────────────────────
msg "Installo unit systemd..."
pct exec "$CT_ID" -- bash -c "
  cp /opt/flight-alert/deploy/flight-alert.service /etc/systemd/system/
  cp /opt/flight-alert/deploy/flight-alert.timer   /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable flight-alert.timer
"

# ── Primo ciclo di test (dry-run, nessuna email inviata) ──────────────────────
msg "Eseguo un ciclo di prova offline (dry-run, nessuna email)..."
pct exec "$CT_ID" -- bash -c "
  set -a; source /etc/flight-alert/flight-alert.env; set +a
  DRY_RUN=true /opt/flight-alert/.venv/bin/python -m flight_alert --once --dry-run 2>&1 | tail -5
" || warn "Dry-run con errori — controlla i log prima di avviare il timer"

# ── Avvia il timer ────────────────────────────────────────────────────────────
msg "Avvio il timer (ogni 6 ore)..."
pct exec "$CT_ID" -- systemctl start flight-alert.timer

# ── Riepilogo finale ──────────────────────────────────────────────────────────
CT_IP_ACTUAL=$(pct exec "$CT_ID" -- hostname -I 2>/dev/null | awk '{print $1}' || echo "n/d")
echo
echo -e "  ${GN}╔══════════════════════════════════════════════════╗"
echo -e "  ║          ✅  Installazione completata!           ║"
echo -e "  ╠══════════════════════════════════════════════════╣"
printf  "  ║  Container : CT %-3s %-28s║\n"  "$CT_ID"   "($CT_HOSTNAME)"
printf  "  ║  IP        : %-36s║\n"           "$CT_IP_ACTUAL"
printf  "  ║  Email a   : %-36s║\n"           "$EMAIL_TO"
printf  "  ║  Origini   : %-36s║\n"           "$ORIGINS"
printf  "  ║  Budget IT : <= %-3s EUR · notti %-2s–%-2s          ║\n" "$MAX_EUR" "$MIN_NIGHTS" "$MAX_NIGHTS"
printf  "  ║  Londra    : andata ≤ %-10s · ritorno ≥ %-3s║\n" "$LONDON_DATE" "$LONDON_DATE"
echo -e "  ╠══════════════════════════════════════════════════╣"
echo -e "  ║  Log live:                                       ║"
printf  "  ║    pct exec %-3s -- journalctl -u               ║\n" "$CT_ID"
echo -e "  ║    flight-alert.service -f                       ║"
echo -e "  ╚══════════════════════════════════════════════════╝${CL}"
echo
