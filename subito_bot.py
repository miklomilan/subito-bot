"""
Monitoraggio affari Apple su Subito.it -> canali Telegram.
Versione per GitHub Actions: esegue UN giro di controllo e termina.
GitHub lo riavvia ogni 10 minuti (vedi .github/workflows/subito.yml).

Token e ID dei canali NON sono nel codice: arrivano dai "Secrets" del repository.
Gli annunci già visti sono salvati in seen_ids.json, così non arrivano doppioni.
"""

import os
import re
import json
import time
from curl_cffi import requests
from bs4 import BeautifulSoup

# --- 1. CONFIGURAZIONE TELEGRAM (dai Secrets di GitHub) ---
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()

CHANNELS = {
    "IPHONE":  os.environ.get("CHANNEL_IPHONE", "").strip(),   # Canale: Affari iPhone
    "MACBOOK": os.environ.get("CHANNEL_MACBOOK", "").strip(),  # Canale: Affari MacBook
    "IMAC":    os.environ.get("CHANNEL_IMAC", "").strip(),     # Canale: Affari iMac
    "IPAD":    os.environ.get("CHANNEL_IPAD", "").strip(),     # Canale: Affari iPad
}

SEEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seen_ids.json")
MAX_SEEN = 5000  # quanti ID ricordare (i più vecchi vengono scartati)

# --- 2. SOGLIE IPHONE (Dal 12 mini in su) ---
IPHONE_MODELS = {
    # Serie 12
    "iPhone 12 mini":    {"min_price": 30, "max_price": 120},
    "iPhone 12":         {"min_price": 30, "max_price": 130},
    "iPhone 12 Pro":     {"min_price": 30, "max_price": 140},
    "iPhone 12 Pro Max": {"min_price": 30, "max_price": 150},

    # Serie 13
    "iPhone 13 mini":    {"min_price": 40, "max_price": 130},
    "iPhone 13":         {"min_price": 50, "max_price": 140},
    "iPhone 13 Pro":     {"min_price": 50, "max_price": 150},
    "iPhone 13 Pro Max": {"min_price": 50, "max_price": 160},

    # Serie 14
    "iPhone 14":         {"min_price": 50, "max_price": 160},
    "iPhone 14 Plus":    {"min_price": 60, "max_price": 180},
    "iPhone 14 Pro":     {"min_price": 50, "max_price": 200},
    "iPhone 14 Pro Max": {"min_price": 50, "max_price": 220},

    # Serie 15
    "iPhone 15":         {"min_price": 50, "max_price": 240},
    "iPhone 15 Plus":    {"min_price": 50, "max_price": 260},
    "iPhone 15 Pro":     {"min_price": 50, "max_price": 280},
    "iPhone 15 Pro Max": {"min_price": 50, "max_price": 300},

    # Serie 16
    "iPhone 16":         {"min_price": 50, "max_price": 320},
    "iPhone 16 Plus":    {"min_price": 50, "max_price": 340},
    "iPhone 16 Pro":     {"min_price": 50, "max_price": 360},
    "iPhone 16 Pro Max": {"min_price": 50, "max_price": 380},
}

