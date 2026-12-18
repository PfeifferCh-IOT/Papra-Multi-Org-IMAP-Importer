import imaplib
import email
import json
import time
import re
import uuid
import mimetypes
import urllib.request
import urllib.error
import socket
from email.header import decode_header

VERSION = "4.5"
ALLOWED_EXT = ('.pdf', '.png', '.jpg', '.jpeg', '.webp', '.txt', '.md', '.doc', '.docx', '.xls', '.xlsx', '.csv')
PROPERTY_NAME = "E-Mail-Info"
DEFAULT_INTERVAL_MIN = 15
DEFAULT_COOLDOWN_MIN = 60

print(f"[Papra IMAP-Fetcher v{VERSION}] Skript geladen (Erlaubte Endungen: {', '.join(ALLOWED_EXT)})", flush=True)

last_checked = {}
last_alert_sent = {}
cached_error_webhook = ""
cached_cooldown_min = DEFAULT_COOLDOWN_MIN

def send_error_webhook(webhook_url, category, source_name, details):
    if not webhook_url or not str(webhook_url).strip():
        return
    url = str(webhook_url).strip()

    alert_key = f"{category}_{source_name}"
    now = time.time()
    if (now - last_alert_sent.get(alert_key, 0)) < (cached_cooldown_min * 60):
        return
    last_alert_sent[alert_key] = now

    text_msg = f"[Papra Importer] {category} ({source_name}): {details}"
    payload = json.dumps({
        "event": "error",
        "source": "papra-imap-fetcher",
        "version": VERSION,
        "category": category,
        "account": source_name,
        "message": details,
        "text": text_msg,
        "content": text_msg
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": f"Papra-IMAP-Fetcher/{VERSION}"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except Exception as we:
        print(f"[Fehler-Webhook] Konnte Alarm nicht senden: {we}", flush=True)

def send_success_webhook(webhook_url, org_id, org_name, doc_names, sender, subject):
    if not webhook_url or not str(webhook_url).strip():
        return
    url = str(webhook_url).strip()
    count = len(doc_names)
    text_msg = f"Neue E-Mail eingegangen: {count} Dokument(e) in #{org_id} ({org_name}) gespeichert."

    payload = json.dumps({
        "event": "import",
        "source": "papra-imap-fetcher",
        "version": VERSION,
        "org_id": org_id,
        "org_name": org_name,
        "document_count": count,
        "documents": doc_names,
        "sender": sender,
        "subject": subject,
        "text": text_msg,
        "content": text_msg
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": f"Papra-IMAP-Fetcher/{VERSION}"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except Exception as we:
        print(f"[Eingangs-Webhook] Konnte Benachrichtigung nicht senden: {we}", flush=True)

def load_config():
    global cached_error_webhook, cached_cooldown_min
    with open('/config/accounts.json', 'r', encoding='utf-8') as f:
        raw = f.read()

    match_url = re.search(r'"error_webhook_url"\s*:\s*"([^"]*)"', raw)
    if match_url:
        cached_error_webhook = match_url.group(1).strip()

    clean = re.sub(r'/\*.*?\*/', '', raw, flags=re.DOTALL)
    cfg = json.loads(clean)

    cached_error_webhook = str(cfg.get('error_webhook_url', '') or '').strip()
    cached_cooldown_min = cfg.get('webhook_cooldown_minutes', DEFAULT_COOLDOWN_MIN)
    return cfg

def decode_mime_words(s):
    if not s:
        return ""
    return "".join(
        word.decode(charset or 'utf-8', errors='replace') if isinstance(word, bytes) else word
        for word, charset in decode_header(s)
    )

def api_request(url, api_key, data=None, headers=None, method='POST'):
    req_headers = {'Authorization': f'Bearer {api_key}'}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode('utf-8')
        return json.loads(body) if body else {}

def verify_papra_connection(papra_url, api_key, org_id):
    api_request(
        f"{papra_url}/api/organizations/{org_id}/custom-properties",
        api_key,
        method='GET'
    )

def get_or_create_email_property(papra_url, api_key, org_id):
    res = api_request(
        f"{papra_url}/api/organizations/{org_id}/custom-properties",
        api_key,
        method='GET'
    )
    for prop in res.get('propertyDefinitions', []):
        if prop.get('name') == PROPERTY_NAME:
            return prop['id']

    created = api_request(
        f"{papra_url}/api/organizations/{org_id}/custom-properties",
        api_key,
        data=json.dumps({'name': PROPERTY_NAME, 'type': 'text'}).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    return created['propertyDefinition']['id']

def upload_with_metadata(papra_url, api_key, org_id, filename, file_bytes, meta_text):
    mime_type, _ = mimetypes.guess_type(filename)
    if not mime_type:
        mime_type = 'application/pdf' if filename.lower().endswith('.pdf') else 'application/octet-stream'

    boundary = uuid.uuid4().hex
    body = (
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f'Content-Type: {mime_type}\r\n\r\n'
    ).encode('utf-8') + file_bytes + f'\r\n--{boundary}--\r\n'.encode('utf-8')

    res = api_request(
        f"{papra_url}/api/organizations/{org_id}/documents",
        api_key,
        data=body,
        headers={'Content-Type': f'multipart/form-data; boundary={boundary}'},
        method='POST'
    )
    doc_id = res['document']['id']

    prop_id = get_or_create_email_property(papra_url, api_key, org_id)
    api_request(
        f"{papra_url}/api/organizations/{org_id}/documents/{doc_id}/custom-properties/{prop_id}",
        api_key,
        data=json.dumps({'value': meta_text}).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='PUT'
    )

def process_accounts():
    try:
        cfg = load_config()
    except json.JSONDecodeError as e:
        err = f"Ungueltiges JSON in accounts.json (Zeile {e.lineno}, Spalte {e.colno}): {e.msg}"
        print(f"[Syntax-Fehler] {err}", flush=True)
        send_error_webhook(cached_error_webhook, "Syntax-Fehler", "accounts.json", err)
        return
    except Exception as e:
        err = f"Konfiguration konnte nicht geladen werden: {e}"
        print(f"[Syntax-Fehler] {err}", flush=True)
        send_error_webhook(cached_error_webhook, "Syntax-Fehler", "accounts.json", err)
        return

    error_webhook = str(cfg.get('error_webhook_url', '') or '').strip()
    success_webhook = str(cfg.get('success_webhook_url', '') or '').strip()
    papra_url = cfg['papra_url'].rstrip('/')
    api_key = cfg['papra_api_key']
    global_default = cfg.get('default_interval_minutes', DEFAULT_INTERVAL_MIN)
    now = time.time()

    for acc in cfg.get('accounts', []):
        if not acc.get("active", True):
            continue

        acc_name = acc.get('name', acc.get('imap_user', 'Unbekannt'))
        org_id = acc['org_id']
        interval_min = acc.get("interval_minutes", global_default)
        acc_key = f"{org_id}_{acc['imap_user']}"
        last_run = last_checked.get(acc_key, 0)

        if (now - last_run) < (interval_min * 60):
            continue

        last_checked[acc_key] = now
        mail = None
        imap_connected = False

        try:
            verify_papra_connection(papra_url, api_key, org_id)

            mail = imaplib.IMAP4_SSL(acc['imap_host'], 993)
            mail.login(acc['imap_user'], acc['imap_pass'])
            imap_connected = True
            mail.select('INBOX')
            _, data = mail.search(None, 'UNSEEN')

            msg_ids = data[0].split() if data and data[0] else []
            for num in msg_ids:
                _, msg_data = mail.fetch(num, '(BODY.PEEK[])')
                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                sender = decode_mime_words(msg.get('From', 'Unbekannt'))
                recipient = decode_mime_words(msg.get('To', acc['imap_user']))
                subject = decode_mime_words(msg.get('Subject', '(Kein Betreff)'))
                date_str = msg.get('Date', 'Unbekannt')

                meta_text = f"Eingang: {date_str} | Von: {sender} | An: {recipient} | Betreff: {subject}"
                imported_docs = []

                for part in msg.walk():
                    if part.get_content_maintype() == 'multipart':
                        continue

                    raw_filename = part.get_filename() or part.get_param('name')
                    if raw_filename:
                        filename = decode_mime_words(raw_filename)
                        if filename.lower().endswith(ALLOWED_EXT):
                            upload_with_metadata(
                                papra_url, api_key, org_id,
                                filename, part.get_payload(decode=True), meta_text
                            )
                            imported_docs.append(filename)
                            print(f"[{acc_name}] Hochgeladen inkl. E-Mail-Info: {filename}", flush=True)
                        else:
                            print(f"[{acc_name}] Anhang ignoriert (Endung nicht erlaubt): {filename}", flush=True)

                mail.store(num, '+FLAGS', '\Seen')

                if imported_docs:
                    send_success_webhook(success_webhook, org_id, acc_name, imported_docs, sender, subject)
                else:
                    print(f"[{acc_name}] Mail von '{sender}' (Betreff: '{subject}') enthielt keine unterstützten Anhänge.", flush=True)

        except imaplib.IMAP4.error as e:
            err_str = str(e)
            if "AUTHENTICATIONFAILED" in err_str.upper() or "LOGIN" in err_str.upper():
                cat = "Authentifizierungs-Fehler"
                msg_out = f"IMAP-Login fehlgeschlagen (Benutzername/Passwort pruefen): {err_str}"
            else:
                cat = "Mail-Fehler"
                msg_out = f"IMAP-Protokollfehler: {err_str}"
            print(f"[{acc_name}] [{cat}] {msg_out}", flush=True)
            send_error_webhook(error_webhook, cat, acc_name, msg_out)

        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                cat = "Authentifizierungs-Fehler"
                msg_out = f"Papra API-Key ungueltig oder fehlende Berechtigung fuer Org #{org_id} (HTTP {e.code} bei {e.url})"
            elif e.code == 404:
                cat = "API-Fehler"
                msg_out = f"Papra Endpunkt oder Organisation #{org_id} nicht gefunden (HTTP 404 bei {e.url})"
            else:
                cat = "API-Fehler"
                msg_out = f"Papra API-Fehler (HTTP {e.code} {e.reason} bei {e.url})"
            print(f"[{acc_name}] [{cat}] {msg_out}", flush=True)
            send_error_webhook(error_webhook, cat, acc_name, msg_out)

        except urllib.error.URLError as e:
            cat = "API-Fehler"
            msg_out = f"Papra-Server unter {papra_url} nicht erreichbar: {e.reason}"
            print(f"[{acc_name}] [{cat}] {msg_out}", flush=True)
            send_error_webhook(error_webhook, cat, acc_name, msg_out)

        except (socket.error, OSError) as e:
            if not imap_connected:
                cat = "Mail-Fehler"
                msg_out = f"Mailserver nicht erreichbar ({acc.get('imap_host')}:993): {e}"
            else:
                cat = "Netzwerk-Fehler"
                msg_out = f"Netzwerkfehler waehrend Verarbeitung: {e}"
            print(f"[{acc_name}] [{cat}] {msg_out}", flush=True)
            send_error_webhook(error_webhook, cat, acc_name, msg_out)

        except Exception as e:
            cat = "System-Fehler"
            msg_out = f"Unerwarteter Fehler: {e}"
            print(f"[{acc_name}] [{cat}] {msg_out}", flush=True)
            send_error_webhook(error_webhook, cat, acc_name, msg_out)

        finally:
            if mail:
                try:
                    mail.logout()
                except Exception:
                    pass

if __name__ == '__main__':
    print(f"[Papra IMAP-Fetcher v{VERSION}] Hintergrund-Dienst gestartet (Pruefzyklus: 60s)...", flush=True)
    while True:
        process_accounts()
        time.sleep(60)
