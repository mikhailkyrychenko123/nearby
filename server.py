"""Run BuyGet Nearby locally with Python 3.11+."""

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from contextlib import closing
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

import nearby_admin

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("NEARBY_DATA_DIR", ROOT / ".nearby"))
PUBLIC_ROOT = os.environ.get("NEARBY_PUBLIC_ROOT", "")
APP_PATH = PUBLIC_ROOT + "/app/" if PUBLIC_ROOT else "/"
PUBLIC_ORIGIN = os.environ.get("NEARBY_PUBLIC_ORIGIN", "")
INVITE = os.environ.get("NEARBY_SIGNUP_INVITE", "")
RAKUTEN_POSTBACK_KEY = os.environ.get("NEARBY_RAKUTEN_POSTBACK_KEY", "")
TERMS_VERSION = "2026-12-06.1"
CATALOG = Path(os.environ.get("NEARBY_CATALOG_DB", os.environ.get(
    "BUYGET_CATALOG_DB", ROOT.parent / "rakuten_catalog/data/rakuten_catalog.sqlite3")))
BUYGET_DIR = Path(os.environ.get("NEARBY_BUYGET_DIR", ROOT.parent / "buyget_intelligence"))
sys.path.append(str(BUYGET_DIR))
try:
    from thumbnails import thumbnail
except ModuleNotFoundError:
    thumbnail = None
PHOTO_COUNT = 10
SESSION_SECONDS = 90 * 24 * 60 * 60
OCCASIONS = {
    "Just because": "gift chocolate flowers candle", "Coffee break": "coffee mug tea",
    "Cozy night": "blanket candle socks", "Movie night": "cinema movie popcorn",
    "Book date": "book bookmark reading", "Game night": "game puzzle cards",
    "Birthday": "birthday gift cake", "A little thank you": "chocolate flowers gift",
    "Dinner together": "dinner restaurant dining", "Walk in the park": "picnic bottle backpack",
    "Sunday reset": "bath candle tea", "Spa break": "spa bath skincare",
    "Pet people": "pet dog cat", "Plant parents": "plant planter garden",
    "Sweet tooth": "chocolate candy dessert", "Tea for two": "tea mug kettle",
    "New home": "home vase candle", "Music mood": "music headphones vinyl",
    "Art afternoon": "art paint sketch", "Small adventure": "travel backpack bottle",
    "Cosy versus chaos": "blanket puzzle socks", "Emergency chocolate": "chocolate cocoa",
    "Professional napper": "pillow blanket sleep", "Send snacks": "snack popcorn chocolate",
    "Main character moment": "perfume jewellery accessory", "Pizza night": "pizza cooking",
    "Weekend brunch": "coffee brunch breakfast", "Just add flowers": "flower bouquet vase",
    "Little luxury": "jewellery perfume candle", "Surprise me": "",
}
PLAYFUL_OCCASIONS = {
    "Emotionally available for snacks": "snack chocolate candy popcorn cookies",
    "My couch cancelled our date": "blanket throw cushion tea",
    "Buy my cat's approval": "cat pet toy treat",
    "Sending a tiny bribe": "coffee chocolate cookie gift",
    "Pancakes before feelings": "pancake syrup kitchen coffee",
    "Today I identify as a blanket burrito": "blanket throw fleece socks",
    "In my little treat era": "chocolate sweets candle tea",
    "My plants need a plus-one": "plant garden planter pot",
    "Too cute to cook tonight": "restaurant dining pizza food",
    "Just here for the good mugs": "mug cup coffee tea",
    "One more episode, promise": "blanket popcorn snacks socks",
    "A suspicious amount of dessert": "chocolate cookie dessert sweets",
}
DATE_OCCASIONS = {
    "Coffee, maybe a spark": "coffee espresso mug café tea",
    "A walk that turns into dinner": "restaurant dining picnic gift",
    "Two coffees, one little crush": "coffee espresso mug café tea",
    "Flirt over dessert": "chocolate sweets cake dessert",
    "Bring flowers, bring jokes": "flowers bouquet florist chocolate",
    "Dinner under the fairy lights": "restaurant dinner dining candle lights",
    "Steal my hoodie": "hoodie sweatshirt fleece blanket",
    "Rainy-day date": "umbrella blanket candle tea",
    "Sunset and something sweet": "picnic chocolate sweets",
    "A picnic with butterflies": "picnic basket hamper blanket",
    "Soft launch a crush": "flowers chocolate jewellery candle",
    "A tiny yes to a second date": "flowers restaurant coffee chocolate",
}
OCCASION_GROUPS = {"Everyday plans": list(OCCASIONS), "Playful plans": list(PLAYFUL_OCCASIONS),
                   "Date hints": list(DATE_OCCASIONS)}
OCCASIONS.update(PLAYFUL_OCCASIONS)
OCCASIONS.update(DATE_OCCASIONS)
SEARCH_ALIASES = {
    "flowers": "flower bouquet florist", "flower": "flowers bouquet florist",
    "choclate": "chocolate cocoa", "chocolates": "chocolate truffle cocoa",
    "cofee": "coffee espresso", "coffees": "coffee espresso",
    "movies": "movie cinema film", "movie": "movies cinema film",
    "cinema": "movie film theater theatre", "cosy": "cozy blanket throw",
    "cozy": "cosy blanket throw", "hoodie": "sweatshirt pullover",
    "picnic": "basket hamper blanket", "jewelry": "jewellery necklace earrings",
}
QUERY_FILLER = {"want", "looking", "find", "something", "please", "would", "could", "like", "need",
                "girlfriend", "boyfriend", "friend", "today", "tonight", "under", "about"}
BOT_TOPICS = ("flying", "ocean", "coffee", "forest", "train", "rain", "garden", "music", "mountains", "city")
BOT_SETS = {
    "women": ("Mia", "Lena", "Sofia", "Nora", "Eva", "Iris", "Clara", "Zoe", "Amara", "Lily", "June", "Tessa", "Avery", "Ruby", "Nina"),
    "men": ("Alex", "Leo", "Theo", "Eli", "Owen", "Sam", "Felix", "Luca", "Miles", "Jules"),
}
TEST_GIFT_RECEIVERS = {f"bot-{group}-{slot}" for group, slots in
                       (("women", (0, 2, 4, 6, 8, 10, 12)), ("men", (0, 1, 3, 5, 7)))
                       for slot in slots}
DEMO_DREAMS = {
    "flying": "I was flying over an empty beach at sunrise.",
    "ocean": "I walked beside the ocean and found shells in the sand.",
    "coffee": "I found a tiny coffee shop on a quiet street.",
    "forest": "I followed a path through a forest full of fireflies.",
    "train": "I rode a train across a bridge into the clouds.",
    "rain": "I listened to rain from a warm room with big windows.",
    "garden": "I found a hidden garden behind an old gate.",
    "music": "I heard music drifting from a balcony at dusk.",
    "mountains": "I climbed into the mountains above a sea of clouds.",
    "city": "I wandered through a city lit by glowing lanterns.",
}
DEMO_WISHES = ("Coffee shop gift card", "Bookshop gift card", "Cinema gift card",
               "Bakery gift card", "Music shop gift card")