# --- 3. SOGLIE MACBOOK (Dal 2015 ad oggi: Intel e Apple Silicon) ---
MACBOOK_MODELS = {
    # Modelli Apple Silicon
    "MacBook Air M1":                     {"min_price": 60,  "max_price": 280, "regex": r"\b(?:macbook\s+)?air\s+m1\b|\bm1\s+air\b|\bmacbook\s+m1\b"},
    "MacBook Air M2":                     {"min_price": 80,  "max_price": 350, "regex": r"\b(?:macbook\s+)?air\s+m2\b|\bm2\s+air\b"},
    "MacBook Air M3/M4":                  {"min_price": 100, "max_price": 450, "regex": r"\b(?:macbook\s+)?air\s+m[34]\b|\bm[34]\s+air\b"},
    "MacBook Pro M1 (13/14/16)":          {"min_price": 80,  "max_price": 340, "regex": r"\b(?:macbook\s+)?pro\s+(?:13|14|16)?\s*m1\b|\bm1\s+pro\b"},
    "MacBook Pro M2 (13/14/16)":          {"min_price": 100, "max_price": 420, "regex": r"\b(?:macbook\s+)?pro\s+(?:13|14|16)?\s*m2\b|\bm2\s+pro\b"},
    "MacBook Pro M3/M4":                  {"min_price": 130, "max_price": 550, "regex": r"\b(?:macbook\s+)?pro\s+(?:14|16)?\s*m[34]\b|\bm[34]\s+pro\b"},

    # Modelli Intel (2015 - 2020)
    "MacBook 12 Retina (2015-2017)":      {"min_price": 40,  "max_price": 140, "regex": r"\bmacbook\s+12\b|\bmacbook\s+retina\s+12\b"},
    "MacBook Air (2015-2017)":            {"min_price": 40,  "max_price": 130, "regex": r"\bair\b.*\b(2015|2016|2017)\b|\b(2015|2016|2017)\b.*\bair\b"},
    "MacBook Air Retina (2018-2020 Intel)":{"min_price": 50, "max_price": 180, "regex": r"\bair\b.*\b(2018|2019|2020)\b|\b(2018|2019|2020)\b.*\bair\b"},
    "MacBook Pro 13 (2015)":              {"min_price": 40,  "max_price": 140, "regex": r"\bpro\s+13\b.*\b2015\b|\b2015\b.*\bpro\s+13\b"},
    "MacBook Pro 15 (2015)":              {"min_price": 50,  "max_price": 160, "regex": r"\bpro\s+15\b.*\b2015\b|\b2015\b.*\bpro\s+15\b"},
    "MacBook Pro 13 (2016-2020 Intel)":   {"min_price": 50,  "max_price": 200, "regex": r"\bpro\s+13\b.*\b(2016|2017|2018|2019|2020)\b|\b(2016|2017|2018|2019|2020)\b.*\bpro\s+13\b"},
    "MacBook Pro 15 (2016-2019)":         {"min_price": 60,  "max_price": 230, "regex": r"\bpro\s+15\b.*\b(2016|2017|2018|2019)\b|\b(2016|2017|2018|2019)\b.*\bpro\s+15\b"},
    "MacBook Pro 16 Intel (2019)":        {"min_price": 80,  "max_price": 280, "regex": r"\bpro\s+16\b.*\b2019\b|\b2019\b.*\bpro\s+16\b"},
}

# --- 4. SOGLIE IMAC (Dal 2015 ad oggi) ---
IMAC_MODELS = {
    # iMac Apple Silicon
    "iMac 24 M1":             {"min_price": 70,  "max_price": 320, "regex": r"\bimac\s+(?:24[\"”]?\s+)?m1\b|\bimac\s+24\b"},
    "iMac 24 M3/M4":          {"min_price": 100, "max_price": 450, "regex": r"\bimac\s+(?:24[\"”]?\s+)?m[34]\b"},

    # iMac Intel (2015 - 2020)
    "iMac 21.5 (2015-2019)":  {"min_price": 40,  "max_price": 150, "regex": r"\bimac\b.*\b21\.?5\b.*\b(2015|2017|2019)\b|\b(2015|2017|2019)\b.*\bimac\b.*\b21\.?5\b"},
    "iMac 27 5K (2015-2020)": {"min_price": 60,  "max_price": 220, "regex": r"\bimac\b.*\b27\b.*\b(2015|2017|2019|2020)\b|\b(2015|2017|2019|2020)\b.*\bimac\b.*\b27\b"},
    "iMac Pro (2017)":        {"min_price": 90,  "max_price": 300, "regex": r"\bimac\s+pro\b"},
}

