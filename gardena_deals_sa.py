#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Gardena Promotions Bot (South Africa)
# Scrapes selected SA retailers daily for Gardena items, flags promos, and emails an HTML summary.
# Retailers: Takealot, Amazon.co.za, Gardening.co.za, ClickLeaf

import os
import re
import time
import smtplib
import ssl
import datetime as dt
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
import pandas as pd
from dotenv import load_dotenv

load_dotenv()  # reads .env in current folder

# ------------- CONFIG -------------
SITES = [
    {   # Takealot – Gardena brand listings
        "name": "Takealot",
        "start_urls": [
            "https://www.takealot.com/pool-garden/gardena",
            "https://www.takealot.com/all?filter=Brand:GARDENA"
        ],
        "item_selector": "a.product-anchor, a.cellular-grid-item, a[href*='/product/']",
        "title_selector": "h1, .product-title, [data-ref='title']",
        "price_selector": "[data-ref='buybox-price'], .price, .amount, [itemprop='price']",
    },
    {   # Amazon South Africa – Gardena brand filters
        "name": "Amazon.co.za",
        "start_urls": [
            "https://www.amazon.co.za/s?k=Gardena&i=garden&ref=nb_sb_noss",
            "https://www.amazon.co.za/Garden-Tools-Watering-Equipment-Gardena/s?rh=n%3A28007170031%2Cp_89%3AGardena",
            "https://www.amazon.co.za/Automatic-Irrigation-Equipment-Gardena/s?rh=n%3A28007430031%2Cp_89%3AGardena"
        ],
        "item_selector": "a.a-link-normal.s-underline-text.s-underline-link-text.s-link-style.a-text-normal, h2 a.a-link-normal",
        "title_selector": "#productTitle, h1",
        "price_selector": "#corePriceDisplay_desktop_feature_div .a-price .a-offscreen, .a-price .a-offscreen",
    },
    {   # Gardening.co.za – Shopify
        "name": "Gardening.co.za",
        "start_urls": [
            "https://gardening.co.za/pages/gardena",
            "https://gardening.co.za/collections/gardena",
            "https://gardening.co.za/collections/gardena-city-gardening",
            "https://gardening.co.za/collections/gardena-combisystems"
        ],
        "item_selector": "a[href*='/products/'], a.full-unstyled-link",
        "title_selector": "h1.product__title, h1, .product__title, [itemprop='name']",
        "price_selector": ".price__current, .price__regular .price-item--regular, .price .price-item, [itemprop='price']",
    },
    {   # ClickLeaf – Shopify
        "name": "ClickLeaf",
        "start_urls": [
            "https://clickleaf.co.za/collections/gardena-store",
            "https://clickleaf.co.za/collections/gardena"
        ],
        "item_selector": "a[href*='/products/'], a.card-information__text, a.full-unstyled-link",
        "title_selector": "h1.product__title, h1, .product__title, [itemprop='name']",
        "price_selector": ".price__current, .price__regular .price-item--regular, .price .price-item, [itemprop='price']",
    },
]

PROMO_HINTS = re.compile(r"(special|promo|promotion|sale|deal|save|was\s*R?\d|now\s*R?\d|discount|% off|markdown)", re.I)

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
    "Accept-Language": "en-ZA,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Connection": "keep-alive",
}
TIMEOUT = 25
REQUEST_DELAY = 0.8  # seconds
MAX_DETAIL_PER_SITE = 30  # throttle PDP fetches

SENDER_EMAIL = os.getenv("SENDER_EMAIL")
SENDER_NAME  = os.getenv("SENDER_NAME", "Gardena Deals Bot")
SMTP_HOST    = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT    = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER    = os.getenv("SMTP_USER", SENDER_EMAIL or "")
SMTP_PASS    = os.getenv("SMTP_PASS", "")
RECIPIENTS   = [e.strip() for e in os.getenv("RECIPIENTS", "").split(",") if e.strip()]
MIN_ROWS_TO_EMAIL = int(os.getenv("MIN_ROWS_TO_EMAIL", "1"))

def session_with_retries():
    s = requests.Session()
    adapter = requests.adapters.HTTPAdapter(max_retries=2)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    s.headers.update(DEFAULT_HEADERS)
    return s

SESSION = session_with_retries()

def fetch(url):
    try:
        resp = SESSION.get(url, timeout=TIMEOUT)
        resp.raise_for_status()
        time.sleep(REQUEST_DELAY)
        return resp.text, resp.url
    except Exception as e:
        print(f"[WARN] GET failed: {url} :: {e}")
        return "", url

def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()

def extract_price(text: str) -> str:
    m = re.search(r"(R\s?[\d\.,]+)", text.replace("\xa0", " "))
    return m.group(1) if m else ""