BOTS = {
    f"bot-{group}-{slot}": {"id": f"bot-{group}-{slot}", "name": name, "bot": True, "group": group, "slot": slot,
                           "test_gift": f"bot-{group}-{slot}" in TEST_GIFT_RECEIVERS,
                           "themes": [BOT_TOPICS[slot % 10], BOT_TOPICS[(slot + 3) % 10]]
                           if f"bot-{group}-{slot}" in TEST_GIFT_RECEIVERS else []}
    for group, names in BOT_SETS.items() for slot, name in enumerate(names)
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, choice TEXT NOT NULL,
 salt TEXT NOT NULL, password TEXT NOT NULL, occasion TEXT, seen INTEGER, dream TEXT,
 terms_version TEXT, terms_accepted_at INTEGER, adult_confirmed_at INTEGER
);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, profile TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS profile_login_ips (
 profile TEXT PRIMARY KEY, address TEXT NOT NULL, recorded INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
 profile TEXT NOT NULL, slot INTEGER NOT NULL, data BLOB NOT NULL, PRIMARY KEY(profile,slot)
);
CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY, sender TEXT NOT NULL, recipient TEXT NOT NULL, body TEXT NOT NULL, sent INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_recipient_id ON messages(recipient,id);
CREATE TABLE IF NOT EXISTS chat_typing (
 sender TEXT NOT NULL, recipient TEXT NOT NULL, expires INTEGER NOT NULL,
 PRIMARY KEY(sender, recipient)
);
CREATE TABLE IF NOT EXISTS chat_blocks (
 owner TEXT NOT NULL, other TEXT NOT NULL, PRIMARY KEY(owner,other)
);
CREATE TABLE IF NOT EXISTS chat_photo_opt_in (
 owner TEXT PRIMARY KEY, after_message INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_photo_steps (
 first TEXT NOT NULL, second TEXT NOT NULL, slot INTEGER NOT NULL, message INTEGER NOT NULL,
 PRIMARY KEY(first,second,slot)
);
CREATE TABLE IF NOT EXISTS gifts (
 id INTEGER PRIMARY KEY, sender TEXT NOT NULL, recipient TEXT NOT NULL, title TEXT NOT NULL,
 created INTEGER NOT NULL, accepted INTEGER NOT NULL DEFAULT 0,
 tracking_token TEXT, opened_at INTEGER, rakuten_event_at INTEGER, rakuten_is_event TEXT,
 rakuten_order_id TEXT, rakuten_event_id TEXT, rakuten_reported_at INTEGER,
 rakuten_sale_amount TEXT, merchant TEXT, price TEXT, currency TEXT,
 merchant_id TEXT, item_id TEXT, source TEXT, affiliate_url TEXT
);
CREATE TABLE IF NOT EXISTS gift_photos (
 gift_id INTEGER NOT NULL, slot INTEGER NOT NULL, data BLOB NOT NULL, PRIMARY KEY(gift_id,slot)
);
CREATE TABLE IF NOT EXISTS support_threads (
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL, subject TEXT NOT NULL, created INTEGER NOT NULL,
 updated INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','replied','closed'))
);
CREATE INDEX IF NOT EXISTS support_threads_profile ON support_threads(profile,updated DESC);
CREATE TABLE IF NOT EXISTS support_messages (
 id INTEGER PRIMARY KEY, thread_id INTEGER NOT NULL, sender TEXT NOT NULL CHECK(sender IN ('user','operator')),
 body TEXT NOT NULL, sent INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS support_messages_thread ON support_messages(thread_id,id);
CREATE TABLE IF NOT EXISTS gift_preferences (profile TEXT PRIMARY KEY, role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gift_wishes (
 profile TEXT NOT NULL, merchant_id TEXT NOT NULL, item_id TEXT NOT NULL, source TEXT NOT NULL,
 title TEXT NOT NULL, merchant TEXT NOT NULL, price TEXT NOT NULL, currency TEXT NOT NULL,
 image_url TEXT NOT NULL, category TEXT NOT NULL, created INTEGER NOT NULL,
 PRIMARY KEY(profile,merchant_id,item_id,source)
);
CREATE TABLE IF NOT EXISTS bot_reveals (
 profile TEXT NOT NULL, bot TEXT NOT NULL, slot INTEGER NOT NULL, opened_after INTEGER NOT NULL,
 PRIMARY KEY(profile,bot,slot)
);
CREATE TABLE IF NOT EXISTS dream_entries (
 id INTEGER PRIMARY KEY, owner TEXT NOT NULL, story TEXT NOT NULL, shared INTEGER NOT NULL,
 created INTEGER NOT NULL, CHECK(length(story) BETWEEN 1 AND 400)
);
CREATE INDEX IF NOT EXISTS dream_entries_owner ON dream_entries(owner, id);
CREATE INDEX IF NOT EXISTS dream_entries_shared ON dream_entries(shared, owner);
"""


def db_connect():
    db = sqlite3.connect(DATA / "nearby.sqlite3")
    db.row_factory = sqlite3.Row
    return db


def digest(code, salt):
    return hashlib.scrypt(code.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def chat_blocked(db, member, other):
    return bool(db.execute("""SELECT 1 FROM chat_blocks WHERE (owner=? AND other=?) OR (owner=? AND other=?)""",
                           (member, other, other, member)).fetchone())


def chat_consents(db, member, other):
    return {row["owner"]: row["after_message"] for row in db.execute("""
        SELECT owner,after_message FROM chat_photo_opt_in WHERE owner IN (?,?)
    """, (member, other))}


def release_chat_photo(db, member, other, message):
    consents = chat_consents(db, member, other)
    if len(consents) != 2:
        return
    first, second = sorted((member, other))
    steps = db.execute("SELECT slot,message FROM chat_photo_steps WHERE first=? AND second=?",
                       (first, second)).fetchall()
    remaining = set(range(4, 7)) - {step["slot"] for step in steps}
    if not remaining:
        return
    cutoff = max([*consents.values(), *(step["message"] for step in steps)])
    counts = db.execute("""SELECT sender,COUNT(*) FROM messages WHERE id>?
        AND ((sender=? AND recipient=?) OR (sender=? AND recipient=?)) GROUP BY sender""",
                        (cutoff, member, other, other, member)).fetchall()
    interval = 5 + hashlib.sha256(f"{first}:{second}:{len(steps)}".encode()).digest()[0] % 3
    if len(counts) == 2 and sum(count for _, count in counts) >= interval:
        db.execute("INSERT INTO chat_photo_steps VALUES(?,?,?,?)",
                   (first, second, secrets.choice(sorted(remaining)), message))


def access_parts(value, member=""):
    prefix, dot, secret = value.strip().partition(".")
    if not member and dot and re.fullmatch(r"[a-fA-F0-9]{10}", prefix):
        return prefix.upper(), secret
    return member.strip().upper(), value.strip()


def keywords(value):
    return set(re.findall(r"[a-z]{3,}", value.lower())) - {
        "the", "and", "that", "this", "was", "were", "with", "for", "had", "then", "dream", "dreamed", "dreamt"
    }


def dream_topics(story):
    aliases = {"flew": "flying", "fly": "flying", "sea": "ocean", "waves": "ocean",
               "woods": "forest", "trees": "forest", "trains": "train", "rainy": "rain"}
    filler = {"over", "under", "above", "about", "into", "from", "there", "suddenly"}
    return {aliases.get(word, word) for word in keywords(story) - filler}


def find_dream_matches(db, member, entry_id=None):
    records = db.execute("""SELECT id,story FROM dream_entries WHERE owner=? AND (? IS NULL OR id=?)
                            ORDER BY id DESC""", (member, entry_id, entry_id))
    own = [(row["id"], row["story"], dream_topics(row["story"])) for row in records]
    if not own:
        return []
    by_topic = {}
    for index, (_, _, topics) in enumerate(own):
        for topic in topics:
            by_topic.setdefault(topic, set()).add(index)
    candidates = {}

    def compare(person, topics):
        related = set().union(*(by_topic.get(topic, set()) for topic in topics))
        for index in sorted(related):
            entry, story, my_topics = own[index]
            common = my_topics.intersection(topics)
            if len(common) < (1 if person.get("bot") else 2):
                continue
            score = (len(common), len(common) / len(my_topics | topics), entry)
            existing = candidates.get(person["id"])
            if not existing or score > existing[0]:
                excerpt = story[:97].rstrip() + "…" if len(story) > 100 else story
                candidates[person["id"]] = (score, {**person, "themes": sorted(common)[:5],
                                                       "matched_dream": excerpt, "matched_entry": entry})

    for row in db.execute("""SELECT p.id,p.name,d.story FROM dream_entries d JOIN profiles p ON p.id=d.owner
                             WHERE d.shared=1 AND d.owner!=? ORDER BY d.id DESC""", (member,)):
        compare({"id": row["id"], "name": row["name"]}, dream_topics(row["story"]))
    for bot in BOTS.values():
        compare(bot, set(bot["themes"]))
    return [match for _, match in sorted(candidates.values(), key=lambda result: result[0], reverse=True)[:15]]


def bot_reply(message, bot, sequence):
    terms = set(re.findall(r"[a-z]{2,}", message.lower()))
    if terms & {"dream", "nightmare", "flying", "ocean"}:
        return "Dreams can take such unexpected turns. Which part stayed with you?"
    if terms & {"coffee", "espresso", "tea"}:
        return "A coffee break sounds lovely. What’s your usual order?"
    if terms & {"gift", "buy", "purchase"}:
        return "Let’s skip buying anything for this chat. What’s the best gift you’ve ever picked out?"
    if terms & {"hi", "hello", "hey"}:
        return f"Hey! I’m {bot['name']}. What sounds good today?"
    return (
        "Tell me more. What got you interested in that?",
        "That sounds fun. What would make it even better?",
        "What would you pick if you had the whole afternoon?",
    )[sequence % 3]


def bot_photo_state(db, member, bot, test_gift=False):
    sent = db.execute("SELECT COUNT(*) FROM messages WHERE sender=? AND recipient=?", (member, bot)).fetchone()[0]
    offset = hashlib.sha256(f"{member}:{bot}".encode()).digest()[0] % 3
    reveals = db.execute("SELECT slot,opened_after FROM bot_reveals WHERE profile=? AND bot=? ORDER BY slot",
                         (member, bot)).fetchall()
    opened = [row["slot"] for row in reveals]
    last = max((row["opened_after"] for row in reveals), default=0)
    remaining = [slot for slot in range(1, 4) if slot not in opened
                 and (ROOT / "bot-photos" / f"{bot}-{slot}.jpg").is_file()]
    interval = 3 + (offset + len(opened)) % 3
    ready = secrets.choice(remaining) if remaining and (test_gift or sent - last >= interval) else None
    return {"opened": opened, "offered": ready, "message_count": sent}


def affiliate_url(url):
    try:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc.lower() == "click.linksynergy.com":
            return parts._replace(scheme="https").geturl()
    except ValueError:
        pass
    return ""


def gift_category(title, category="", merchant=""):
    text = f"{title} {category} {merchant}".lower()
    groups = (
        ("Food & drink", ("food", "restaurant", "coffee", "tea", "chocolate", "grocery", "dining", "pizza")),
        ("Entertainment", ("movie", "cinema", "music", "stream", "book", "theatre", "ticket")),
        ("Gaming", ("game", "gaming", "playstation", "xbox", "nintendo", "steam")),
        ("Beauty & wellness", ("beauty", "spa", "wellness", "skin", "salon", "massage")),
        ("Travel", ("travel", "hotel", "airline", "trip", "vacation")),
        ("Shopping", ("fashion", "clothing", "apparel", "shopping", "retail", "store")),
    )
    return next((name for name, terms in groups if any(term in text for term in terms)), "More gift cards")


def find_offers(occasion, query, budget, currency, gift_cards=False, category="All"):
    if not CATALOG.is_file():
        return []
    direct = keywords(query) - QUERY_FILLER
    occasion_terms = keywords(OCCASIONS[occasion])
    aliases = set().union(*(keywords(SEARCH_ALIASES.get(term, "")) for term in direct))
    weights = {term: 1 for term in sorted(occasion_terms)[:8]}
    weights.update({term: 3 for term in sorted(aliases)[:10]})
    weights.update({term: 6 for term in sorted(direct)[:10]})
    if currency not in ("all", "USD", "GBP", "EUR", "CAD", "BRL") or not 0 < budget <= 10000:
        raise ValueError("Choose a supported currency and a budget between 0 and 10,000.")
    expression = "lower(s.title || ' ' || s.category)"
    matches = [f"(? * ({expression} LIKE ?))" for _ in weights]
    score = " + ".join(matches) or "0.0"
    patterns = [value for term, weight in weights.items() for value in (weight, f"%{term}%")]
    gift_terms = ("gift card", "giftcard", "gift certificate", "chocolate", "bouquet", "perfume",
                  "candle", "blanket", "jewellery", "necklace", "earrings", "coffee", "tea set")
    gifts = " OR ".join("lower(s.title) LIKE ?" for _ in gift_terms)
    with closing(sqlite3.connect(CATALOG.resolve().as_uri() + "?mode=ro", uri=True)) as catalog:
        catalog.row_factory = sqlite3.Row
        rows = catalog.execute(f"""WITH scored AS (
            SELECT s.title, s.price, s.currency, s.image_url, s.affiliate_url, p.name AS merchant,
            s.merchant_id, s.item_id, s.source, coalesce(s.category,'') AS category,
            ({score}) AS relevance, CASE WHEN {gifts} THEN 1 ELSE 0 END AS gift_match,
            (lower(s.title || ' ' || coalesce(s.category, '')) LIKE '%gift card%'
             OR lower(s.title) LIKE '%giftcard%'
             OR lower(s.title) LIKE '%gift certificate%'
             OR lower(p.name) IN ('giftcards.com', 'giftcards ca')) AS is_gift_card
            FROM storefront s
            JOIN active_partners p ON p.network=s.network AND p.merchant_id=s.merchant_id
            WHERE s.network='rakuten' AND s.kind='product' AND p.advertiser_status='active'
              AND s.currency IN ('USD','GBP','EUR','CAD','BRL')
              AND (?='all' OR s.currency=?) AND CAST(s.price AS REAL) BETWEEN 0.01 AND ?
              AND (s.affiliate_url LIKE 'https://click.linksynergy.com/%' OR s.affiliate_url LIKE 'http://click.linksynergy.com/%')
              AND lower(s.availability) NOT IN ('out of stock','out-of-stock','out_of_stock','unavailable','discontinued')
            ), unique_titles AS (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY merchant_id, lower(title)
                    ORDER BY relevance DESC, CAST(price AS REAL), item_id, source
                ) AS title_rank FROM scored
            ), ranked AS (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY merchant_id
                    ORDER BY relevance DESC, CASE WHEN ? THEN gift_match ELSE 0 END DESC, CAST(price AS REAL), title, item_id, source
                ) AS merchant_rank FROM unique_titles WHERE title_rank=1
            )
            SELECT title, price, currency, image_url, affiliate_url, merchant, merchant_id, item_id, source,
                   category, is_gift_card, relevance, gift_match
            FROM ranked
            WHERE (NOT ? OR is_gift_card) AND (NOT ? OR relevance > 0)
            ORDER BY CASE WHEN NOT ? THEN merchant_rank ELSE 0 END,
                     CASE WHEN merchant_rank=1 THEN 0
                          WHEN is_gift_card THEN 1+(merchant_rank-2)/2
                          ELSE merchant_rank-1 END,
                     relevance DESC, CASE WHEN ? THEN is_gift_card ELSE 0 END DESC, merchant_rank, merchant_id LIMIT ?""",
            [*patterns, *(f"%{term}%" for term in gift_terms), currency, currency, budget, gift_cards, gift_cards,
             not gift_cards and bool(direct or (occasion != "Just because" and weights)),
             gift_cards, gift_cards, 100 if gift_cards else 16])
        result = []
        for row in rows:
            if not (link := affiliate_url(row["affiliate_url"])):
                continue
            item = {**dict(row), "affiliate_url": link}
            item["is_gift_card"] = bool(item["is_gift_card"])
            item["gift_category"] = gift_category(item["title"], item["category"], item["merchant"])
            if gift_cards and not item["is_gift_card"]:
                continue
            if gift_cards and category not in ("All", item["gift_category"]):
                continue
            result.append(item)
            if len(result) >= (40 if gift_cards else 16):
                break
        return result


def catalog_offer_by_id(merchant_id, item_id, source):
    if (not re.fullmatch(r"\d{1,20}", str(merchant_id)) or not 0 < len(str(item_id)) < 256
            or source not in ("product-catalog", "product-search") or not CATALOG.is_file()):
        return None
    with closing(sqlite3.connect(CATALOG.resolve().as_uri() + "?mode=ro", uri=True)) as catalog:
        catalog.row_factory = sqlite3.Row
        row = catalog.execute("""SELECT s.title,s.price,s.currency,s.image_url,s.affiliate_url,
            s.category,p.name AS merchant,s.merchant_id,s.item_id,s.source
            FROM storefront s JOIN active_partners p
              ON p.network=s.network AND p.merchant_id=s.merchant_id
            WHERE s.network='rakuten' AND s.kind='product' AND p.advertiser_status='active'
              AND s.merchant_id=? AND s.item_id=? AND s.source=?
              AND lower(s.availability) NOT IN ('out of stock','out-of-stock','out_of_stock','unavailable','discontinued')
            LIMIT 1""", (str(merchant_id), str(item_id), source)).fetchone()
    if not row:
        return None
    offer = {**dict(row), "affiliate_url": affiliate_url(row["affiliate_url"] or "")}
    if not offer["affiliate_url"]:
        return None
    offer["is_gift_card"] = bool(
        "gift card" in offer["title"].lower() or "giftcard" in offer["title"].lower()
        or "gift certificate" in offer["title"].lower()
        or offer["merchant"].lower() in ("giftcards.com", "giftcards ca")
    )
    offer["gift_category"] = gift_category(offer["title"], offer["category"] or "", offer["merchant"])
    return offer


def make_tracking_url(url, token):
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key.lower() != "u1"]
    query.append(("u1", token))
    return urlunsplit(("https", parts.netloc, parts.path, urlencode(query), parts.fragment))


def ensure_gift_schema(db):
    columns = {row[1] for row in db.execute("PRAGMA table_info(gifts)")}
    additions = {
        "tracking_token": "TEXT", "opened_at": "INTEGER", "rakuten_event_at": "INTEGER",
        "rakuten_is_event": "TEXT", "rakuten_order_id": "TEXT", "rakuten_event_id": "TEXT",
        "rakuten_reported_at": "INTEGER", "rakuten_sale_amount": "TEXT",
        "rakuten_commission": "TEXT", "rakuten_currency": "TEXT",
        "merchant": "TEXT", "price": "TEXT", "currency": "TEXT", "merchant_id": "TEXT",
        "item_id": "TEXT", "source": "TEXT", "affiliate_url": "TEXT",
    }
    for name, sql_type in additions.items():
        if name not in columns:
            db.execute(f"ALTER TABLE gifts ADD COLUMN {name} {sql_type}")


def ensure_profile_terms_schema(db):
    columns = {row[1] for row in db.execute("PRAGMA table_info(profiles)")}
    for name, sql_type in (("terms_version", "TEXT"), ("terms_accepted_at", "INTEGER"),
                           ("adult_confirmed_at", "INTEGER")):
        if name not in columns:
            db.execute(f"ALTER TABLE profiles ADD COLUMN {name} {sql_type}")


def maybe_unlock_gift_photos(db, gift_id):
    gift = db.execute("SELECT recipient,accepted,opened_at,rakuten_event_at FROM gifts WHERE id=?", (gift_id,)).fetchone()
    if not gift or not gift["accepted"] or not gift["opened_at"] or not gift["rakuten_event_at"]:
        return
    db.execute("""INSERT OR IGNORE INTO gift_photos(gift_id,slot,data)
        SELECT ?,slot,data FROM photos WHERE profile=? AND slot BETWEEN 1 AND 3""", (gift_id, gift["recipient"]))


def gift_status(gift):
    amount = float(gift["rakuten_sale_amount"] or "0")
    cancelled = bool(gift["rakuten_reported_at"] and gift["rakuten_is_event"] == "N" and amount <= 0)
    return {
        "offer_opened": bool(gift["opened_at"]),
        "rakuten_signal": bool(gift["rakuten_event_at"] and not cancelled),
        "rakuten_reported": bool(gift["rakuten_reported_at"]),
        "rakuten_cancelled": cancelled,
        "rakuten_commission": gift["rakuten_commission"],
        "rakuten_currency": gift["rakuten_currency"],
        "recipient_confirmed": bool(gift["accepted"]),
        "photos_unlocked": bool(gift["accepted"] and gift["opened_at"] and gift["rakuten_event_at"] and not cancelled),
    }


# The feed has market currencies, but no storefront country field.
CATALOG_MARKETS = {
    "US": ("United States", "USD"),
    "GB": ("United Kingdom", "GBP"),
    "CA": ("Canada", "CAD"),
    "BR": ("Brazil", "BRL"),
}


def catalog_currencies():
    if not CATALOG.is_file():
        return []
    with closing(sqlite3.connect(CATALOG.resolve().as_uri() + "?mode=ro", uri=True)) as catalog:
        return [row[0] for row in catalog.execute("""SELECT DISTINCT s.currency FROM storefront s
            JOIN active_partners p ON p.network=s.network AND p.merchant_id=s.merchant_id
            WHERE s.network='rakuten' AND s.kind='product' AND p.advertiser_status='active'
              AND s.currency IN ('USD','GBP','EUR','CAD','BRL') AND CAST(s.price AS REAL)>0
              AND (s.affiliate_url LIKE 'https://click.linksynergy.com/%' OR s.affiliate_url LIKE 'http://click.linksynergy.com/%')
            ORDER BY CASE s.currency WHEN 'USD' THEN 0 WHEN 'GBP' THEN 1 ELSE 2 END, s.currency""")]


def catalog_thumbnail(query):
    if not thumbnail or not CATALOG.is_file():
        return None
    mid, item, source = (query.get(key, [""])[0] for key in ("mid", "item", "source"))
    if not re.fullmatch(r"\d{1,20}", mid) or not 0 < len(item) < 256 or source not in ("product-catalog", "product-search"):
        return None
    with closing(sqlite3.connect(CATALOG.resolve().as_uri() + "?mode=ro", uri=True)) as catalog:
        row = catalog.execute("""SELECT s.image_url FROM storefront s JOIN active_partners p
            ON p.network=s.network AND p.merchant_id=s.merchant_id
            WHERE s.network='rakuten' AND s.kind='product' AND p.advertiser_status='active'
              AND s.merchant_id=? AND s.item_id=? AND s.source=? LIMIT 1""", (mid, item, source)).fetchone()
    return thumbnail(row[0], DATA / "thumbnails") if row and row[0] else None


class Handler(BaseHTTPRequestHandler):
    attempts = {}

    def log_message(self, format, *args):
        request_path = self.path
        self.path = urlsplit(self.path).path
        try:
            super().log_message(format, *args)
        finally:
            self.path = request_path

    def respond(self, status, data, mime="application/json", cookie=None, referrer_policy="no-referrer"):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", referrer_policy)
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def expected_origin(self):
        if PUBLIC_ORIGIN:
            return PUBLIC_ORIGIN
        forwarded_proto = self.headers.get("X-Forwarded-Proto", "").split(",", 1)[0].strip()
        forwarded_host = self.headers.get("X-Forwarded-Host", "").split(",", 1)[0].strip()
        host = forwarded_host or self.headers.get("Host", "127.0.0.1")
        return f"{forwarded_proto or 'http'}://{host}"

    def session_token(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        return cookie["nearby_session"].value if "nearby_session" in cookie else ""

    def profile(self, db):
        return db.execute("""SELECT p.id,p.name,p.choice,p.occasion,p.dream
            FROM profiles p JOIN sessions s ON s.profile=p.id
            WHERE s.token=? AND s.expires>?""", (token_hash(self.session_token()), int(time.time()))).fetchone()

    def session(self, db, profile):
        peer = ipaddress.ip_address(self.client_address[0])
        forwarded = self.headers.get("X-Forwarded-For", "") if PUBLIC_ORIGIN and peer.is_loopback else ""
        try:
            address = ipaddress.ip_address(forwarded.rsplit(",", 1)[-1].strip()) if forwarded else peer
        except ValueError:
            address = peer
        db.execute("""INSERT INTO profile_login_ips VALUES(?,?,?)
            ON CONFLICT(profile) DO UPDATE SET address=excluded.address, recorded=excluded.recorded""",
                   (profile, str(address), int(time.time())))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash(token), profile, int(time.time()) + SESSION_SECONDS))
        secure = "; Secure" if os.environ.get("NEARBY_SECURE_COOKIE") == "1" else ""
        return f"nearby_session={token}; HttpOnly; SameSite=Strict; Path={APP_PATH}; Max-Age={SESSION_SECONDS}{secure}"

    def body(self):
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= 710_000:
            raise ValueError("The request is empty or too large.")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("Invalid request.")
        return data

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        url = urlsplit(self.path)
        path = url.path
        query = parse_qs(url.query)
        if self.command == "GET" and path == "/promo-config":
            return self.respond(200, {"app": "./app/" if PUBLIC_ROOT else "../", "invite_required": bool(INVITE)})
        if self.command == "GET" and path in ("/promo/", "/" if PUBLIC_ROOT else "/promo/"):
            return self.respond(200, (ROOT / "promo.html").read_bytes(), "text/html")
        if path.startswith("/promo/"):
            path = "/" + path.removeprefix("/promo/")
        promo_assets = ("promo.css", "promo.js", "promo-wow.webp", "promo-creatures.webp", "nearby-social.jpg",
                        "guide-plan.webp", "guide-dream.webp", "guide-photos.webp",
                        "icon.svg", "icon-192.png", "fredoka.ttf", "fredoka-OFL.txt")
        if self.command == "GET" and path.lstrip("/") in promo_assets:
            file = path.lstrip("/")
            mime = {"css": "text/css", "js": "text/javascript", "webp": "image/webp", "jpg": "image/jpeg",
                    "png": "image/png", "svg": "image/svg+xml",
                    "ttf": "font/ttf", "txt": "text/plain"}[file.split(".")[-1]]
            return self.respond(200, (ROOT / file).read_bytes(), mime)
        if path.startswith("/app/"):
            path = path.removeprefix("/app")
        if self.command == "GET" and path.startswith("/go/gift/"):
            return self.open_gift(path.removeprefix("/go/gift/"))
        if self.command == "GET" and path == "/api/rakuten-event":
            return self.rakuten_event(query)
        if self.command == "GET" and path == "/api/config":
            return self.respond(200, {"invite_required": bool(INVITE)})
        assets = {
            "/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
            "/terms.html": ("terms.html", "text/html; charset=utf-8"),
            "/style.css": ("style.css", "text/css"), "/manifest.json": ("manifest.json", "application/manifest+json"),
            "/sw.js": ("sw.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml"),
            "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png"),
            "/nearby-hero-discover.webp": ("nearby-hero-discover.webp", "image/webp"),
            "/nearby-hero-gifts.webp": ("nearby-hero-gifts.webp", "image/webp"),
            "/nearby-hero-dreams.webp": ("nearby-hero-dreams.webp", "image/webp"),
            "/nearby-hero-profile.webp": ("nearby-hero-profile.webp", "image/webp"),
            "/bot-women.png": ("bot-women.png", "image/png"), "/bot-men.png": ("bot-men.png", "image/png"),
            "/fredoka.ttf": ("fredoka.ttf", "font/ttf"), "/fredoka-OFL.txt": ("fredoka-OFL.txt", "text/plain"),
        }
        if self.command == "GET" and path in assets:
            file, mime = assets[path]
            if not (ROOT / file).is_file():
                return self.respond(404, {"error": "Image unavailable."})
            return self.respond(200, (ROOT / file).read_bytes(), mime)
        try:
            with closing(db_connect()) as db, db:
                if path == "/admin/":
                    return nearby_admin.handle(self, db, query, self.expected_origin(), PUBLIC_ROOT,
                                               os.environ.get("NEARBY_SECURE_COOKIE") == "1",
                                               digest, token_hash, BOTS)
                self.api(db, path, query)
        except (ValueError, TypeError, binascii.Error):
            self.respond(400, {"error": "Check the fields and try again."})
        except sqlite3.Error:
            self.respond(503, {"error": "The local data service is unavailable."})

    def open_gift(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{24,80}", token):
            return self.respond(404, {"error": "Gift offer unavailable."})
        with closing(db_connect()) as db, db:
            gift = db.execute("SELECT id,affiliate_url FROM gifts WHERE tracking_token=?", (token,)).fetchone()
            if not gift or not affiliate_url(gift["affiliate_url"] or ""):
                return self.respond(404, {"error": "Gift offer unavailable."})
            db.execute("UPDATE gifts SET opened_at=COALESCE(opened_at,?) WHERE id=?", (int(time.time()), gift["id"]))
            target = make_tracking_url(gift["affiliate_url"], token)
        self.send_response(302)
        self.send_header("Location", target)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def rakuten_event(self, query):
        provided = query.get("key", [""])[0]
        if not RAKUTEN_POSTBACK_KEY or not hmac.compare_digest(provided, RAKUTEN_POSTBACK_KEY):
            return self.respond(404, {"error": "Event endpoint unavailable."})
        token = query.get("u1", [""])[0]
        event_flag = query.get("is_event", [""])[0].upper()
        if not token or event_flag not in ("Y", "N"):
            return self.respond(400, {"error": "Incomplete Rakuten event."})
        raw_amount = query.get("sale_amount", [""])[0]
        if not re.fullmatch(r"-?\d{1,12}(?:\.\d{1,6})?", raw_amount):
            return self.respond(400, {"error": "Rakuten sale amount is missing or invalid."})
        raw_commission = (query.get("commissions") or query.get("commission") or [""])[0]
        if raw_commission and not re.fullmatch(r"-?\d{1,12}(?:\.\d{1,6})?", raw_commission):
            return self.respond(400, {"error": "Rakuten commission is invalid."})
        currency = query.get("currency", [""])[0].upper()
        if currency and not re.fullmatch(r"[A-Z]{3}", currency):
            return self.respond(400, {"error": "Rakuten currency is invalid."})
        amount = float(raw_amount)
        with closing(db_connect()) as db, db:
            gift = db.execute("SELECT id FROM gifts WHERE tracking_token=?", (token,)).fetchone()
            if not gift:
                return self.respond(404, {"error": "Gift tracking reference not found."})
            db.execute("""UPDATE gifts SET rakuten_reported_at=?,
                rakuten_is_event=?,rakuten_order_id=coalesce(nullif(?,'') ,rakuten_order_id),
                rakuten_event_id=coalesce(nullif(?,''),rakuten_event_id),rakuten_sale_amount=?,
                rakuten_commission=coalesce(nullif(?,''),rakuten_commission),
                rakuten_currency=coalesce(nullif(?,''),rakuten_currency) WHERE id=?""",
                (int(time.time()), event_flag, query.get("order_id", [""])[0][:120],
                 query.get("etransaction_id", [""])[0][:120], raw_amount, raw_commission, currency, gift["id"]))
            # Rakuten's Y flag is a preliminary optimization event. N with a
            # positive amount is its best available signal of a reported order.
            if event_flag == "N":
                if amount > 0:
                    db.execute("UPDATE gifts SET rakuten_event_at=COALESCE(rakuten_event_at,?) WHERE id=?",
                               (int(time.time()), gift["id"]))
                else:
                    db.execute("UPDATE gifts SET rakuten_event_at=NULL WHERE id=?", (gift["id"],))
            maybe_unlock_gift_photos(db, gift["id"])
        return self.respond(200, {"ok": True})

    def api(self, db, path, query):
        now = int(time.time())
        if self.command == "POST":
            origin = self.headers.get("Origin")
            expected = self.expected_origin()
            if origin != expected:
                return self.respond(403, {"error": "Open Nearby to make changes."})
            body = self.body()
            if path in ("/api/register", "/api/login"):
                return self.authenticate(db, path, body, now)
        user = self.profile(db)
        if not user:
            return self.respond(401, {"error": "Enter your member code and access code."})
        member = user["id"]
        if self.command == "GET":
            if path == "/api/support":
                threads = db.execute("SELECT id,subject,created,updated,status FROM support_threads WHERE profile=? ORDER BY updated DESC,id DESC LIMIT 30",
                                     (member,)).fetchall()
                result = []
                for thread in threads:
                    item = dict(thread)
                    item["messages"] = [dict(row) for row in db.execute(
                        "SELECT sender,body,sent FROM support_messages WHERE thread_id=? ORDER BY id DESC LIMIT 200",
                        (thread["id"],))][::-1]
                    result.append(item)
                return self.respond(200, result)
            if path == "/api/demo-people":
                return self.respond(200, [
                    {**bot, "demo_dreams": [DEMO_DREAMS[topic] for topic in bot["themes"]]}
                    for bot in BOTS.values()
                ])
            if path == "/api/demo-photo-state":
                bot = query.get("with", [""])[0]
                if bot not in BOTS:
                    return self.respond(404, {"error": "Virtual companion not found."})
                return self.respond(200, bot_photo_state(db, member, bot))
            if path.startswith("/api/demo-photo/"):
                _, _, _, bot, raw_slot = path.split("/")
                slot = int(raw_slot)
                if bot not in BOTS or chat_blocked(db, member, bot) or slot not in bot_photo_state(db, member, bot)["opened"]:
                    return self.respond(404, {"error": "Photo unavailable."})
                file = ROOT / "bot-photos" / f"{bot}-{slot}.jpg"
                return (self.respond(200, file.read_bytes(), "image/jpeg") if file.is_file()
                        else self.respond(404, {"error": "Photo unavailable."}))
            if path == "/api/me":
                slots = [r[0] for r in db.execute("SELECT slot FROM photos WHERE profile=? ORDER BY slot", (member,))]
                preference = db.execute("SELECT role FROM gift_preferences WHERE profile=?", (member,)).fetchone()
                return self.respond(200, {**dict(user), "photos": slots, "occasions": list(OCCASIONS),
                                          "occasion_groups": OCCASION_GROUPS,
                                          "gift_role": preference["role"] if preference else "off",
                                          "chat_photos": bool(chat_consents(db, member, member))})
            if path == "/api/chat-typing":
                other = query.get("with", [""])[0]
                typing = other != member and not chat_blocked(db, member, other) and db.execute(
                    "SELECT 1 FROM chat_typing WHERE sender=? AND recipient=? AND expires>?",
                    (other, member, now),
                ).fetchone()
                return self.respond(200, {"typing": bool(typing)})
            if path == "/api/chat-settings":
                other = query.get("with", [""])[0]
                consents = chat_consents(db, member, other)
                own_block = db.execute("SELECT 1 FROM chat_blocks WHERE owner=? AND other=?", (member, other)).fetchone()
                return self.respond(200, {"blocked": chat_blocked(db, member, other), "own_block": bool(own_block),
                                          "share": member in consents, "mutual": len(consents) == 2})
            if path.startswith("/api/chat-photo/"):
                _, _, _, owner, slot = path.split("/")
                first, second = sorted((member, owner))
                row = None
                if not chat_blocked(db, member, owner) and len(chat_consents(db, member, owner)) == 2:
                    row = db.execute("""SELECT p.data FROM chat_photo_steps s JOIN photos p ON p.slot=s.slot
                        WHERE s.first=? AND s.second=? AND s.slot=? AND p.profile=?""",
                                     (first, second, int(slot), owner)).fetchone()
                return self.respond(200, row[0], "image/jpeg") if row else self.respond(404, {"error": "Photo unavailable."})
            if path.startswith("/api/photo/"):
                _, _, _, owner, slot = path.split("/")
                slot = int(slot)
                allowed = owner == member or (slot == 0 and self.complete(db, owner))
                row = db.execute("SELECT data FROM photos WHERE profile=? AND slot=?", (owner, slot)).fetchone() if allowed else None
                return self.respond(200, row[0], "image/jpeg") if row else self.respond(404, {"error": "Photo unavailable."})
            if path.startswith("/api/gift-photo/"):
                _, _, _, gift_id, slot = path.split("/")
                row = db.execute("""SELECT p.data FROM gift_photos p JOIN gifts g ON g.id=p.gift_id
                    WHERE g.id=? AND p.slot=? AND g.sender=? AND g.accepted=1
                      AND g.opened_at IS NOT NULL AND g.rakuten_event_at IS NOT NULL
                      AND NOT (g.rakuten_is_event='N' AND CAST(COALESCE(g.rakuten_sale_amount,'0') AS REAL)<=0)""",
                    (int(gift_id), int(slot), member)).fetchone()
                return self.respond(200, row[0], "image/jpeg") if row else self.respond(404, {"error": "Photo unavailable."})
            if path == "/api/catalog":
                occasion = query.get("occasion", ["Just because"])[0]
                if occasion not in OCCASIONS:
                    raise ValueError("Choose an occasion.")
                currency = query.get("currency", ["all"])[0]
                country = query.get("country", [None])[0]
                if country == "all":
                    currency = "all"
                elif country is not None:
                    if country not in CATALOG_MARKETS:
                        raise ValueError("Choose an available country.")
                    currency = CATALOG_MARKETS[country][1]
                return self.respond(200, find_offers(occasion, query.get("q", [""])[0][:120],
                    float(query.get("budget", ["30"])[0]), currency,
                    query.get("gift_cards", ["0"])[0] == "1", query.get("category", ["All"])[0]))
            if path == "/api/catalog-countries":
                available = set(catalog_currencies())
                return self.respond(200, [
                    {"code": code, "name": name}
                    for code, (name, currency) in CATALOG_MARKETS.items()
                    if currency in available
                ])
            if path == "/api/catalog-currencies":
                return self.respond(200, catalog_currencies())
            if path == "/api/catalog-thumbnail":
                result = catalog_thumbnail(query)
                return self.respond(200, result[1], result[0]) if result else self.respond(404, b"")
            if path == "/api/gifts":
                other = query.get("with", [""])[0]
                if other and (other == member or chat_blocked(db, member, other)):
                    return self.respond(200, [])
                rows = db.execute("""SELECT g.*, s.name AS sender_name, r.name AS recipient_name FROM gifts g
                    JOIN profiles s ON s.id=g.sender LEFT JOIN profiles r ON r.id=g.recipient
                    WHERE ((g.sender=? AND g.recipient=?) OR (g.sender=? AND g.recipient=?))
                       OR ((g.sender=? OR g.recipient=?) AND ?='') ORDER BY g.id DESC LIMIT 50""",
                    (member, other, other, member, member, member, other))
                result = []
                for row in rows:
                    item = dict(row)
                    item["recipient_is_bot"] = item["recipient"] in BOTS
                    if item["recipient_is_bot"]:
                        item["recipient_name"] = BOTS[item["recipient"]]["name"]
                    item.update(gift_status(item))
                    item["open_url"] = APP_PATH + "go/gift/" + item["tracking_token"] if item.get("tracking_token") else ""
                    result.append(item)
                return self.respond(200, result)
            if path == "/api/gift-wishes":
                owner = query.get("with", [member])[0]
                if owner in BOTS:
                    if owner not in TEST_GIFT_RECEIVERS or chat_blocked(db, member, owner):
                        return self.respond(200, [])
                    slot = BOTS[owner]["slot"]
                    return self.respond(200, [
                        {"title": DEMO_WISHES[(slot + offset) % len(DEMO_WISHES)],
                         "price": "0.00", "currency": "USD", "merchant": "Nearby demo",
                         "category": "Test gift", "demo": True}
                        for offset in range(1 + slot % 3)
                    ])
                if owner != member:
                    allowed = (not chat_blocked(db, member, owner)
                        and db.execute("SELECT 1 FROM gift_preferences WHERE profile=? AND role IN ('receive','both')", (owner,)).fetchone()
                        and db.execute("SELECT 1 FROM messages WHERE (sender=? AND recipient=?) OR (sender=? AND recipient=?) LIMIT 1",
                                       (member, owner, owner, member)).fetchone())
                    if not allowed:
                        return self.respond(200, [])
                wishes = db.execute("SELECT * FROM gift_wishes WHERE profile=? ORDER BY created DESC LIMIT 5", (owner,))
                return self.respond(200, [dict(row) for row in wishes])
            if path == "/api/dreams":
                rows = db.execute("""SELECT id,story,shared,created FROM dream_entries
                                     WHERE owner=? ORDER BY id DESC""", (member,))
                return self.respond(200, [dict(row) for row in rows])
            if path == "/api/incoming":
                after = query.get("after", [""])[0]
                if not after:
                    cursor = db.execute("SELECT COALESCE(MAX(id),0) FROM messages WHERE recipient=?", (member,)).fetchone()[0]
                    return self.respond(200, {"cursor": cursor, "messages": []})
                cursor = max(0, int(after))
                rows = db.execute("""SELECT m.id,m.sender,substr(m.body,1,100) AS preview,p.name
                    FROM messages m LEFT JOIN profiles p ON p.id=m.sender
                    WHERE m.recipient=? AND m.id>? AND NOT EXISTS (
                        SELECT 1 FROM chat_blocks b WHERE (b.owner=m.sender AND b.other=m.recipient)
                                                        OR (b.owner=m.recipient AND b.other=m.sender)
                    )
                    ORDER BY m.id LIMIT 30""", (member, cursor)).fetchall()
                incoming = []
                for row in rows:
                    person = BOTS.get(row["sender"])
                    if person or row["name"]:
                        incoming.append({"person": person or {"id": row["sender"], "name": row["name"]},
                                         "preview": row["preview"]})
                return self.respond(200, {"cursor": rows[-1]["id"] if rows else cursor, "messages": incoming})
            if path == "/api/messages":
                other = query.get("with", [""])[0]
                if chat_blocked(db, member, other):
                    return self.respond(200, [])
                if other in BOTS:
                    rows = db.execute("""WITH conversation AS (
                        SELECT id,sender,body,sent,ROW_NUMBER() OVER (PARTITION BY sender ORDER BY id) AS turn
                        FROM messages WHERE (sender=? AND recipient=?) OR (sender=? AND recipient=?)
                    )
                    SELECT c.sender,c.body,c.sent,r.slot AS photo
                    FROM conversation c LEFT JOIN bot_reveals r
                      ON c.sender=? AND r.profile=? AND r.bot=? AND r.opened_after=c.turn
                    ORDER BY c.id DESC LIMIT 50""", (member, other, other, member, other, member, other)).fetchall()
                    return self.respond(200, [dict(row) for row in reversed(rows)])
                rows = db.execute("""SELECT id,sender,body,sent FROM messages WHERE
                    (sender=? AND recipient=?) OR (sender=? AND recipient=?) ORDER BY id DESC LIMIT 50""",
                    (member, other, other, member)).fetchall()
                steps = {}
                if len(chat_consents(db, member, other)) == 2:
                    steps = dict(db.execute("SELECT message,slot FROM chat_photo_steps WHERE first=? AND second=?",
                                            sorted((member, other))).fetchall())
                return self.respond(200, [{**dict(row), "shared_slot": steps.get(row["id"])} for row in reversed(rows)])
        else:
            if path == "/api/chat-typing":
                other = str(body.get("recipient", ""))
                if other == member or other in BOTS or chat_blocked(db, member, other):
                    return self.respond(200, {"ok": True})
                if body.get("typing") is True and self.complete(db, member) and self.complete(db, other):
                    db.execute("DELETE FROM chat_typing WHERE expires<=?", (now,))
                    db.execute("INSERT OR REPLACE INTO chat_typing VALUES(?,?,?)", (member, other, now + 5))
                else:
                    db.execute("DELETE FROM chat_typing WHERE sender=? AND recipient=?", (member, other))
                return self.respond(200, {"ok": True})
            if path == "/api/chat-photo-preference":
                enabled = body.get("enabled")
                if type(enabled) is not bool:
                    raise ValueError("Invalid photo preference.")
                db.execute("BEGIN IMMEDIATE")
                if enabled:
                    if not self.complete(db, member):
                        return self.respond(400, {"error": "Add all 10 profile photos first."})
                    cutoff = db.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
                    db.execute("INSERT OR IGNORE INTO chat_photo_opt_in VALUES(?,?)", (member, cutoff))
                else:
                    db.execute("DELETE FROM chat_photo_opt_in WHERE owner=?", (member,))
                return self.respond(200, {"ok": True})
            if path == "/api/chat-block":
                other = str(body.get("recipient", ""))
                enabled = body.get("enabled")
                if (other == member or type(enabled) is not bool or
                        (other not in BOTS and not db.execute("SELECT 1 FROM profiles WHERE id=?", (other,)).fetchone())):
                    raise ValueError("Invalid chat settings.")
                db.execute("BEGIN IMMEDIATE")
                if enabled:
                    db.execute("INSERT OR IGNORE INTO chat_blocks VALUES(?,?)", (member, other))
                else:
                    db.execute("DELETE FROM chat_blocks WHERE owner=? AND other=?", (member, other))
                return self.respond(200, {"ok": True})
            if path == "/api/logout":
                db.execute("DELETE FROM sessions WHERE token=?", (token_hash(self.session_token()),))
                return self.respond(200, {"ok": True}, cookie=f"nearby_session=; Path={APP_PATH}; Max-Age=0; HttpOnly; SameSite=Strict")
            if path == "/api/open-demo-photo":
                bot, slot = body.get("bot"), int(body.get("slot", 0))
                if bot not in BOTS:
                    return self.respond(404, {"error": "Virtual companion not found."})
                if chat_blocked(db, member, bot):
                    return self.respond(403, {"error": "This chat is unavailable."})
                state = bot_photo_state(db, member, bot)
                if state["offered"] is None or slot not in (1, 2, 3) or slot in state["opened"]:
                    return self.respond(400, {"error": "This photo is not ready yet."})
                if not (ROOT / "bot-photos" / f"{bot}-{slot}.jpg").is_file():
                    return self.respond(404, {"error": "Photo unavailable."})
                db.execute("INSERT OR IGNORE INTO bot_reveals VALUES(?,?,?,?)", (member, bot, slot, state["message_count"]))
                return self.respond(200, {"ok": True})
            if path == "/api/change-code":
                old_member, old = access_parts(str(body.get("old", "")))
                new = str(body.get("new", "")).strip()
                record = db.execute("SELECT salt,password FROM profiles WHERE id=?", (member,)).fetchone()
                if (old_member not in ("", member) or not 10 <= len(new) <= 64 or len(old) > 64
                        or not hmac.compare_digest(digest(old, record["salt"]), record["password"])):
                    raise ValueError("Incorrect code.")
                salt = secrets.token_hex(16)
                db.execute("UPDATE profiles SET salt=?,password=? WHERE id=?", (salt, digest(new, salt), member))
                db.execute("DELETE FROM sessions WHERE profile=? AND token!=?", (member, token_hash(self.session_token())))
                return self.respond(200, {"code": f"{member}.{new}"})
            if path == "/api/photo":
                slot = int(body.get("slot", -1))
                content = str(body.get("data", ""))
                if not 0 <= slot < PHOTO_COUNT or len(content) > 682_668:
                    return self.respond(400, {"error": "Each photo must be under 500 KiB after resizing."})
                data = base64.b64decode(content, validate=True)
                if len(data) > 512_000 or not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
                    raise ValueError("Invalid photo.")
                db.execute("INSERT OR REPLACE INTO photos VALUES(?,?,?)", (member, slot, data))
                return self.respond(200, {"ok": True})
            if path == "/api/gift-wish":
                offer = catalog_offer_by_id(body.get("merchant_id", ""), body.get("item_id", ""), body.get("source", ""))
                if not offer or not offer["is_gift_card"]:
                    return self.respond(400, {"error": "Choose a gift card from the live feed."})
                exists = db.execute("SELECT 1 FROM gift_wishes WHERE profile=? AND merchant_id=? AND item_id=? AND source=?",
                    (member, offer["merchant_id"], offer["item_id"], offer["source"])).fetchone()
                count = db.execute("SELECT COUNT(*) FROM gift_wishes WHERE profile=?", (member,)).fetchone()[0]
                if not exists and count >= 5:
                    return self.respond(409, {"error": "Your wish list can contain up to five cards."})
                db.execute("""INSERT OR IGNORE INTO gift_wishes
                    (profile,merchant_id,item_id,source,title,merchant,price,currency,image_url,category,created)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (member, offer["merchant_id"], offer["item_id"], offer["source"],
                    offer["title"], offer["merchant"], offer["price"], offer["currency"], offer["image_url"],
                    offer["gift_category"], now))
                return self.respond(200, {"ok": True})
            if path == "/api/gift-wish-remove":
                changed = db.execute("DELETE FROM gift_wishes WHERE profile=? AND merchant_id=? AND item_id=? AND source=?",
                    (member, str(body.get("merchant_id", "")), str(body.get("item_id", "")), str(body.get("source", ""))))
                return self.respond(200, {"ok": True, "removed": changed.rowcount == 1})
            if path == "/api/support-message":
                message = str(body.get("message", "")).strip()
                subject = str(body.get("subject", "")).strip()
                thread_id = body.get("thread_id")
                if not 1 <= len(message) <= 4000:
                    raise ValueError("Write a message of up to 4,000 characters.")
                if thread_id in (None, ""):
                    if not 2 <= len(subject) <= 120:
                        raise ValueError("Enter a subject of 2–120 characters.")
                    count = db.execute("SELECT COUNT(*) FROM support_threads WHERE profile=?", (member,)).fetchone()[0]
                    if count >= 30:
                        return self.respond(429, {"error": "You have reached the support conversation limit."})
                    created = db.execute("INSERT INTO support_threads(profile,subject,created,updated,status) VALUES(?,?,?,?, 'open')",
                                         (member, subject, now, now))
                    thread_id = created.lastrowid
                else:
                    try: thread_id = int(thread_id)
                    except (TypeError, ValueError): raise ValueError("Choose a support conversation.")
                    thread = db.execute("SELECT id FROM support_threads WHERE id=? AND profile=?", (thread_id, member)).fetchone()
                    if not thread:
                        return self.respond(404, {"error": "Support conversation not found."})
                    count = db.execute("SELECT COUNT(*) FROM support_messages WHERE thread_id=?", (thread_id,)).fetchone()[0]
                    if count >= 200:
                        return self.respond(409, {"error": "This conversation is full. Start a new support conversation."})
                db.execute("INSERT INTO support_messages(thread_id,sender,body,sent) VALUES(?,'user',?,?)",
                           (thread_id, message, now))
                db.execute("UPDATE support_threads SET updated=?,status='open' WHERE id=? AND profile=?",
                           (now, thread_id, member))
                return self.respond(200, {"ok": True, "thread_id": thread_id})
            if path == "/api/occasion":
                occasion = body.get("occasion")
                if occasion not in OCCASIONS:
                    raise ValueError("Invalid occasion.")
                if body.get("join") is not True:
                    db.execute("UPDATE profiles SET occasion=NULL,seen=NULL WHERE id=?", (member,))
                    return self.respond(200, [])
                if not self.complete(db, member):
                    return self.respond(400, {"error": "Add 10 photos before joining a plan."})
                db.execute("UPDATE profiles SET occasion=?,seen=? WHERE id=?", (occasion, now, member))
                rows = db.execute("""SELECT id,name FROM profiles WHERE occasion=? AND seen>? AND id!=?
                    ORDER BY seen DESC LIMIT 12""", (occasion, now - 900, member))
                return self.respond(200, [dict(row) for row in rows])
            if path == "/api/dream":
                story = str(body.get("dream", "")).strip()
                shared = body.get("share") is True
                if not 1 <= len(story) <= 400:
                    return self.respond(400, {"error": "A dream must be between 1 and 400 characters."})
                if shared and not self.complete(db, member):
                    return self.respond(400, {"error": "Add 10 photos before including dreams in other people’s matches."})
                entry = db.execute("INSERT INTO dream_entries(owner,story,shared,created) VALUES(?,?,?,?)",
                                   (member, story, int(shared), now))
                return self.respond(201, {"id": entry.lastrowid})
            if path == "/api/dream-matches":
                entry = body.get("entry")
                return self.respond(200, find_dream_matches(db, member, int(entry) if entry is not None else None))
            if path == "/api/dream-delete":
                entry = body.get("entry")
                if type(entry) is not int or entry < 1:
                    raise ValueError("Invalid dream.")
                db.execute("DELETE FROM dream_entries WHERE owner=? AND id=?", (member, entry))
                return self.respond(200, {"ok": True})
            if path == "/api/dream-visibility":
                shared = body.get("share") is True
                if shared and not self.complete(db, member):
                    return self.respond(400, {"error": "Add 10 photos before enabling matching for this dream."})
                changed = db.execute("UPDATE dream_entries SET shared=? WHERE owner=? AND id=?",
                                     (int(shared), member, int(body.get("entry", 0))))
                return (self.respond(200, {"ok": True}) if changed.rowcount else
                        self.respond(404, {"error": "Dream not found."}))
            if path == "/api/gift-people":
                role, search = body.get("role"), body.get("search")
                if role not in ("off", "give", "receive", "both") or search not in ("receivers", "givers"):
                    raise ValueError("Choose a gift preference.")
                complete = self.complete(db, member)
                saved_role = role if role == "off" or complete else "off"
                db.execute("INSERT OR REPLACE INTO gift_preferences VALUES(?,?)", (member, saved_role))
                looking_for = "receive" if search == "receivers" else "give"
                people = db.execute("""SELECT p.id,p.name,g.role FROM gift_preferences g
                    JOIN profiles p ON p.id=g.profile WHERE g.role IN (?, 'both') AND p.id!=?
                    ORDER BY p.name COLLATE NOCASE LIMIT 30""", (looking_for, member))
                companions = list(BOTS.values()) if search == "receivers" else []
                return self.respond(200, {
                    "people": [*map(dict, people), *companions],
                    "can_appear": role == "off" or complete,
                })
            if path in ("/api/message", "/api/gift", "/api/test-gift"):
                other = str(body.get("recipient", ""))
                test_gift = path == "/api/test-gift"
                bot = BOTS.get(other)
                if bot and path == "/api/message" and not chat_blocked(db, member, other):
                    time.sleep(2 + secrets.randbelow(3001) / 1000)
                    now = int(time.time())
                db.execute("BEGIN IMMEDIATE")
                if chat_blocked(db, member, other):
                    return self.respond(403, {"error": "This chat is unavailable."})
                if test_gift:
                    if other not in TEST_GIFT_RECEIVERS:
                        return self.respond(404, {"error": "This companion does not accept test gifts."})
                    slot = bot_photo_state(db, member, other, test_gift=True)["offered"]
                    if slot is None:
                        return self.respond(409, {"error": "All photos from this companion are already open."})
                if not bot and (other == member or not self.complete(db, member) or not self.complete(db, other)):
                    return self.respond(400, {"error": "Both profiles need 10 photos."})
                offer = None
                if path == "/api/gift":
                    offer = catalog_offer_by_id(body.get("merchant_id", ""), body.get("item_id", ""), body.get("source", ""))
                    if not offer or not offer["is_gift_card"]:
                        return self.respond(400, {"error": "Choose a current gift card from the feed."})
                    value = offer["title"]
                else:
                    value = "Sent a test gift." if test_gift else str(
                        body.get("body" if path == "/api/message" else "title", "")).strip()
                    if not value or len(value) > (1000 if path == "/api/message" else 180):
                        raise ValueError("Invalid message or gift.")
                if path != "/api/gift":
                    sent = db.execute("INSERT INTO messages(sender,recipient,body,sent) VALUES(?,?,?,?)",
                                      (member, other, value, now))
                    if bot:
                        sequence = db.execute("SELECT COUNT(*) FROM messages WHERE sender=? AND recipient=?", (other, member)).fetchone()[0]
                        reply = "Thanks! Here’s a photo for you." if test_gift else bot_reply(value, bot, sequence)
                        db.execute("INSERT INTO messages(sender,recipient,body,sent) VALUES(?,?,?,?)",
                                   (other, member, reply, now))
                        state = bot_photo_state(db, member, other) if not test_gift else None
                        opened_slot = slot if test_gift else state["offered"]
                        if opened_slot is not None:
                            db.execute("INSERT OR IGNORE INTO bot_reveals VALUES(?,?,?,?)",
                                       (member, other, opened_slot, sequence + 1))
                    else:
                        db.execute("DELETE FROM chat_typing WHERE sender=? AND recipient=?", (member, other))
                        release_chat_photo(db, member, other, sent.lastrowid)
                else:
                    token = secrets.token_urlsafe(32)
                    entry = db.execute("""INSERT INTO gifts
                        (sender,recipient,title,created,tracking_token,merchant,price,currency,merchant_id,item_id,source,affiliate_url)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (member, other, offer["title"], now, token, offer["merchant"],
                        offer["price"], offer["currency"], offer["merchant_id"], offer["item_id"], offer["source"], offer["affiliate_url"]))
                    return self.respond(200, {"ok": True, "id": entry.lastrowid,
                        "open_url": APP_PATH + "go/gift/" + token})
                return self.respond(200, {"ok": True})
            if path == "/api/send-bot-gift":
                try:
                    gift_id = int(body.get("id", 0))
                except (TypeError, ValueError):
                    return self.respond(400, {"error": "Invalid gift."})
                gift = db.execute("SELECT * FROM gifts WHERE id=? AND sender=?", (gift_id, member)).fetchone()
                if not gift or gift["recipient"] not in BOTS:
                    return self.respond(404, {"error": "Bot gift not found."})
                bot_id = gift["recipient"]
                if chat_blocked(db, member, bot_id):
                    return self.respond(403, {"error": "This chat is unavailable."})
                state = gift_status(gift)
                if not gift["opened_at"] or not state["rakuten_signal"]:
                    return self.respond(409, {"error": "Wait for the purchase to be confirmed before sending this gift."})
                if gift["accepted"]:
                    return self.respond(409, {"error": "This gift was already sent."})
                slot = bot_photo_state(db, member, bot_id, test_gift=True)["offered"]
                if slot is None:
                    return self.respond(409, {"error": "No demo photo is available for this companion."})
                changed = db.execute("UPDATE gifts SET accepted=1 WHERE id=? AND sender=? AND accepted=0", (gift_id, member))
                if changed.rowcount != 1:
                    return self.respond(409, {"error": "This gift was already sent."})
                db.execute("INSERT INTO messages(sender,recipient,body,sent) VALUES(?,?,?,?)",
                           (member, bot_id, "Sent a gift: " + gift["title"], now))
                bot_turn = db.execute("SELECT COUNT(*) FROM messages WHERE sender=? AND recipient=?", (bot_id, member)).fetchone()[0] + 1
                db.execute("INSERT INTO messages(sender,recipient,body,sent) VALUES(?,?,?,?)",
                           (bot_id, member, "Thank you for the gift! Here’s a photo for you.", now))
                db.execute("INSERT OR IGNORE INTO bot_reveals VALUES(?,?,?,?)", (member, bot_id, slot, bot_turn))
                return self.respond(200, {"ok": True})
            if path == "/api/confirm-gift":
                if not self.complete(db, member) or body.get("consent") is not True:
                    return self.respond(400, {"error": "Confirm that you received the gift and agree to share photos 2–4."})
                gift_id = int(body["id"])
                ready = db.execute("SELECT opened_at,rakuten_event_at FROM gifts WHERE id=? AND recipient=?", (gift_id, member)).fetchone()
                if not ready or not ready["opened_at"] or not ready["rakuten_event_at"]:
                    return self.respond(409, {"error": "The offer must be opened and a Rakuten event received before photos can be shared."})
                updated = db.execute("UPDATE gifts SET accepted=1 WHERE id=? AND recipient=? AND accepted=0", (gift_id, member))
                if updated.rowcount != 1:
                    return self.respond(404, {"error": "This gift is unavailable for confirmation."})
                maybe_unlock_gift_photos(db, gift_id)
                return self.respond(200, {"ok": True})
        return self.respond(404, {"error": "Page not found."})

    @staticmethod
    def complete(db, member):
        return db.execute("SELECT COUNT(*) FROM photos WHERE profile=?", (member,)).fetchone()[0] == PHOTO_COUNT

    def authenticate(self, db, path, body, now):
        ip = self.client_address[0]
        attempts = self.attempts.setdefault(ip, [])
        attempts[:] = [stamp for stamp in attempts if now - stamp < 60]
        if len(attempts) >= 12:
            return self.respond(429, {"error": "Too many attempts. Try again in a minute."})
        attempts.append(now)
        if path == "/api/register":
            if INVITE and not hmac.compare_digest(str(body.get("invite", "")).encode(), INVITE.encode()):
                return self.respond(403, {"error": "Enter the trial invite code."})
            name, choice = str(body.get("name", "")).strip(), body.get("choice")
            if (not 2 <= len(name) <= 40 or choice not in ("Man", "Woman")
                    or body.get("adult") is not True or body.get("terms_accepted") is not True):
                return self.respond(400, {"error": "Enter a name, confirm you are 18 or older, and accept the Terms of Use."})
            member, code, salt = secrets.token_hex(5).upper(), secrets.token_urlsafe(12), secrets.token_hex(16)
            db.execute("""INSERT INTO profiles(id,name,choice,salt,password,terms_version,terms_accepted_at,adult_confirmed_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                       (member, name, choice, salt, digest(code, salt), TERMS_VERSION, now, now))
            return self.respond(201, {"code": f"{member}.{code}"}, cookie=self.session(db, member))
        previous_member = str(body.get("member", "")).strip()
        member, code = access_parts(str(body.get("code", "")), previous_member)
        record = db.execute("SELECT salt,password FROM profiles WHERE id=?", (member,)).fetchone()
        if not record or len(code) > 64 or not hmac.compare_digest(digest(code, record["salt"]), record["password"]):
            return self.respond(403, {"error": "The sign-in code is incorrect."})
        return self.respond(200, {"code": f"{member}.{code}"} if previous_member else {"ok": True},
                            cookie=self.session(db, member))


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    with closing(db_connect()) as db, db:
        db.executescript(SCHEMA)
        db.executescript(nearby_admin.SCHEMA)
        ensure_gift_schema(db)
        ensure_profile_terms_schema(db)
        db.execute("""INSERT INTO dream_entries(owner,story,shared,created)
                      SELECT id,substr(trim(dream),1,400),1,? FROM profiles WHERE length(trim(dream))>0""",
                   (int(time.time()),))
        db.execute("UPDATE profiles SET dream=NULL WHERE dream IS NOT NULL")
    port = int(os.environ.get("NEARBY_PORT", "8871"))
    print(f"BuyGet Nearby: http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