# --- 5. SOGLIE IPAD (Dal 2019 ad oggi) ---
IPAD_MODELS = {
    # iPad Base
    "iPad 7a gen (2019)":     {"min_price": 30,  "max_price": 100, "regex": r"\bipad\s+(?:7|7a|7th)(?:\s*(?:gen|generazione))?\b|\bipad\s+10\.2\b.*\b2019\b"},
    "iPad 8a gen (2020)":     {"min_price": 40,  "max_price": 120, "regex": r"\bipad\s+(?:8|8a|8th)(?:\s*(?:gen|generazione))?\b"},
    "iPad 9a gen (2021)":     {"min_price": 40,  "max_price": 130, "regex": r"\bipad\s+(?:9|9a|9th)(?:\s*(?:gen|generazione))?\b"},
    "iPad 10a gen (2022)":    {"min_price": 50,  "max_price": 160, "regex": r"\bipad\s+(?:10|10a|10th)(?:\s*(?:gen|generazione))?\b"},

    # iPad Air
    "iPad Air 3 (2019)":      {"min_price": 40,  "max_price": 120, "regex": r"\bipad\s+air\s+(?:3|3a|3th)(?:\s*(?:gen|generazione))?\b|\bipad\s+air\s+2019\b"},
    "iPad Air 4 (2020)":      {"min_price": 50,  "max_price": 160, "regex": r"\bipad\s+air\s+(?:4|4a|4th)(?:\s*(?:gen|generazione))?\b"},
    "iPad Air 5 (M1)":        {"min_price": 60,  "max_price": 200, "regex": r"\bipad\s+air\s+(?:5|5a|5th|m1)(?:\s*(?:gen|generazione))?\b"},
    "iPad Air M2 (2024)":     {"min_price": 80,  "max_price": 260, "regex": r"\bipad\s+air\s+m2\b"},

    # iPad mini
    "iPad mini 5 (2019)":     {"min_price": 40,  "max_price": 120, "regex": r"\bipad\s+mini\s+(?:5|5a|5th)(?:\s*(?:gen|generazione))?\b"},
    "iPad mini 6 (2021)":     {"min_price": 50,  "max_price": 180, "regex": r"\bipad\s+mini\s+(?:6|6a|6th)(?:\s*(?:gen|generazione))?\b"},
    "iPad mini 7 (A17 Pro)":  {"min_price": 70,  "max_price": 240, "regex": r"\bipad\s+mini\s+(?:7|7a|7th|a17)(?:\s*(?:gen|generazione))?\b"},

    # iPad Pro
    "iPad Pro 11":            {"min_price": 60,  "max_price": 250, "regex": r"\bipad\s+pro\s+11\b|\bipad\s+pro\s+m[1-4]\b"},
    "iPad Pro 12.9/13":       {"min_price": 80,  "max_price": 300, "regex": r"\bipad\s+pro\s+(?:12\.?9|13)\b"},
}

SEARCH_TARGETS = [
    {"name": "IPHONE",  "url": "https://www.subito.it/annunci-italia/vendita/usato/?q=iphone&order=datedesc",  "models": IPHONE_MODELS,  "is_iphone": True},
    {"name": "MACBOOK", "url": "https://www.subito.it/annunci-italia/vendita/usato/?q=macbook&order=datedesc", "models": MACBOOK_MODELS, "is_iphone": False},
    {"name": "IMAC",    "url": "https://www.subito.it/annunci-italia/vendita/usato/?q=imac&order=datedesc",    "models": IMAC_MODELS,    "is_iphone": False},
    {"name": "IPAD",    "url": "https://www.subito.it/annunci-italia/vendita/usato/?q=ipad&order=datedesc",    "models": IPAD_MODELS,    "is_iphone": False},
]

EXCLUDE_KEYWORDS = [
    "cover", "custodia", "vetro temperato", "pellicola", "scatola", "box",
    "solo scatola", "cavo", "alimentatore", "caricatore", "scocca", "case",
]

# --- BLOCCATI ICLOUD ---
# Segnalati con l'etichetta ⚠️ ICLOUD (utili come ricambi). Prezzo minimo come
# per gli annunci da riparare. Attenzione: possono essere dispositivi rubati.
ICLOUD_KEYWORDS = [
    "bloccato icloud", "blocco icloud", "icloud bloccato", "bloccato su icloud",
    "bloccato da icloud", "con icloud", "icloud attivo", "icloud lock", "icloud locked",
    "activation lock", "blocco attivazione", "account bloccato", "bloccato account",
    "id apple bloccato", "bloccato id apple", "bloccato apple id", "apple id bloccato",
]

