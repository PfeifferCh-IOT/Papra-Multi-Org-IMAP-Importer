# Papra Multi-Org IMAP Importer (v4.5)

Ein leichtgewichtiger, abhängigkeitsfreier Python-Dienst für Docker, der E-Mail-Anhänge aus beliebig vielen IMAP-Postfächern automatisch abruft, per REST-API in verschiedene **Papra**-Organisationen hochlädt und wichtige E-Mail-Metadaten (Absender, Empfänger, Betreff, Eingangsdatum) direkt als benutzerdefinierte Eigenschaft (*Custom Property*) am Dokument speichert.

---

## Funktionsumfang

* **Multi-Organisations- & Multi-Account-Fähigkeit:** Verwaltet beliebig viele E-Mail-Postfächer über eine zentrale `accounts.json` und ordnet jedes Postfach einer eigenen Papra-`org_id` zu.
* **Vorab-API-Prüfung & `BODY.PEEK[]`-Schutz gegen Datenverlust:** Vor jedem IMAP-Login prüft das Skript die Erreichbarkeit von Papra, den API-Key und die `org_id`. E-Mails werden per `(BODY.PEEK[])` abgerufen und erst dann als gelesen (`\Seen`) markiert, wenn alle Anhänge erfolgreich hochgeladen wurden – bei Fehlern bleibt die Mail ungelesen erhalten.
* **Individuelle Abrufintervalle:** Jedes Postfach kann über `interval_minutes` in einem eigenen Takt geprüft werden (z. B. 5 Minuten für Rechnungen, 60 Minuten für Archive).
* **Automatische E-Mail-Metadaten:** Legt bei Bedarf automatisch die Custom Property `E-Mail-Info` in der jeweiligen Papra-Organisation an und befüllt sie mit Eingangsdatum, Absender, Empfänger und Betreff.
* **Breite Formatunterstützung:** Importiert `.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.txt`, `.md`, `.doc`, `.docx`, `.xls`, `.xlsx` und `.csv` (inklusive `inline`-Anhängen).
* **Duale Webhook-Benachrichtigungen:**
  * `error_webhook_url`: Sendet strukturierte JSON-Fehleralarme mit Cooldown-Schutz (z. B. bei ungültigem API-Key, IMAP-Login-Fehlern oder Syntaxfehlern in der Konfiguration).
  * `success_webhook_url`: Meldet erfolgreich importierte Dokumente inkl. Absender, Betreff und Organisationsname (ideal für Home Assistant oder n8n).
* **Null externe Python-Abhängigkeiten:** Nutzt ausschließlich die Python-Standardbibliothek (`imaplib`, `email`, `urllib`, `json`).

---

## Verzeichnisstruktur

```text
papra-imap-fetcher/
├── docker-compose.yml       # Docker-Setup für Papra & Importer
├── config/
│   ├── fetch.py             # Hauptskript (v4.5)
│   ├── accounts.example.json # Vorlage für die Konfiguration
│   └── accounts.json        # Deine echte Konfiguration (nicht in Git!)
├── ha-webhook-alarm.yaml    # Home Assistant Automation für Fehleralarme
├── ha-webhook-info.yaml     # Home Assistant Automation für Dokumenteneingänge
├── .gitignore               # Schützt accounts.json vor versehentlichem Upload
└── README.md
```

---

## Schnellstart

### 1. Papra API-Key erstellen
1. Öffne deine Papra-Weboberfläche.
2. Navigiere zu **Einstellungen → API-Keys** und erstelle einen neuen API-Key.
3. Notiere dir den API-Key sowie die jeweilige **Organisations-ID (`org_id`)** aus der URL oder den Organisationseinstellungen.

### 2. Konfiguration anlegen
Kopiere `accounts.example.json` nach `accounts.json` und trage deine Daten ein:

