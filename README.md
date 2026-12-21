# Denon AVR Extended – Home Assistant Integration

Custom Integration basierend auf dem Denon-Modul aus dem [Smarthome-Projekt](C:\Users\LennartWollatz\Documents\Entwicklung\smarthome). Sie kombiniert:

- **HEOS** (TCP Port `1255`) – optional Status (z. B. Wiedergabestatus-Sensor); Wiedergabe/Lautstärke bitte über die bestehende Denon-/HEOS-Integration in HA
- **Denon HTTPS-AJAX-API** (Port `10443`) – Zonen, Eingänge, Subwoofer, Lautstärke-Limits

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
| `select` | Aktiver Eingang (Hauptzone) |
| `number` | Lautstärke-Maximum, Einschalt-Lautstärke, Subwoofer-Pegel |
| `sensor` | Wiedergabestatus, aktive Quelle, Subwoofer-Pegel (Anzeige) |

## Voraussetzungen

- Netzwerkzugriff auf den AVR (HEOS + HTTPS API aktiviert, wie bei der Smarthome-App).
- Selbstsigniertes Zertifikat auf Port 10443 wird akzeptiert (`verify_ssl=false`).

## Entwicklung

Quellcode liegt unter `custom_components/denon_avr_extended/`. Die HTTP-Pfade entsprechen `HeosDeviceController.sendDenonGet` im Smarthome-Backend.