# --- 6. ANNUNCI DA RIPARARE / PER RICAMBI ---
# Se il titolo contiene una di queste parole, l'annuncio viene segnalato come
# "DA RIPARARE / RICAMBI" e il prezzo minimo scende a REPAIR_MIN_PRICE
# (i pezzi rotti costano poco). Il prezzo massimo resta quello del modello.
REPAIR_KEYWORDS = [
    "rotto", "rotta", "rotti", "guasto", "guasta", "danneggiato", "danneggiata",
    "difettoso", "difettosa", "non funzionante", "non funziona", "non va",
    "non si accende", "non accende", "da riparare", "per riparare", "da sistemare",
    "per ricambi", "ricambi", "ricambio", "per pezzi", "pezzi di ricambio",
    "schermo rotto", "display rotto", "vetro rotto", "schermo spaccato", "crepato",
    "lcd rotto", "touch non funziona", "face id non", "faceid non", "no face id",
    "batteria da cambiare", "batteria esausta", "scheda madre", "bagnato",
    "caduto in acqua", "da revisionare", "leggere descrizione", "leggi descrizione",
]
REPAIR_MIN_PRICE = 10


# ---------------------------------------------------------------------------
# Memoria degli annunci già visti (file seen_ids.json salvato nel repository)
# ---------------------------------------------------------------------------
def load_seen():
    """Restituisce (lista_ordinata, set) degli ID già visti. Lista vuota = primo avvio."""
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            ids = [str(x) for x in data]
            return ids, set(ids)
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return [], set()


def save_seen(seen_list):
    trimmed = seen_list[-MAX_SEEN:]
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=0)


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------
def send_telegram(text, target_chat_id):
    if not BOT_TOKEN or not target_chat_id:
        print("   [Telegram] Token o ID canale mancante: controlla i Secrets su GitHub.")
        return False
    api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": target_chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        r = requests.post(api_url, json=payload, timeout=10)
        if r.status_code == 200:
            print(f"   [Telegram -> {target_chat_id}] Messaggio inviato!")
            return True
        print(f"   [Telegram Errore {r.status_code} su {target_chat_id}]: {r.text}")
    except Exception as e:
        print(f"   [Telegram Errore Rete]: {e}")
    return False


def html_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# ---------------------------------------------------------------------------
# Analisi annunci (stessa logica dello script originale)
# ---------------------------------------------------------------------------
def parse_price_value(price_str):
    if not price_str or "non" in price_str.lower():
        return None
    clean = re.sub(r"[^\d,\.]", "", price_str)
    if not clean:
        return None
    if "." in clean and "," in clean:
        clean = clean.replace(".", "").replace(",", ".")
    elif "." in clean:
        parts = clean.split(".")
        if len(parts[-1]) == 3:
            clean = clean.replace(".", "")
    elif "," in clean:
        clean = clean.replace(",", ".")
    try:
        return float(clean)
    except ValueError:
        return None


def match_iphone_model(title):
    title_clean = title.lower()
    sorted_models = sorted(IPHONE_MODELS.keys(), key=lambda m: len(m), reverse=True)
    for model in sorted_models:
        clean_name = model.lower().replace("iphone", "").strip()
        parts = clean_name.split()
        if len(parts) == 1 and parts[0].isdigit():
            pattern = r"\b(?:iphone|ip)\s*" + parts[0] + r"\b"
        else:
            pattern = r"\b(?:iphone\s*|apple\s*)?" + r"\s*".join(re.escape(p) for p in parts) + r"\b"
        if re.search(pattern, title_clean):
            return model
    return None


def match_generic_model(title, models_dict):
    title_clean = title.lower()
    for model_name, cfg in models_dict.items():
        if "regex" in cfg and re.search(cfg["regex"], title_clean):
            return model_name
    return None