```json
{
  "papra_url": "http://papra:1221",
  "papra_api_key": "DEIN_PAPRA_API_KEY",
  "default_interval_minutes": 15,
  "webhook_cooldown_minutes": 60,
  "error_webhook_url": "http://homeassistant.local:8123/api/webhook/papra_error",
  "success_webhook_url": "http://homeassistant.local:8123/api/webhook/papra_import",
  "accounts": [
    {
      "name": "Privat",
      "active": true,
      "org_id": "org_xxxxxxxxxxxx",
      "imap_host": "imap.example.de",
      "imap_user": "archiv@example.de",
      "imap_pass": "DEIN_IMAP_PASSWORT",
      "interval_minutes": 5
    }
  ]
}
```

### Parameter-Übersicht (`accounts.json`)

| Parameter | Pflicht | Beschreibung |
| :--- | :--- | :--- |
| `papra_url` | Ja | Interne URL zur Papra-Instanz (z. B. `http://papra:1221` oder lokale IP) |
| `papra_api_key` | Ja | Gültiger API-Key aus Papra |
| `default_interval_minutes` | Nein | Standard-Abrufintervall in Minuten, falls im Konto nicht gesetzt (Standard: `15`) |
| `webhook_cooldown_minutes` | Nein | Sperrzeit in Minuten zwischen identischen Fehler-Webhooks (Standard: `60`) |
| `error_webhook_url` | Nein | Webhook-URL für Fehlermeldungen (leer lassen zum Deaktivieren) |
| `success_webhook_url` | Nein | Webhook-URL für erfolgreiche Dokumenten-Imports (leer lassen zum Deaktivieren) |
| `accounts[].name` | Nein | Anzeigename für Logs und Webhook-Benachrichtigungen |
| `accounts[].active` | Nein | `true` oder `false` zum Aktivieren/Pausieren eines Postfachs |
| `accounts[].org_id` | Ja | Ziel-Organisations-ID in Papra |
| `accounts[].imap_host` | Ja | IMAP-Server-Adresse (Port `993` SSL wird verwendet) |
| `accounts[].imap_user` | Ja | Benutzername / E-Mail-Adresse des Postfachs |
| `accounts[].imap_pass` | Ja | Passwort oder App-spezifisches Passwort |
| `accounts[].interval_minutes` | Nein | Individuelles Prüfintervall für dieses Postfach in Minuten |

### 3. Container starten
```bash
docker compose up -d
```

Beim Start gibt der Container sofort seine aktive Version und die erlaubten Dateiendungen ins Protokoll aus:
```text
[Papra IMAP-Fetcher v4.5] Skript geladen (Erlaubte Endungen: .pdf, .png, .jpg, .jpeg, .webp, .txt, .md, .doc, .docx, .xls, .xlsx, .csv)
[Papra IMAP-Fetcher v4.5] Hintergrund-Dienst gestartet (Pruefzyklus: 60s)...
```

---

## Home Assistant Integration

Im Repository liegen zwei fertige Blueprint-/Automations-Vorlagen (`ha-webhook-alarm.yaml` und `ha-webhook-info.yaml`).

* **Fehler-Webhook (`event: "error"`):** Liefert `category` (`Syntax-Fehler`, `Authentifizierungs-Fehler`, `Mail-Fehler`, `API-Fehler`, `Netzwerk-Fehler`, `System-Fehler`), `account`, `message`, `version` und `text`.
* **Import-Webhook (`event: "import"`):** Liefert `org_id`, `org_name`, `document_count`, `documents` (Liste der Dateinamen), `sender`, `subject`, `version` und `text`.

---

## Sicherheit & Hinweise

* **Keine Zugangsdaten committen:** Stelle sicher, dass `accounts.json` in deiner `.gitignore` steht, bevor du Änderungen auf GitHub pushst.
* **Einzeldatei-Mounts in Docker:** Wenn du `fetch.py` direkt als einzelne Datei in den Container einbindest (`./config/fetch.py:/config/fetch.py`), führe nach Änderungen am Skript ein Neuladen des Containers durch (`docker compose up -d --force-recreate papra-imap-fetcher`), damit Docker die aktualisierte Datei übernimmt.