def parse_list_page(html: str, base_url: str, cfg: dict):
    soup = BeautifulSoup(html, "lxml")
    items = []
    for a in soup.select(cfg["item_selector"]):
        href = a.get("href") or ""
        if not href or href.startswith("#"):
            continue
        link = urljoin(base_url, href)
        title = clean_text(a.get_text(" "))
        price = extract_price(a.get_text(" "))
        is_promo = bool(PROMO_HINTS.search(a.get_text(" ")))
        items.append({"title": title, "price": price, "link": link, "is_promo": is_promo})
    return items

def enrich_from_product_page(item: dict, cfg: dict):
    html, final_url = fetch(item["link"])
    if not html:
        return item
    soup = BeautifulSoup(html, "lxml")

    title_el = soup.select_one(cfg["title_selector"])
    if title_el:
        item["title"] = clean_text(title_el.get_text(" ")) or item["title"]

    price_el = soup.select_one(cfg["price_selector"])
    if price_el:
        price_text = clean_text(price_el.get_text(" "))
        item["price"] = extract_price(price_text) or item["price"]
    else:
        item["price"] = extract_price(soup.get_text(" ")) or item["price"]

    body_txt = soup.get_text(" ")
    if PROMO_HINTS.search(body_txt):
        item["is_promo"] = True

    item["link"] = final_url
    return item

def crawl():
    rows = []
    for site in SITES:
        print(f"[INFO] Crawling {site['name']} ...")
        for url in site["start_urls"]:
            html, final_url = fetch(url)
            if not html:
                continue
            listing = parse_list_page(html, final_url, site)
            for item in listing[:MAX_DETAIL_PER_SITE]:
                item = enrich_from_product_page(item, site)
                if "gardena" not in item["title"].lower():
                    continue
                rows.append({
                    "retailer": site["name"],
                    "title": item["title"],
                    "price": item["price"],
                    "promo": "Yes" if item["is_promo"] else "—",
                    "link": item["link"],
                })
    df = pd.DataFrame(rows).drop_duplicates(subset=["title", "link"]).reset_index(drop=True)
    if not df.empty:
        def price_to_float(p):
            if not p:
                return 9e9
            m = re.search(r"[\d\.,]+", p)
            return float(m.group(0).replace(",", "")) if m else 9e9
        df["price_val"] = df["price"].apply(price_to_float)
        df["promo_sort"] = (df["promo"] != "Yes").astype(int)
        df = df.sort_values(by=["promo_sort", "price_val", "retailer", "title"]).drop(columns=["price_val", "promo_sort"])
    return df

def build_email(df: pd.DataFrame):
    today = dt.date.today().strftime("%Y-%m-%d")
    subject = f"Gardena Promotions in South Africa — {today}"
    if df.empty:
        html = "<p>No Gardena promotions found today.</p>"
    else:
        styled = df.copy()
        styled["title"] = styled.apply(lambda r: f\"<a href='{r['link']}' target='_blank' rel='noopener noreferrer'>{r['title']}</a>\", axis=1)
        styled = styled.drop(columns=["link"])
        html_table = styled.to_html(index=False, escape=False)
        html = f\"\"\"\
        <p>Here’s your daily summary of Gardena items in South Africa.</p>
        {html_table}
        <p style="font-size:12px;color:#666">Source: public retailer listings. Prices may change.</p>
        \"\"\"
    return subject, html

def send_email(subject: str, html: str):
    if not (SENDER_EMAIL and SMTP_USER and SMTP_PASS and RECIPIENTS):
        print("Email not configured. Set SENDER_EMAIL / SMTP_USER / SMTP_PASS / RECIPIENTS in .env")
        return
    msg = MIMEMultipart("alternative")
    msg["From"] = f"{SENDER_NAME} <{SENDER_EMAIL}>"
    msg["To"] = ", ".join(RECIPIENTS)
    msg["Subject"] = subject
    msg.attach(MIMEText(html, "html"))

    context = ssl.create_default_context()
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls(context=context)
        server.login(SMTP_USER, SMTP_PASS)
        server.sendmail(SENDER_EMAIL, RECIPIENTS, msg.as_string())
    print("[INFO] Email sent.")

def main():
    df = crawl()
    subject, html = build_email(df)
    if (len(df) >= MIN_ROWS_TO_EMAIL) or df.empty:
        send_email(subject, html)
    out_csv = f"gardena_deals_{dt.date.today().isoformat()}.csv"
    try:
        (pd.DataFrame(columns=["retailer","title","price","promo","link"]) if df.empty else df).to_csv(out_csv, index=False)
        print(f"[INFO] Saved {out_csv}")
    except Exception as e:
        print(f"[WARN] Could not save CSV: {e}")

if __name__ == "__main__":
    main()