def is_private_seller(it, card_elem=None):
    adv = it.get("advertiser")
    if isinstance(adv, dict):
        adv_type = str(adv.get("type", "")).lower()
        if any(b in adv_type for b in ["business", "company", "shop", "azienda", "dealer", "pro"]):
            return False
        if adv.get("is_business") or adv.get("is_shop") or adv.get("company"):
            return False
        if adv_type in ["private", "privato"]:
            return True

    for f in it.get("features", []):
        if isinstance(f, dict):
            f_uri = str(f.get("uri", "") or f.get("key", "")).lower()
            if "advertiser" in f_uri or "seller" in f_uri or "owner" in f_uri:
                vals = f.get("values", [])
                if vals and isinstance(vals, list) and isinstance(vals[0], dict):
                    val_str = str(vals[0].get("key", "") or vals[0].get("value", "")).lower()
                    if any(b in val_str for b in ["business", "company", "shop", "azienda"]):
                        return False
                    if any(p in val_str for p in ["private", "privato"]):
                        return True

    if card_elem:
        for tag in card_elem.find_all(["span", "div", "p"]):
            txt = tag.get_text(strip=True).lower()
            if txt in ["azienda", "shop", "pro", "rivenditore"]:
                return False

    return True


TEXT_KEYS = {"body", "description", "descrizione", "subject", "title", "text", "body_text"}


def find_price_deep(obj):
    """Prezzo dell'annuncio. Prima cerca il campo strutturato del prezzo (features /price),
    e NON legge mai titolo o descrizione: lì possono esserci altri importi
    (es. "cover pagata 80€") che non sono il prezzo di vendita."""
    # 1. Campo strutturato di Subito: features -> uri "/price"
    feats = obj.get("features") if isinstance(obj, dict) else None
    if isinstance(feats, dict):
        feats = list(feats.values())
    if isinstance(feats, list):
        for f in feats:
            if not isinstance(f, dict):
                continue
            tag = " ".join(str(f.get(k, "")) for k in ("uri", "key", "label")).lower()
            if "price" in tag or "prezzo" in tag:
                vals = f.get("values") or []
                if vals and isinstance(vals[0], dict):
                    for vk in ("key", "value"):
                        raw = str(vals[0].get(vk, ""))
                        m = re.search(r"\d[\d\.,]*", raw)
                        if m:
                            return f"{m.group(0)} €"

    # 2. Ricerca generica, saltando i testi liberi
    candidates = []

    def walk(curr, path=""):
        if isinstance(curr, dict):
            curr = {k: v for k, v in curr.items()
                    if str(k).lower() not in TEXT_KEYS
                    and not (isinstance(v, str) and len(v) > 40)}
        if isinstance(curr, dict):
            is_price_block = False
            for k, v in curr.items():
                if isinstance(v, str) and any(p in v.lower() for p in ["/price", "prezzo"]):
                    is_price_block = True
                    break

            if is_price_block:
                for k, v in curr.items():
                    if isinstance(v, (int, float)) and 5 <= v <= 50000:
                        candidates.append((0, f"{int(v)} €"))
                    elif isinstance(v, str) and any(c.isdigit() for c in v):
                        m = re.search(r"(\d+[\.,]?\d*\s*€|€\s*\d+[\.,]?\d*|\b\d{2,5}\b)", v)
                        if m:
                            val = m.group(0).strip()
                            candidates.append((0, val if "€" in val else f"{val} €"))

            for k, v in curr.items():
                k_low = str(k).lower()
                if isinstance(v, str) and ("€" in v or "euro" in v.lower()):
                    m = re.search(r"(\d+[\.,]?\d*\s*€|€\s*\d+[\.,]?\d*)", v)
                    if m:
                        candidates.append((1, m.group(0).strip()))
                elif any(p in k_low for p in ["price", "prezzo", "cost", "importo"]):
                    if isinstance(v, dict):
                        for sub in v.values():
                            if isinstance(sub, (int, float)) and 5 <= sub <= 50000:
                                candidates.append((0, f"{int(sub)} €"))
                                break
                    if isinstance(v, (int, float)) and 5 <= v <= 50000:
                        candidates.append((2, f"{int(v)} €"))
                    elif isinstance(v, str) and any(c.isdigit() for c in v):
                        m = re.search(r"(\d+[\.,]?\d*\s*€|€\s*\d+[\.,]?\d*|\b\d{2,5}\b)", v)
                        if m:
                            val = m.group(0).strip()
                            candidates.append((2, val if "€" in val else f"{val} €"))

                walk(v, path + "." + str(k))

        elif isinstance(curr, list):
            for i, elem in enumerate(curr):
                walk(elem, f"{path}[{i}]")

    walk(obj)
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]
    return "Prezzo non specificato"


