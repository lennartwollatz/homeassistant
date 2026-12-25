# Home Assistant Custom Integrations

Integrationen aus dem [Smarthome-Projekt](C:\Users\LennartWollatz\Documents\Entwicklung\smarthome) und Erweiterungen für Home Assistant.

## Kalender CalDAV (`smarthome_calendar`)

Bindet Termine direkt an die Home-Assistant-App **Kalendar** – Nachbau von Smarthome **calendar-apple**, **ohne** laufendes Smarthome-Backend.

| Quelle | Beschreibung |
|--------|----------------|
| **Apple / iCloud (CalDAV)** | Apple-ID + **app-spezifisches Passwort**, Kalender wählen, Termine per CalDAV (`https://caldav.icloud.com`). |
| **ICS-URL** | Optional: privater Webcal/ICS-Feed. |

**Installation:** Ordner `custom_components/smarthome_calendar` nach `<HA config>/custom_components/smarthome_calendar` kopieren (siehe [docs/GIT-UND-DEPLOYMENT.md](docs/GIT-UND-DEPLOYMENT.md)), Home Assistant neu starten, Integration **Smarthome Kalender** hinzufügen.

---

## Flight Inbox (`flight_inbox`)

Liest Flugbestätigungen aus einem **IMAP-Postfach**, erkennt Flugnummern und Passagiere, holt **Live-Status und Verspätung** über **AeroDataBox** (RapidAPI) und zeigt die nächsten Flüge im Dashboard (Apple-Widget-Stil).

| Komponente | Beschreibung |
|------------|----------------|
| **IMAP** | Beliebiger Server (Host, Port, SSL), Ordner z. B. `INBOX` |
| **Parser** | Heuristik für gängige Airlines + Flugnummern, Routen, Passagiere |
| **AeroDataBox** | RapidAPI-Key (Free Tier ~400 Units/Monat – Intervall beachten) |
| **Dashboard** | Custom Card `flight-inbox-card` mit Fortschrittsbalken und Verspätung in Rot |

**Installation:** Ordner nach `<HA config>/custom_components/flight_inbox` kopieren **oder** per Git-Symlink auf dem Server (siehe [docs/GIT-UND-DEPLOYMENT.md](docs/GIT-UND-DEPLOYMENT.md) – inkl. `flight_inbox` in `scripts/ha-deploy-symlinks.sh`). Danach HA neu starten, Integration **Flight Inbox** hinzufügen.

**Kein `pip install` auf dem Host nötig** (und unter Debian/PEP 668 oft nicht erlaubt). Die Integration nutzt nur Python-Standardbibliothek plus das mit Home Assistant mitgelieferte `aiohttp`.

**Lovelace-Ressource** (Einstellungen → Dashboards → Ressourcen):

```yaml
url: /flight_inbox/flight-inbox-card.js
type: module
```

**Karte:**

```yaml
type: custom:flight-inbox-card
entity: sensor.<dein_geraet>_nachste_fluge
max_flights: 3
```

**Services:** `flight_inbox.scan_mailbox`, `flight_inbox.refresh_flights`

---

## Denon AVR Extended (`denon_avr_extended`)

Custom Integration basierend auf dem Denon-Modul aus dem Smarthome-Projekt. Sie kombiniert:

- **HEOS** (TCP Port `1255`) – optional Status (z. B. Wiedergabestatus-Sensor); Wiedergabe/Lautstärke bitte über die bestehende Denon-/HEOS-Integration in HA
- **Denon HTTPS-AJAX-API** (Port `10443`) – Zonen, Eingänge, Subwoofer, Lautstärke-Limits
- **Denon HTTP-Steuerung** (Port `8080`/`80`) – Surround-Modi (`MS…` via `formiPhoneAppDirect.xml`)

## Installation

**Manuell:** Ordner `custom_components/denon_avr_extended` nach  
`<HA config>/custom_components/denon_avr_extended` kopieren.

**Per Git (empfohlen):** Siehe [docs/GIT-UND-DEPLOYMENT.md](docs/GIT-UND-DEPLOYMENT.md) – Symlink, Submodule oder HACS.

Danach:

1. Home Assistant neu starten.
2. **Einstellungen → Geräte & Dienste → Integration hinzufügen** → „Denon AVR Extended“.
3. IP-Adresse des Receivers eingeben (optional Name und HEOS-`pid`).

## Entitäten

| Plattform | Funktion |
|-----------|----------|
| `switch` | Zonen ein/aus, Subwoofer aktiv |
| `select` | Eingang; Surround Film / Musik / Spiel / Direkt |
| `number` | Lautstärke-Maximum, Einschalt-Lautstärke, Subwoofer-Pegel |
| `sensor` | Wiedergabestatus, aktive Quelle, Subwoofer-Pegel (Anzeige) |

## Voraussetzungen

- Netzwerkzugriff auf den AVR (HEOS + HTTPS API aktiviert, wie bei der Smarthome-App).
- Selbstsigniertes Zertifikat auf Port 10443 wird akzeptiert (`verify_ssl=false`).

## Entwicklung

Quellcode liegt unter `custom_components/denon_avr_extended/`. Die HTTP-Pfade entsprechen `HeosDeviceController.sendDenonGet` im Smarthome-Backend.