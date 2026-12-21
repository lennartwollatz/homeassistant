# Custom Components per Git pflegen und auf Home Assistant deployen

Dieses Repository ist als **Monorepo für Integrationen** gedacht:

```text
homeassistant/
  custom_components/
    denon_avr_extended/    ← eine Integration pro Unterordner
    weitere_integration/   ← später ergänzbar
```

Home Assistant erwartet Integrationen unter:

```text
/config/custom_components/<domain>/
```

(`/config` ist bei HA OS, Container und Supervised der Konfigurationsordner.)

---

## Empfohlene Varianten

### Variante A – Symlink (am schicksten für Entwicklung)

Einmal auf dem HA-Host (SSH-Terminal, z. B. „Terminal & SSH“ Add-on):

```bash
mkdir -p /config/git
cd /config/git
git clone <DEIN-REPO-URL> homeassistant

ln -sfn /config/git/homeassistant/custom_components/denon_avr_extended \
  /config/custom_components/denon_avr_extended
```

**Update nach `git push` auf dem PC:**

```bash
cd /config/git/homeassistant
git pull
# Home Assistant neu starten (oder Integration neu laden)
```

Vorteil: kein Kopieren, immer genau der Stand aus Git.

---

### Variante B – Git Submodule in deiner HA-Config

Wenn dein gesamtes `/config` bereits ein Git-Repository ist:

```bash
cd /config
git submodule add <DEIN-REPO-URL> git/homeassistant-integrations
```

Symlink wie in Variante A, oder ein kleines Update-Skript (siehe `scripts/sync-custom-components.sh`).

Submodule aktualisieren:

```bash
cd /config
git submodule update --remote git/homeassistant-integrations
```

---

### Variante C – HACS (Custom Repository)

1. Repository auf GitHub/GitLab/Origin **öffentlich** oder für HACS erreichbar machen.
2. In HACS: **Benutzerdefinierte Repositories** → URL hinzufügen, Kategorie **Integration**.
3. Integration „Denon AVR Extended“ installieren → HACS legt sie unter `custom_components/` ab und kann Updates ziehen.

Voraussetzung: `hacs.json` liegt bereits in `custom_components/denon_avr_extended/`.

Repository-Struktur muss so aussehen (Standard): Ordner `custom_components/<name>/` im Repo-Root.

---

### Variante D – Nur `git pull` direkt im Zielordner

Geeignet, wenn das Repo **nur eine Integration** enthält (andere Repo-Struktur).  
Für dieses Monorepo besser A oder C nutzen.

---

## Repository anlegen (lokal / Remote)

Auf dem Entwicklungs-PC:

```powershell
cd C:\Users\LennartWollatz\Documents\Entwicklung\homeassistant
git init -b main
git add .
git commit -m "Initial: Denon AVR Extended Integration"
git remote add origin <URL>
git push -u origin main
```

Remote kann z. B. GitHub, GitLab oder [Cursor Origin](https://origin.cursor.com) sein.

---

## Workflow im Alltag

1. Integration unter `custom_components/…` ändern.
2. `git commit` & `git push`.
3. Auf HA: `git pull` (Variante A/B) oder HACS-Update (Variante C).
4. Home Assistant **neu starten** (nach größeren Änderungen an `manifest.json` oder neuen Dateien).

---

## Hinweis zu privatem Git auf HA

Der HA-Host braucht Zugriff auf das Remote (HTTPS + Token oder SSH-Key).  
Bei privatem GitHub: Deploy Key oder Personal Access Token nur mit `repo`-Leserecht.