def get_ads_from_url(url):
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8",
        "Referer": "https://www.google.it/",
    }
    try:
        response = requests.get(url, headers=headers, impersonate="chrome124", timeout=20)
        if response.status_code != 200:
            print(f"   [ATTENZIONE] Subito ha risposto {response.status_code} per {url}")
            return []

        soup = BeautifulSoup(response.text, "html.parser")

        html_cards = {}
        html_prices = {}
        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = re.search(r"-(\d+)\.htm", href)
            if m:
                ad_id = m.group(1)
                container = a.find_parent("div") or a
                html_cards[ad_id] = container
                match_p = re.search(r"(\d+[\.,]?\d*\s*€|€\s*\d+[\.,]?\d*)", container.get_text(" "))
                if match_p:
                    html_prices[ad_id] = match_p.group(0).strip()

        extracted_ads = []

        next_data_script = soup.find("script", id="__NEXT_DATA__")
        if next_data_script and next_data_script.string:
            try:
                json_data = json.loads(next_data_script.string)
                items = []

                def walk_json(obj):
                    if isinstance(obj, dict):
                        if "subject" in obj and ("urls" in obj or "item_key" in obj or "urn" in obj):
                            items.append(obj)
                            return
                        for v in obj.values():
                            walk_json(v)
                    elif isinstance(obj, list):
                        for elem in obj:
                            walk_json(elem)

                walk_json(json_data)

                for it in items:
                    if not isinstance(it, dict):
                        continue
                    title = it.get("subject", "Senza titolo")
                    url_ad = ""
                    if isinstance(it.get("urls"), dict):
                        url_ad = it.get("urls", {}).get("default", "")
                    elif isinstance(it.get("url"), str):
                        url_ad = it.get("url")

                    ad_id = str(it.get("item_key") or it.get("urn") or it.get("id") or "")
                    if not ad_id and url_ad:
                        m = re.search(r"-(\d+)\.htm", url_ad)
                        if m:
                            ad_id = m.group(1)

                    price = find_price_deep(it)
                    if price == "Prezzo non specificato" and ad_id in html_prices:
                        price = html_prices[ad_id]

                    is_priv = is_private_seller(it, html_cards.get(ad_id))

                    if ad_id and url_ad:
                        extracted_ads.append({
                            "id": ad_id,
                            "title": title,
                            "price": price,
                            "url": url_ad,
                            "is_private": is_priv,
                        })
            except Exception as e:
                print(f"   [Avviso] Lettura dati interni pagina fallita: {e}")

        if not extracted_ads:
            for ad_id, card in html_cards.items():
                title_elem = card.find(["h2", "h3", "h6"])
                title = title_elem.get_text(strip=True) if title_elem else ""
                a_tag = card.find("a", href=True)
                full_link = a_tag["href"] if a_tag else ""
                if full_link.startswith("/"):
                    full_link = "https://www.subito.it" + full_link
                price = html_prices.get(ad_id, "Prezzo non indicato")
                is_priv = is_private_seller({}, card)
                if len(title) > 3 and full_link:
                    extracted_ads.append({
                        "id": ad_id,
                        "title": title,
                        "price": price,
                        "url": full_link,
                        "is_private": is_priv,
                    })

        return extracted_ads
    except Exception as e:
        print(f"Errore download pagina: {e}")
        return []


