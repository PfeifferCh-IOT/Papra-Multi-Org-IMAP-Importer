# Papra Multi-Org IMAP Importer (v4.1)

> Description:   
> Multi-organization IMAP importer for Papra: Fetches email attachments from multiple mailboxes at custom intervals, uploads them via REST API with email metadata (sender, subject, date) as custom properties, and sends separate webhook alerts for errors and successful imports (e.g. Home Assistant).   
> The project is written in German, but is largely self-explanatory (or can be translated using the browser's translation function if necessary).   

Ein schlanker, selbstgehosteter Python-Dienst für Docker, der beliebig viele IMAP-Postfächer (z. B. bei IONOS, Strato, All-Inkl oder Gmail) abruft, Anhänge automatisch in die jeweilige **Papra-Organisation** hochlädt und wichtige E-Mail-Metadaten (Eingangsdatum, Absender, Empfänger, Betreff) als durchsuchbares Custom Property (`E-Mail-Info`) hinterlegt.

Zusätzlich bietet das System eine **individuelle Intervallsteuerung pro Postfach** sowie **zwei strikt getrennte Webhook-Benachrichtigungslinien** (z. B. für Home Assistant, n8n, Slack oder Discord).

---

## Funktionsumfang

* **Multi-Mandantenfähig:** Beliebig viele E-Mail-Postfächer und Papra-Organisationen über eine einzige Konfigurationsdatei (`accounts.json`) verwalten.
* **Kein SRS- oder Whitelist-Problem:** Direkter Abruf per IMAP (Port 993 SSL) statt fehleranfälliger SMTP-Weiterleitungen.
* **Individuelle Abruf-Intervalle:** Lege pro Organisation fest, wie oft das Postfach geprüft werden soll (z. B. alle `5` oder `60` Minuten; Standard: `15` Minuten).
* **E-Mail-Metadaten im Dokument:** Speichert Eingangsdatum, Absender (`From`), Empfänger (`To`) und Betreff automatisch in der benutzerdefinierten Eigenschaft **`E-Mail-Info`**.
* **Saubere Dateierkennung:** Erkennt den echten MIME-Type (`application/pdf`, `image/png`, etc.) sowie Umlaute in Dateinamen, sodass PDFs und Bilder direkt in Papra als Vorschau funktionieren.
* **Zwei getrennte Webhook-Linien:**
  * **Fehler-Webhook (`error_webhook_url`):** Meldet Authentifizierungs-, Mail-, API- und JSON-Syntaxfehler inkl. Spam-Schutz-Cooldown.
  * **Erfolgs-Webhook (`success_webhook_url`):** Meldet neu importierte Dokumente inkl. `#org_id`, Organisationsname, Absender und Betreff.
* **Keine externen Python-Pakete nötig:** Läuft direkt auf dem offiziellen `python:3.12-slim` Docker-Image ohne `pip install`.

---

## Verzeichnisstruktur

```text
papra-imap-importer/
├── docker-compose.yml       # Docker-Definition für den Importer-Container
├── README.md                # Diese Dokumentation
├── ha-webhook-alarm.yaml    # Home Assistant Vorlage für Fehleralarme
├── ha-webhook-info.yaml     # Home Assistant Vorlage für Eingangsmeldungen
└── imap-fetcher/
    ├── fetch.py             # Hauptskript (v4.1)
    └── accounts.json        # Konfiguration (im Repo als accounts.example.json ablegen!)
```

> **Sicherheitshinweis für GitHub:** Lade niemals deine ausgefüllte `accounts.json` mit echten Passwörtern oder API-Keys hoch! Benenne die Vorlage für dein Repository in `accounts.example.json` um und füge `accounts.json` in deine `.gitignore` ein.

---

## Schritt 1: Papra API-Key erstellen

1. Öffne deine Papra-Instanz im Browser.
2. Navigiere zu **Einstellungen (Settings) -> API Keys** und erstelle einen neuen Schlüssel.
3. Vergib mindestens folgende Berechtigungen:
   * `documents:create` (Dokumente hochladen)
   * `documents:update` (Metadaten am Dokument speichern)
   * `custom-properties:read` (Prüfen, ob `E-Mail-Info` existiert)
   * `custom-properties:create` (Feld `E-Mail-Info` automatisch anlegen)
4. Notiere dir den API-Key (`ppapi_...`) sowie die **Organisations-IDs** (`org_...`) aus der Browser-Adressleiste deiner jeweiligen Organisationen.

---

## Schritt 2: `accounts.json` konfigurieren

Kopiere die Beispieldatei nach `imap-fetcher/accounts.json` und trage deine Daten ein:

```json
{
  "papra_url": "http://192.168.178.60:1221",
  "papra_api_key": "ppapi_DEIN_GEHEIMER_API_KEY",
  "default_interval_minutes": 15,
  "error_webhook_url": "http://192.168.178.50:8123/api/webhook/papra-importer-alarm",
  "success_webhook_url": "http://192.168.178.50:8123/api/webhook/papra-importer-info",
  "webhook_cooldown_minutes": 60,
  "accounts": [
    {
      "active": true,
      "interval_minutes": 5,
      "name": "Organisation 1 (Wichtig)",
      "org_id": "org_xxxxxxxxx1",
      "imap_host": "imap.ionos.de",
      "imap_user": "archiv-org1@example.de",
      "imap_pass": "PASSWORT_1"
    },
    {
      "active": true,
      "name": "Organisation 2 (Standard 15 Min)",
      "org_id": "org_xxxxxxxxx2",
      "imap_host": "imap.ionos.de",
      "imap_user": "archiv-org2@example.de",
      "imap_pass": "PASSWORT_2"
    },
    {
      "active": false,
      "interval_minutes": 60,
      "name": "Organisation 3 (Pausiert)",
      "org_id": "org_xxxxxxxxx3",
      "imap_host": "imap.ionos.de",
      "imap_user": "archiv-org3@example.de",
      "imap_pass": "PASSWORT_3"
    }
  ]
}
```

### Parameter-Übersicht

| Parameter | Beschreibung |
| :--- | :--- |
| `papra_url` | Lokale IP-Adresse & Port deiner Papra-Instanz (z. B. `http://192.168.178.60:1221`). |
| `papra_api_key` | Dein erstellter Papra API-Schlüssel. |
| `default_interval_minutes` | Standard-Abrufintervall in Minuten, falls beim Konto nichts angegeben ist (Default: `15`). |
| `error_webhook_url` | Webhook-URL für Fehleralarme. Leer lassen (`""`), um zu deaktivieren. |
| `success_webhook_url` | Webhook-URL für Dokumenteneingänge. Leer lassen (`""`), um zu deaktivieren. |
| `webhook_cooldown_minutes` | Sperrzeit in Minuten für identische Fehleralarme (Spam-Schutz, Default: `60`). |
| `active` | `true` = aktiv, `false` = Postfach wird übersprungen. |
| `interval_minutes` | Optionales individuelles Abrufintervall für dieses Postfach in Minuten. |

> **Praxis-Tipp:** Verwende für `papra_url` und die Webhook-URLs am besten direkte **IP-Adressen** statt Hostnamen (wie `NAS` oder `homeassistant`), da Docker-Container interne Hostnamen je nach Netzwerk-Setup oft nicht auflösen können.

---

## Schritt 3: Docker-Container starten

Füge den Dienst in deine bestehende `docker-compose.yml` ein (oder starte ihn als eigenen Stack):

```yaml
services:
  papra-imap-fetcher:
    image: python:3.12-slim
    container_name: papra-imap-fetcher
    restart: unless-stopped
    command: python -u /config/fetch.py
    volumes:
      - ./imap-fetcher:/config:ro
```

Container starten:
```bash
docker compose up -d papra-imap-fetcher
```

Logs prüfen:
```bash
docker logs -f papra-imap-fetcher
```

---

## Schritt 4: Home Assistant Integration (Optional)

Im Repository liegen zwei fertige YAML-Vorlagen für Home Assistant bei:
1. **`ha-webhook-alarm.yaml`:** Sendet eine Push-Benachrichtigung sowie eine dauerhafte Meldung in Home Assistant bei Login-, Mail-, API- oder JSON-Syntaxfehlern.
2. **`ha-webhook-info.yaml`:** Informiert über neu eingegangene Dokumente inklusive `#org_id`, Organisationsname, Anzahl, Absender und Betreff.

**Einrichtung in Home Assistant:**
1. Gehe zu **Einstellungen -> Automationen & Szenen -> Automation erstellen -> Neue Automation erstellen**.
2. Klicke oben rechts auf das Drei-Punkte-Menü -> **In YAML bearbeiten**.
3. Füge den Inhalt der jeweiligen `.yaml`-Datei ein, passe `notify.mobile_app_DEIN_HANDY` sowie die `webhook_id` an und speichere die Automation.
4. Falls Home Assistant und Docker in getrennten Subnetzen laufen, setze `local_only: false` im Webhook-Trigger.

---

## Alltag & Wartung

* **Neue Organisation hinzufügen:** Trage einen neuen Block in die `accounts.json` ein oder setze `"active": true`. Das Skript liest die Datei bei jedem Durchlauf frisch ein – **ein Neustart des Containers ist nicht nötig**.
* **Code-Änderungen an `fetch.py`:** Nach Anpassungen an der `fetch.py` muss der Container einmalig neu gestartet werden (`docker restart papra-imap-fetcher`).
* **Unterstützte Dateiformate:** `.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.txt`, `.md` (anpassbar in `ALLOWED_EXT` ganz oben in der `fetch.py`).