def check_target(target, seen_list, seen_set, silent):
    """Controlla una categoria. Se silent=True (primo avvio) registra gli annunci senza notificare."""
    name = target["name"]
    models_dict = target["models"]
    is_iphone = target["is_iphone"]
    target_channel_id = CHANNELS.get(name)

    ads = get_ads_from_url(target["url"])
    print(f"[{name}] Letti {len(ads)} annunci.")
    sent = 0

    for ad in ads:
        ad_id = ad["id"]
        if ad_id in seen_set:
            continue
        seen_set.add(ad_id)
        seen_list.append(ad_id)
        if silent:
            continue

        # 1. Filtro rivenditori
        if not ad.get("is_private", True):
            continue

        title = ad["title"]
        title_lower = title.lower()

        # 2. Controllo parole escluse
        if any(bad in title_lower for bad in EXCLUDE_KEYWORDS):
            continue

        price_num = parse_price_value(ad["price"])
        if price_num is None:
            continue

        # 3. Riconoscimento modello ammesso
        matched_model = match_iphone_model(title) if is_iphone else match_generic_model(title, models_dict)
        if not matched_model:
            continue

        # 4. Controllo convenienza (gli annunci da riparare hanno un minimo più basso)
        limits = models_dict[matched_model]
        is_icloud = any(k in title_lower for k in ICLOUD_KEYWORDS)
        is_repair = is_icloud or any(k in title_lower for k in REPAIR_KEYWORDS)
        min_price = REPAIR_MIN_PRICE if is_repair else limits["min_price"]
        if min_price <= price_num <= limits["max_price"]:
            model_up = html_escape(matched_model.upper())
            if is_icloud:
                header = (f"⚠️ <b>ICLOUD BLOCCATO / RICAMBI - {model_up}</b>\n"
                          f"<i>Verifica la provenienza: chiedi scontrino o fattura.</i>")
            elif is_repair:
                header = f"🔧 <b>DA RIPARARE / RICAMBI - {model_up}</b>"
            else:
                header = f"🔥 <b>AFFARE PRIVATO - {model_up}!</b>"
            msg = (
                f"{header}\n\n"
                f"📌 <b>Titolo:</b> {html_escape(title)}\n"
                f"💶 <b>Prezzo:</b> {html_escape(ad['price'])} (Max: {limits['max_price']} €)\n"
                f"👤 <b>Venditore:</b> Privato\n"
                f"🔗 <a href='{html_escape(ad['url'])}'>Apri annuncio su Subito</a>"
            )
            print(f"   >>> [{name} -> Canale] {matched_model}: {title} a {ad['price']}")
            if send_telegram(msg, target_channel_id):
                sent += 1
            time.sleep(1)  # evita il limite di Telegram sui messaggi ravvicinati
        else:
            print(f"   [FUORI SOGLIA {name}] {matched_model}: {ad['price']} (limite {limits['max_price']} €)")

    return len(ads), sent


def test_all_channels():
    print("Verifica invio sui 4 canali Telegram...")
    for cat, c_id in CHANNELS.items():
        send_telegram(f"✅ <b>Canale {cat} attivo!</b>\nNotifiche da GitHub per annunci di soli PRIVATI pronte.", c_id)


def main():
    if os.environ.get("TEST_CHANNELS", "").lower() in ("1", "true", "yes"):
        test_all_channels()

    seen_list, seen_set = load_seen()
    silent = len(seen_list) == 0
    if silent:
        print("Primo avvio: registro gli annunci attuali senza inviare notifiche "
              "(dal prossimo giro arrivano solo quelli nuovi).")

    print(f"\n--- Scansione in corso ({time.strftime('%H:%M:%S')}) ---")
    total_read = 0
    for target in SEARCH_TARGETS:
        read, _ = check_target(target, seen_list, seen_set, silent)
        total_read += read
        time.sleep(2)

    if total_read == 0:
        print("\n[ATTENZIONE] Nessun annuncio letto: Subito potrebbe bloccare i server di GitHub.")

    save_seen(seen_list)
    print("Fine giro.")


if __name__ == "__main__":
    main()
