import os
import re
import time
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, quote_plus

import requests
import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup
from google import genai
from google.genai import types

# ==============================================================================
# PAGE CONFIG & STYLING
# ==============================================================================
st.set_page_config(
    page_title="Indian Equity Business Terminal",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

MODEL_OPTIONS = ["gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-helium"]

# ==============================================================================
# v5.1 COMPLETE BUSINESS UNDERSTANDING PROMPT
# ==============================================================================
BUSINESS_DOSSIER_PROMPT = """
You are a senior Indian equity research analyst. Write a complete, crystal-clear **Business Understanding Dossier** from the attached official company filings (Annual Report, Investor Presentations, Concall Transcripts, Credit Rating, Exchange Announcements) and the supplied financial/news snapshot.

GOAL: After reading this report, an investor who has NEVER heard of this company should understand the ENTIRE business — who owns it, what it sells, who buys it, its unit economics, its plants/assets, raw materials, competitors, upcoming projects (with real scale), management credibility, and key risks.

STEP 1 — AUTO-DETECT SECTOR & ADAPT METRICS (Apply silently):
- Manufacturing / Metals / Chemicals / Cement / Auto: Plants, Capacity, Utilization %, Volume, **EBITDA/tonne or per-unit margin**, Realization, Raw Material cost.
- EPC / Defence / Capital Goods: Order Book, Order Inflow, Book-to-Bill, Execution Period, Working Capital days.
- Banks / NBFCs / Financials: NII, AUM/Loan Book, **NIM % / Spread**, GNPA/NNPA %, Cost-to-Income, CAR/CRAR, Branches/Verticals.
- IT / Tech Services: TCV Deal Wins, Constant-Currency Growth, EBIT Margin, **Revenue/Employee**, Attrition %, Utilization %, Top-Client Concentration.
- Pharma / CDMO: Therapy/Geography Mix, USFDA/Regulatory Plant Status, ANDA/DMF Pipeline, R&D % of sales.
- Hospitals / Retail / Hotels / Real Estate: Beds, Occupancy % & **ARPOB** (Hospitals); Store Count, **SSSG & Revenue/sqft** (Retail); **ARR & RevPAR** (Hotels); Pre-sales, Collections & Launch Pipeline (Real Estate).

STRICT ACCURACY & FORMATTING RULES:
1. PLAIN ENGLISH, HIGH CLARITY: Use clean tables and crisp bullets (no walls of dense prose). Always leave a BLANK LINE before and after every Markdown table.
2. STRICT GROUNDING: Use ONLY facts explicitly present in the attached documents, provided Screener/News context, or verified search results. Never invent or guess numbers. Write "—" if not disclosed.
3. PROPORTION RULE (MANDATORY IN SECTION 7): Never write vague generic impact lines like "reduces import dependence" or "enhances integration" alone. Always quantify **[Project Output / Capacity] vs. [Company Total Base]** (e.g., "~3 MTPA vs. ~19 MTPA total coal requirement"). If exact project output is not disclosed in the filings, explicitly write "(exact output scale not disclosed)".
4. FINANCIAL TERMINOLOGY PRECISION (CRITICAL):
   - NEVER confuse **OFS (Offer for Sale)** with **FPO / QIP / Rights Issue**. An OFS is an existing promoter/shareholder stake sale (**supply overhang, ZERO equity dilution**). Only new share issuances (FPO, QIP, Rights, Preferential Allotment) cause **equity dilution**.
   - Distinguish **Input Cost Spike** from **Capex Cost Overrun**, and **Execution Delay** from **Regulatory Risk**.
5. COMPLETE MIX: In Section 2, add an "Others / Remaining" row so segment shares sum to ~100%.
6. CLEAN TABLES & NUMBERS: DROP any table column where >70% of rows are "—". Round ₹ Cr figures to whole numbers (e.g., ₹16,610 Cr).
7. VISUAL SIGNALS:
   - Projects/Pipeline: 🟢 On Track | 🔴 Delayed | 🟡 Watch/Pending | ✅ Commissioned
   - Health: Add 🔴 next to any loss-making unit, negative margin, regulatory warning, or missed guidance.
   - Targets: Tag management guidance with "(Target)".
8. SHORT CITATIONS: End key facts with compact tags: [AR] Annual Report, [IP] Presentation, [Q1C/Q2C] Concall, [CR] Credit Rating, [ANN] Announcement, [SCR] Screener, [NEWS] Recent News.

EXACT STRUCTURE TO FOLLOW:

# [Company Name] — Complete Business Dossier ([Latest Period])
> **Business in One Sentence:** [What the company does, its industry, scale, and market position]

### ⚡ 1. Executive Snapshot & How the Business Works

| [Metric 1: Revenue / NII] | [Metric 2: EBITDA / NIM] | [Metric 3: PAT] | [Metric 4: Net Debt (D:E) / GNPA & CAR] | [Metric 5: Unit Economics / Sector KPI] |
| :--- | :--- | :--- | :--- | :--- |
| [Value] | [Value & %] | [Value] | [Value] | [e.g., EBITDA/tonne, ARPOB, Order Book, Volume] |

* **Ownership & Promoter Structure:** Promoter [X%] | FII [Y%] | DII [Z%] | Public [W%] — [1-line note on who controls the company & 4Q institutional trend] [SCR]
* **How It Makes Money (3-Step Value Chain):** [Step 1: Inputs/Sourcing → Step 2: Manufacturing/Service Delivery → Step 3: Sales/Revenue Model]
* 🟢 **Core Moat / Edge:** [Why this business wins]
* 🚀 **Main Growth Engine (2–3 Yrs):** [Biggest upcoming earnings driver]
* 🔴 **Biggest Risk Right Now:** [Most urgent threat to margins, cash flow, or balance sheet]

---
### 2. Products, Services & Revenue Mix
*(Explain what each product/segment actually is and why it matters to profitability)*

| Product / Segment / Vertical | Share of Revenue | What It Is & End Use (Plain English) | Margin / Strategic Role |
| :--- | :--- | :--- | :--- |

---
### 3. Operating Assets, Plants / Branches & Scale
* **Total Scale:** [Total Capacity / Headcount / Branches / Beds / Stores] | **Utilization / Occupancy:** [%]

*(Leave a blank line before this table; DROP the Revenue/EBIT column if not disclosed in sources)*

| Unit / Plant / Division | Location / Scope | Main Products / Services | Capacity / Scale | Latest Revenue & EBIT |
| :--- | :--- | :--- | :--- | :--- |

---
### 4. Customers, End Markets & Geography
* **Geography Split:** Domestic [X%] | Export [Y%] (mention key export countries if disclosed)
* **Customer Profile & Concentration:** [B2B / B2C / Govt split; top customer(s) % share if disclosed]
* **End-User Industries:** [Industries that drive demand for this company]
* **Order Book / Contract Nature (if applicable):** [Spot vs. long-term contracts, repeat business, order book size]

---
### 5. Raw Materials, Unit Economics & Pricing Power
* **Unit Economics:** [Key per-unit realization, cost, or margin metric — e.g., EBITDA/tonne, NSR/tonne, ARPOB, NIM — and latest trend]
* **Top Input / Cost Drivers:** [Raw materials, employee cost, or cost of funds + latest price/cost trend]
* **Backward / Forward Integration:** [Captive mines, power, in-house APIs, or supplier dependence]
* **Pricing Power:** [Pass-through clauses, brand/patent pricing, or commodity/market-linked]
* **Working Capital & Cash Quality:** [Receivables, inventory cycle, cash conversion reality]

---
### 6. Competitive Landscape & Moat Reality
* **Key Listed / Global Competitors:** [3–5 direct rivals]
* **Why Customers Choose This Company:** [Cost leadership, switching costs, scale, distribution, approvals, or brand]
* **Where Competitors Are Stronger:** [Honest assessment of competitive weaknesses]

---
### 7. Upcoming Projects, Capex & Growth Pipeline

| Project / Expansion / New Product | Capex / Size (₹ Cr) | Target Date | Status | Expected Impact (Quantify Output vs. Total Base) |
| :--- | :--- | :--- | :--- | :--- |

---
### 8. Management "Walk-the-Talk" Credibility Check
*(Cross-check older concall / Annual Report promises against latest actual execution)*

| Past Guidance / Promise | Latest Actual Reality | Verdict |
| :--- | :--- | :--- |

---
### 9. Bull vs. Bear (Devil's Advocate) & Red Flags
**🟢 Bull Case (How it compounds over 2–3 years):**
* [Point 1]
* [Point 2]
* [Point 3]

**🔴 Bear Case (How an investor can lose money):**
* [Point 1]
* [Point 2]
* [Point 3]

**⚠️ Key Red Flags & Delays (Max 5):**
* 🔴 **[Precise Category]:** [Fact + citation]
* 🟡 **[Precise Category]:** [Fact + citation]

---
### 10. Recent News (Last 30 Days) & What to Track Next Quarter
* **Material Recent Developments:** [2–4 crisp bullets from recent announcements/news, or "No major material news in last 30 days."]
1. **Bullish Trigger:** [Specific metric/event that strengthens the thesis]
2. **Bearish Trigger:** [Specific metric/event that breaks the thesis]
3. **Key Upcoming Event:** [Commissioning, regulatory audit, rate/wage cycle, order award, or funding event]
"""


# ==============================================================================
# MARKDOWN POST-PROCESSOR (FIXES BROKEN TABLES & DROPS EMPTY COLUMNS)
# ==============================================================================
def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c) for c in cells)


def _split_table_row(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_empty_cell(val: str) -> bool:
    cleaned = re.sub(r"\[[^\]]*\]", "", val).strip()
    return cleaned in ("", "—", "-", "--", "–", "N/A", "n/a", "NA", "Not disclosed")


def clean_markdown_report(md_text: str) -> str:
    """
    1. Guarantees a blank line before and after every Markdown table so Streamlit never collapses it into a bullet.
    2. Automatically drops any table column where >70% of data rows are empty or '—'.
    """
    if not md_text:
        return md_text

    lines = md_text.splitlines()
    out = []
    i = 0
    n = len(lines)

    while i < n:
        if i + 1 < n and "|" in lines[i] and _is_table_sep(lines[i + 1]):
            if out and out[-1].strip() != "":
                out.append("")

            header = _split_table_row(lines[i])
            sep = _split_table_row(lines[i + 1])
            data_rows = []
            j = i + 2
            while j < n and "|" in lines[j] and lines[j].strip().startswith("|"):
                data_rows.append(_split_table_row(lines[j]))
                j += 1

            num_cols = len(header)
            sep = (sep + [":---"] * num_cols)[:num_cols]
            norm_rows = [(r + ["—"] * num_cols)[:num_cols] for r in data_rows]

            keep_idxs = []
            for c in range(num_cols):
                if c == 0 or not norm_rows:
                    keep_idxs.append(c)
                else:
                    empty_cnt = sum(1 for r in norm_rows if _is_empty_cell(r[c]))
                    if (empty_cnt / len(norm_rows)) <= 0.70:
                        keep_idxs.append(c)

            out.append("| " + " | ".join(header[c] for c in keep_idxs) + " |")
            out.append("| " + " | ".join(sep[c] for c in keep_idxs) + " |")
            for r in norm_rows:
                out.append("| " + " | ".join(r[c] for c in keep_idxs) + " |")

            if j < n and lines[j].strip() != "":
                out.append("")
            i = j
        else:
            out.append(lines[i])
            i += 1

    return "\n".join(out)


# ==============================================================================
# HELPER FUNCTIONS: PARSING & DATA EXTRACTION
# ==============================================================================
def clean_number(val: str):
    if not val:
        return None
    s = str(val).replace(",", "").replace("₹", "").replace("%", "").replace("Cr.", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group(0)) if m else None


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|\n\r\t]+', "_", name).strip("_ ")
    return re.sub(r"_+", "_", name)[:80]


def get_api_key() -> str:
    candidates = []
    try:
        if "GEMINI_API_KEY" in st.secrets:
            candidates.append(st.secrets["GEMINI_API_KEY"])
        elif "GOOGLE_API_KEY" in st.secrets:
            candidates.append(st.secrets["GOOGLE_API_KEY"])
    except Exception:
        pass

    for env_var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(env_var):
            candidates.append(os.environ[env_var])

    for raw in candidates:
        m = re.search(r"AIza[0-9A-Za-z_\-]{20,}", str(raw))
        if m:
            return m.group(0)
        if isinstance(raw, str) and raw.strip():
            return raw.strip().strip('"').strip("'")
    return ""


@st.cache_data(ttl=1800, show_spinner=False)
def search_screener_companies(query: str):
    r = requests.get(
        f"https://www.screener.in/api/company/search/?q={quote_plus(query)}",
        headers=HEADERS,
        timeout=(5, 10),
    )
    r.raise_for_status()
    return [x for x in r.json() if x.get("url", "").startswith("/company/")]


def parse_html_table(table_tag) -> pd.DataFrame:
    if not table_tag:
        return pd.DataFrame()
    headers = [th.get_text(" ", strip=True) for th in table_tag.find_all("th")]
    rows = []
    for tr in table_tag.find_all("tr"):
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if tds:
            rows.append(tds)
    if not rows:
        return pd.DataFrame()
    max_cols = max(len(r) for r in rows)
    if len(headers) < max_cols:
        headers = headers + [f"Col_{i}" for i in range(len(headers), max_cols)]
    norm_rows = [r + [""] * (max_cols - len(r)) for r in rows]
    df = pd.DataFrame(norm_rows, columns=headers[:max_cols])
    if df.columns[0] == "":
        df = df.rename(columns={"": "Metric"})
    return df


def extract_row_series(df: pd.DataFrame, keyword: str):
    if df.empty:
        return []
    first_col = df.columns[0]
    mask = df[first_col].astype(str).str.lower().str.contains(keyword.lower(), regex=False)
    matched = df[mask]
    if matched.empty:
        return []
    row = matched.iloc[0]
    vals = []
    for col in df.columns[1:]:
        if "ttm" in str(col).lower():
            continue
        v = clean_number(row[col])
        if v is not None:
            vals.append((str(col), v))
    return vals


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_screener_snapshot(company_url: str):
    page_url = urljoin("https://www.screener.in", company_url)
    r = requests.get(page_url, headers=HEADERS, timeout=(5, 15))
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    nse_symbol = ""
    bse_code = ""
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "nseindia.com" in href and "symbol=" in href:
            m = re.search(r"symbol=([A-Za-z0-9&\-]+)", href)
            if m:
                nse_symbol = m.group(1).upper()
        elif "bseindia.com" in href:
            m = re.search(r"/(\d{6})/?", href)
            if m:
                bse_code = m.group(1)

    warehouse_id = ""
    info_div = soup.find("div", attrs={"data-warehouse-id": True})
    if info_div:
        warehouse_id = info_div.get("data-warehouse-id", "")

    ratios = {}
    ratios_ul = soup.find("ul", id="top-ratios")
    if ratios_ul:
        for li in ratios_ul.find_all("li"):
            name_el = li.find("span", class_="name")
            val_el = li.find("span", class_="nowrap value") or li.find("span", class_="value")
            if name_el and val_el:
                ratios[name_el.get_text(" ", strip=True)] = val_el.get_text(" ", strip=True)

    about_div = soup.find("div", class_=re.compile("company-profile|about"))
    about_text = about_div.get_text(" ", strip=True)[:1000] if about_div else ""

    growth = {}
    for tbl in soup.find_all("table", class_="ranges-table"):
        th = tbl.find("th")
        if not th:
            continue
        title = th.get_text(" ", strip=True)
        g_map = {}
        for tr in tbl.find_all("tr")[1:]:
            tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(tds) >= 2:
                g_map[tds[0].rstrip(":")] = tds[1]
        growth[title] = g_map

    pnl_sec = soup.find("section", id="profit-loss")
    bs_sec = soup.find("section", id="balance-sheet")
    cf_sec = soup.find("section", id="cash-flow")
    rat_sec = soup.find("section", id="ratios")
    sh_sec = soup.find("section", id="shareholding")

    pnl_df = parse_html_table(pnl_sec.find("table") if pnl_sec else None)
    bs_df = parse_html_table(bs_sec.find("table") if bs_sec else None)
    cf_df = parse_html_table(cf_sec.find("table") if cf_sec else None)
    rat_df = parse_html_table(rat_sec.find("table") if rat_sec else None)
    sh_df = parse_html_table(sh_sec.find("table") if sh_sec else None)

    peers_df = pd.DataFrame()
    if warehouse_id:
        try:
            pr = requests.get(
                f"https://www.screener.in/api/company/{warehouse_id}/peers/",
                headers=HEADERS,
                timeout=(4, 8),
            )
            if pr.status_code == 200:
                p_soup = BeautifulSoup(pr.text, "html.parser")
                peers_df = parse_html_table(p_soup.find("table"))
        except Exception:
            pass

    doc_links = {"AR": [], "CR": [], "Concall": [], "PPT": [], "ANN": []}
    docs = soup.find("section", id="documents")
    if docs:
        ar_box = docs.find("div", class_=re.compile("annual-reports"))
        if ar_box:
            for a in ar_box.find_all("a", href=True)[:2]:
                doc_links["AR"].append((a.get_text(" ", strip=True), urljoin(page_url, a["href"])))

        cr_box = docs.find("div", class_=re.compile("credit-ratings"))
        if cr_box:
            for a in cr_box.find_all("a", href=True)[:2]:
                doc_links["CR"].append((a.get_text(" ", strip=True), urljoin(page_url, a["href"])))

        concall_box = docs.find("div", class_=re.compile("concalls"))
        if concall_box:
            for row in concall_box.find_all("li"):
                d_div = row.find("div", class_=re.compile("ink-600|nowrap"))
                period = d_div.get_text(" ", strip=True) if d_div else "Latest"
                for a in row.find_all("a", href=True):
                    txt = a.get_text(" ", strip=True).lower()
                    href = urljoin(page_url, a["href"])
                    if "transcript" in txt:
                        doc_links["Concall"].append((period, href))
                    elif "ppt" in txt:
                        doc_links["PPT"].append((period, href))

    ann_box = soup.find("div", id="company-announcements-tab") or soup.find("div", class_=re.compile("announcements"))
    if ann_box:
        for a in ann_box.find_all("a", href=True):
            href = urljoin(page_url, a["href"])
            if "bseindia.com" in href or "nseindia.com" in href or href.lower().endswith(".pdf"):
                doc_links["ANN"].append((a.get_text(" ", strip=True)[:60], href))
            if len(doc_links["ANN"]) >= 5:
                break

    return {
        "page_url": page_url,
        "nse_symbol": nse_symbol,
        "bse_code": bse_code,
        "ratios": ratios,
        "about": about_text,
        "growth": growth,
        "pnl_df": pnl_df,
        "bs_df": bs_df,
        "cf_df": cf_df,
        "rat_df": rat_df,
        "sh_df": sh_df,
        "peers_df": peers_df,
        "doc_links": doc_links,
    }


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_recent_news(company_name: str, max_items: int = 8):
    q = quote_plus(f'"{company_name}" stock OR results OR order OR plant OR SEBI when:30d')
    url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    items = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=(4, 8))
        r.raise_for_status()
        root = ET.fromstring(r.content)
        for item in root.findall(".//item")[:max_items]:
            title = item.findtext("title", "").strip()
            pub = item.findtext("pubDate", "").strip()
            link = item.findtext("link", "").strip()
            if title:
                items.append({"title": title, "date": pub[:16], "link": link})
    except Exception:
        pass
    return items


# ==============================================================================
# FORENSIC AUDIT & 100-POINT BUSINESS SCORECARD (DETERMINISTIC MATH)
# ==============================================================================
def compute_forensics_and_score(data: dict):
    ratios = data["ratios"]
    growth = data["growth"]
    pnl_df = data["pnl_df"]
    bs_df = data["bs_df"]
    cf_df = data["cf_df"]
    rat_df = data["rat_df"]
    sh_df = data["sh_df"]
    peers_df = data["peers_df"]

    pe = clean_number(ratios.get("Stock P/E"))
    roce = clean_number(ratios.get("ROCE"))
    roe = clean_number(ratios.get("ROE"))
    sales_3y = clean_number(growth.get("Compounded Sales Growth", {}).get("3 Years"))
    profit_3y = clean_number(growth.get("Compounded Profit Growth", {}).get("3 Years"))

    pat_series = extract_row_series(pnl_df, "Net Profit")
    cfo_series = extract_row_series(cf_df, "Cash from Operating Activity")
    cfo_pat_3y, cfo_pat_5y = None, None
    if len(pat_series) >= 3 and len(cfo_series) >= 3:
        pat_3 = sum(v for _, v in pat_series[-3:])
        cfo_3 = sum(v for _, v in cfo_series[-3:])
        if pat_3 > 0:
            cfo_pat_3y = round(cfo_3 / pat_3, 2)
    if len(pat_series) >= 5 and len(cfo_series) >= 5:
        pat_5 = sum(v for _, v in pat_series[-5:])
        cfo_5 = sum(v for _, v in cfo_series[-5:])
        if pat_5 > 0:
            cfo_pat_5y = round(cfo_5 / pat_5, 2)

    borrowings = extract_row_series(bs_df, "Borrowings")
    equity_cap = extract_row_series(bs_df, "Equity Capital")
    reserves = extract_row_series(bs_df, "Reserves")
    d_to_e = None
    if borrowings and equity_cap and reserves:
        net_worth = equity_cap[-1][1] + reserves[-1][1]
        if net_worth > 0:
            d_to_e = round(borrowings[-1][1] / net_worth, 2)

    debtor_days = extract_row_series(rat_df, "Debtor Days")
    inv_days = extract_row_series(rat_df, "Inventory Days")
    ccc_days = extract_row_series(rat_df, "Cash Conversion Cycle")

    prom = extract_row_series(sh_df, "Promoters")
    fiis = extract_row_series(sh_df, "FIIs")
    diis = extract_row_series(sh_df, "DIIs")
    pub = extract_row_series(sh_df, "Public")

    latest_sh = {
        "Promoters": f"{prom[-1][1]:.2f}%" if prom else "—",
        "FIIs": f"{fiis[-1][1]:.2f}%" if fiis else "—",
        "DIIs": f"{diis[-1][1]:.2f}%" if diis else "—",
        "Public": f"{pub[-1][1]:.2f}%" if pub else "—",
    }

    prom_delta = round(prom[-1][1] - prom[-4][1], 2) if len(prom) >= 4 else None
    inst_delta = None
    if len(fiis) >= 4 and len(diis) >= 4:
        inst_delta = round((fiis[-1][1] + diis[-1][1]) - (fiis[-4][1] + diis[-4][1]), 2)

    peer_median_pe = None
    if not peers_df.empty:
        pe_cols = [c for c in peers_df.columns if "p/e" in c.lower()]
        if pe_cols:
            vals = [clean_number(x) for x in peers_df[pe_cols[0]]]
            vals = [v for v in vals if v is not None and 0 < v < 200]
            if vals:
                peer_median_pe = round(float(pd.Series(vals).median()), 1)

    peg = round(pe / profit_3y, 2) if (pe and profit_3y and profit_3y > 0) else None

    score_breakdown = {}
    p_score = 0
    if roce is not None:
        p_score += 15 if roce >= 20 else (11 if roce >= 14 else (6 if roce >= 9 else 2))
    if roe is not None:
        p_score += 10 if roe >= 18 else (7 if roe >= 12 else (4 if roe >= 8 else 1))
    score_breakdown["Profitability (ROCE/ROE)"] = (p_score, 25)

    f_score = 0
    if cfo_pat_3y is not None:
        f_score += 15 if cfo_pat_3y >= 0.9 else (11 if cfo_pat_3y >= 0.7 else (5 if cfo_pat_3y >= 0.4 else 1))
    else:
        f_score += 7
    if d_to_e is not None:
        f_score += 10 if d_to_e <= 0.3 else (7 if d_to_e <= 0.8 else (4 if d_to_e <= 1.5 else 1))
    else:
        f_score += 5
    score_breakdown["Forensics & Balance Sheet"] = (f_score, 25)

    g_score = 0
    if sales_3y is not None:
        g_score += 10 if sales_3y >= 15 else (7 if sales_3y >= 10 else (4 if sales_3y >= 5 else 1))
    if profit_3y is not None:
        g_score += 10 if profit_3y >= 20 else (7 if profit_3y >= 12 else (4 if profit_3y >= 5 else 1))
    score_breakdown["3Y Growth Consistency"] = (g_score, 20)

    v_score = 0
    if pe is not None and peer_median_pe:
        ratio = pe / peer_median_pe
        v_score += 12 if ratio <= 0.85 else (9 if ratio <= 1.1 else (5 if ratio <= 1.35 else 2))
    elif pe is not None:
        v_score += 10 if pe <= 20 else (7 if pe <= 35 else 3)
    if peg is not None:
        v_score += 8 if peg <= 1.0 else (6 if peg <= 1.5 else (3 if peg <= 2.2 else 1))
    else:
        v_score += 4
    score_breakdown["Valuation Comfort"] = (v_score, 20)

    s_score = 5
    if prom_delta is not None:
        s_score += 2 if prom_delta >= 0 else (-2 if prom_delta <= -2 else 0)
    if inst_delta is not None:
        s_score += 3 if inst_delta >= 1.0 else (1 if inst_delta >= 0 else -1)
    s_score = max(0, min(10, s_score))
    score_breakdown["Smart Money (Promoter/Inst)"] = (s_score, 10)

    total_score = sum(v[0] for v in score_breakdown.values())
    if total_score >= 75:
        verdict = "🟢 High Fundamental Quality"
    elif total_score >= 55:
        verdict = "🟡 Solid / Selective Watch"
    else:
        verdict = "🔴 Weak Forensics or Expensive — Caution"

    return {
        "total_score": total_score,
        "verdict": verdict,
        "breakdown": score_breakdown,
        "cfo_pat_3y": cfo_pat_3y,
        "cfo_pat_5y": cfo_pat_5y,
        "d_to_e": d_to_e,
        "peg": peg,
        "peer_median_pe": peer_median_pe,
        "debtor_days": debtor_days,
        "inv_days": inv_days,
        "ccc_days": ccc_days,
        "latest_sh": latest_sh,
        "prom_delta": prom_delta,
        "inst_delta": inst_delta,
        "sales_3y": sales_3y,
        "profit_3y": profit_3y,
    }


# ==============================================================================
# FAST PARALLEL PDF DOWNLOADER & STREAMING GEMINI ENGINE (AUTO-FALLBACK)
# ==============================================================================
def download_single_pdf(fname: str, url: str, tmpdir: str, referer: str, max_mb: float = 20.0):
    req_headers = HEADERS.copy()
    req_headers["Referer"] = referer
    save_path = os.path.join(tmpdir, fname)
    start = time.time()
    max_bytes = int(max_mb * 1024 * 1024)
    try:
        resp = requests.get(url, headers=req_headers, timeout=(5, 10), stream=True, allow_redirects=True)
        resp.raise_for_status()
        chunks = resp.iter_content(chunk_size=16384)
        first_chunk = next(chunks, b"")
        ctype = resp.headers.get("Content-Type", "").lower()
        if not (first_chunk.startswith(b"%PDF") or "pdf" in ctype):
            return None
        total_bytes = len(first_chunk)
        with open(save_path, "wb") as f:
            f.write(first_chunk)
            for chunk in chunks:
                if time.time() - start > 12:
                    return None
                if chunk:
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        return None
                    f.write(chunk)
        if total_bytes > 1024:
            return (fname, save_path, total_bytes / (1024 * 1024))
    except Exception:
        return None
    return None


def get_file_state(file_obj) -> str:
    state = getattr(file_obj, "state", "")
    return state.name if hasattr(state, "name") else str(state)


def generate_business_report_streaming(
    company_name: str,
    data: dict,
    news_items: list,
    forensics: dict,
    api_key: str,
    selected_model: str,
    include_ar: bool,
    n_concalls: int,
    n_ppts: int,
    status_box,
    stream_placeholder,
):
    links = data["doc_links"]
    page_url = data["page_url"]

    with tempfile.TemporaryDirectory() as tmpdir:
        to_fetch = []
        if include_ar and links["AR"]:
            lbl, u = links["AR"][0]
            to_fetch.append((f"AR_{sanitize_filename(lbl)}.pdf", u, 25.0))
        if links["CR"]:
            lbl, u = links["CR"][0]
            to_fetch.append((f"CR_{sanitize_filename(lbl)}.pdf", u, 8.0))
        for i, (period, u) in enumerate(links["Concall"][:n_concalls], 1):
            to_fetch.append((f"Concall_{sanitize_filename(period)}_{i}.pdf", u, 8.0))
        for i, (period, u) in enumerate(links["PPT"][:n_ppts], 1):
            to_fetch.append((f"PPT_{sanitize_filename(period)}_{i}.pdf", u, 12.0))
        for i, (lbl, u) in enumerate(links["ANN"][:2], 1):
            ann_cap = 15.0 if include_ar else 4.0
            if not include_ar and "annual report" in lbl.lower():
                continue
            to_fetch.append((f"ANN_{i}_{sanitize_filename(lbl)[:35]}.pdf", u, ann_cap))

        downloaded = []
        status_box.write(f"📥 Fetching {len(to_fetch)} official filings in parallel...")
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(download_single_pdf, fn, u, tmpdir, page_url, cap) for fn, u, cap in to_fetch]
            for fut in as_completed(futures):
                res = fut.result()
                if res:
                    downloaded.append(res)
                    status_box.write(f"  ✅ {res[0]} ({res[2]:.1f} MB)")

        news_block = "\n".join([f"- [{n['date']}] {n['title']}" for n in news_items]) or "No major headlines found."
        pnl_preview = data["pnl_df"].tail(6).to_string(index=False) if not data["pnl_df"].empty else ""
        sh = forensics["latest_sh"]
        context_text = (
            f"COMPANY: {company_name}\n"
            f"ABOUT: {data['about']}\n"
            f"OWNERSHIP (LATEST QUARTER): Promoters={sh['Promoters']}, FIIs={sh['FIIs']}, "
            f"DIIs={sh['DIIs']}, Public={sh['Public']} | "
            f"4Q Promoter Change={forensics['prom_delta']}%, 4Q FII+DII Change={forensics['inst_delta']}%\n"
            f"SCREENER RATIOS: {data['ratios']}\n"
            f"GROWTH: {data['growth']}\n"
            f"FORENSICS: 3Y CFO/PAT={forensics['cfo_pat_3y']}, 5Y CFO/PAT={forensics['cfo_pat_5y']}, "
            f"D/E={forensics['d_to_e']}, Peer Median P/E={forensics['peer_median_pe']}, PEG={forensics['peg']}\n"
            f"P&L SNAPSHOT:\n{pnl_preview}\n"
            f"RECENT NEWS (LAST 30 DAYS):\n{news_block}\n"
        )

        client = genai.Client(api_key=api_key)
        uploaded = []
        ready_files = []
        used_sources = []

        try:
            if downloaded:
                status_box.write(f"☁️ Uploading {len(downloaded)} PDFs to Gemini...")
                for fname, fpath, _ in downloaded:
                    uploaded.append(client.files.upload(file=fpath))
                    used_sources.append(fname)

                status_box.write("⚙️ Processing PDFs...")
                for f in uploaded:
                    cur = f
                    wait_s = 0
                    while "PROCESSING" in get_file_state(cur).upper() and wait_s < 30:
                        time.sleep(2)
                        wait_s += 2
                        cur = client.files.get(name=cur.name)
                    if "FAILED" not in get_file_state(cur).upper():
                        ready_files.append(cur)

            models_to_try = [selected_model] + [m for m in MODEL_OPTIONS if m != selected_model]

            if ready_files:
                contents = ready_files + [context_text, BUSINESS_DOSSIER_PROMPT]
                cfg = None
            else:
                status_box.write("🌐 Using Screener Data + Live Google Search Grounding...")
                used_sources.append("Screener.in + Live Google Search Grounding")
                contents = [context_text, BUSINESS_DOSSIER_PROMPT]
                cfg = types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())])

            last_err = None
            for m_name in models_to_try:
                try:
                    status_box.write(f"🧠 Streaming Complete Business Dossier with **{m_name}**...")
                    full_text = ""
                    stream = client.models.generate_content_stream(
                        model=m_name,
                        contents=contents,
                        config=cfg,
                    )
                    for chunk in stream:
                        txt = getattr(chunk, "text", None)
                        if txt:
                            full_text += txt
                            stream_placeholder.markdown(clean_markdown_report(full_text) + " ▌")
                    if full_text.strip():
                        cleaned_final = clean_markdown_report(full_text)
                        stream_placeholder.markdown(cleaned_final)
                        return cleaned_final, used_sources, m_name
                except Exception as e:
                    last_err = e
                    err_str = str(e)
                    if any(code in err_str for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "404")):
                        status_box.write(f"⚠️ {m_name} busy/unavailable — switching automatically to next model...")
                        continue
                    raise

            raise RuntimeError(f"All models failed. Last error: {last_err}")
        finally:
            for f in uploaded:
                try:
                    client.files.delete(name=f.name)
                except Exception:
                    pass


# ==============================================================================
# OPTIONAL TECHNICALS ENGINE (LOADED ONLY WHEN USER TOGGLES IT ON)
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def fetch_technicals(nse_symbol: str):
    import yfinance as yf

    ticker = f"{nse_symbol}.NS"
    hist = yf.download(ticker, period="1y", interval="1d", progress=False, auto_adjust=True)
    nifty = yf.download("^NSEI", period="1y", interval="1d", progress=False, auto_adjust=True)
    if hist.empty:
        return None

    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)
    if not nifty.empty and isinstance(nifty.columns, pd.MultiIndex):
        nifty.columns = nifty.columns.get_level_values(0)

    close = hist["Close"].dropna()
    hist["DMA50"] = close.rolling(50).mean()
    hist["DMA200"] = close.rolling(200).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = (100 - (100 / (1 + rs))).iloc[-1]

    cmp_price = float(close.iloc[-1])
    dma50 = float(hist["DMA50"].iloc[-1]) if pd.notna(hist["DMA50"].iloc[-1]) else None
    dma200 = float(hist["DMA200"].iloc[-1]) if pd.notna(hist["DMA200"].iloc[-1]) else None
    high_52w = float(close.max())
    pct_from_high = round(((cmp_price - high_52w) / high_52w) * 100, 1)

    rs_6m = None
    if not nifty.empty and len(close) > 120 and len(nifty["Close"]) > 120:
        s_ret = (close.iloc[-1] / close.iloc[-120] - 1) * 100
        n_ret = (nifty["Close"].iloc[-1] / nifty["Close"].iloc[-120] - 1) * 100
        rs_6m = round(float(s_ret - n_ret), 1)

    if rsi < 35:
        zone = "🟢 Oversold / Bounce Watch (RSI < 35)"
    elif dma200 and abs(cmp_price - dma200) / dma200 <= 0.05:
        zone = "🟢 Near 200-DMA Support Zone"
    elif dma200 and cmp_price > dma200 * 1.25:
        zone = "🟡 Extended (>25% above 200-DMA — Wait for Dip)"
    elif dma50 and dma200 and cmp_price > dma50 > dma200:
        zone = "🟢 Healthy Uptrend"
    else:
        zone = "🟡 Consolidation / Below Key Averages"

    return {
        "hist": hist,
        "cmp": round(cmp_price, 2),
        "dma50": round(dma50, 2) if dma50 else None,
        "dma200": round(dma200, 2) if dma200 else None,
        "rsi": round(float(rsi), 1) if pd.notna(rsi) else None,
        "pct_from_high": pct_from_high,
        "rs_6m": rs_6m,
        "zone": zone,
    }


# ==============================================================================
# SIDEBAR CONTROLS
# ==============================================================================
st.sidebar.title("📊 Business Research")
search_query = st.sidebar.text_input("Search Indian Company", value="SAIL", placeholder="e.g. Bajaj Finance, SAIL, Narayana")

matches = []
if search_query.strip():
    try:
        matches = search_screener_companies(search_query.strip())
    except Exception as e:
        st.sidebar.error(f"Screener search failed: {e}")

selected_company = None
if matches:
    names = [m["name"] for m in matches[:10]]
    chosen_name = st.sidebar.selectbox("Select Exact Company", names)
    selected_company = next(m for m in matches if m["name"] == chosen_name)
else:
    st.sidebar.info("Type a company name above to search Screener.in.")

st.sidebar.divider()
st.sidebar.subheader("Report Depth & Speed")
mode = st.sidebar.radio(
    "Research Mode",
    ["Quick (~15s: Concall + PPT + CR + News)", "Deep Dive (~40s: Adds Annual Report)"],
    index=0,
)
include_ar = mode.startswith("Deep")
n_concalls = st.sidebar.slider("Concall Transcripts", 1, 3, 1)
n_ppts = st.sidebar.slider("Investor Presentations", 1, 2, 1)
model_name = st.sidebar.selectbox("Gemini Model (Auto-Fallback ON)", MODEL_OPTIONS, index=0)

st.sidebar.divider()
enable_technicals = st.sidebar.toggle("Enable Technicals & Charts", value=False)

saved_key = get_api_key()
if not saved_key:
    api_key = st.sidebar.text_input("Gemini API Key (AIza...)", type="password")
else:
    api_key = saved_key
    st.sidebar.caption("🔑 Gemini API key loaded from Secrets.")


# ==============================================================================
# MAIN APP BODY
# ==============================================================================
if not selected_company:
    st.title("📊 Indian Equity Business Terminal")
    st.write("Search any NSE/BSE company in the left sidebar to explore its full business dossier, forensic financials, and peers.")
    st.stop()

comp_name = selected_company["name"]
with st.spinner(f"Loading Screener data & 30-day news for {comp_name}..."):
    data = fetch_screener_snapshot(selected_company["url"])
    news_items = fetch_recent_news(comp_name)
    forensics = compute_forensics_and_score(data)

st.title(f"{comp_name}")
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Current Price", data["ratios"].get("Current Price", "—"))
c2.metric("Market Cap", data["ratios"].get("Market Cap", "—"))
c3.metric("Stock P/E", data["ratios"].get("Stock P/E", "—"), f"Peer Med: {forensics['peer_median_pe'] or '—'}")
c4.metric("ROCE / ROE", f"{data['ratios'].get('ROCE', '—')} / {data['ratios'].get('ROE', '—')}")
c5.metric("Fundamental Score", f"{forensics['total_score']} / 100", forensics["verdict"].split(" ")[0])

tab_labels = [
    "📘 Business Deep-Dive Report",
    "🔍 Score, Forensics & Peers",
    "💬 Ask Analyst & Compare",
]
if enable_technicals:
    tab_labels.append("📈 Technicals & Entry Zone")

tabs = st.tabs(tab_labels)

# ------------------------------------------------------------------------------
# TAB 1: BUSINESS DEEP-DIVE REPORT
# ------------------------------------------------------------------------------
with tabs[0]:
    st.caption(
        f"Sources available on Screener: "
        f"AR ({len(data['doc_links']['AR'])}) · CR ({len(data['doc_links']['CR'])}) · "
        f"Concalls ({len(data['doc_links']['Concall'])}) · PPTs ({len(data['doc_links']['PPT'])}) · "
        f"Recent Announcements ({len(data['doc_links']['ANN'])}) · 30D News ({len(news_items)})"
    )

    report_key = f"report::{comp_name}"
    files_key = f"files::{comp_name}"
    model_used_key = f"model::{comp_name}"

    if st.button("🚀 Generate Complete Business Report", type="primary", width="stretch"):
        if not api_key:
            st.error("Please add GEMINI_API_KEY in Streamlit Secrets (or paste it in the sidebar).")
        else:
            status = st.status(f"Building Complete Business Dossier for {comp_name}...", expanded=True)
            stream_area = st.empty()
            try:
                report_md, used_files, used_model = generate_business_report_streaming(
                    company_name=comp_name,
                    data=data,
                    news_items=news_items,
                    forensics=forensics,
                    api_key=api_key,
                    selected_model=model_name,
                    include_ar=include_ar,
                    n_concalls=n_concalls,
                    n_ppts=n_ppts,
                    status_box=status,
                    stream_placeholder=stream_area,
                )
                st.session_state[report_key] = report_md
                st.session_state[files_key] = used_files
                st.session_state[model_used_key] = used_model
                status.update(label=f"✅ Complete Business Dossier Ready ({used_model})!", state="complete", expanded=False)
                stream_area.empty()
            except Exception as e:
                status.update(label="❌ Report generation failed", state="error")
                st.error(f"Error: {e}")

    if report_key in st.session_state:
        st.download_button(
            label="⬇️ Download Report (.md)",
            data=st.session_state[report_key],
            file_name=f"{sanitize_filename(comp_name)}_Business_Dossier.md",
            mime="text/markdown",
        )
        with st.expander(f"📄 Sources Used ({st.session_state.get(model_used_key, model_name)})", expanded=False):
            for fn in st.session_state.get(files_key, []):
                st.write(f"- `{fn}`")
        st.markdown(st.session_state[report_key])
    else:
        st.info("Tap **Generate Complete Business Report** above to read official exchange filings and build the full 10-section business breakdown.")
        if news_items:
            st.subheader("📰 Latest 30-Day Headlines (Instant Preview)")
            for item in news_items[:5]:
                st.markdown(f"- **[{item['date']}]** [{item['title']}]({item['link']})")

# ------------------------------------------------------------------------------
# TAB 2: SCORE, FORENSICS & PEERS
# ------------------------------------------------------------------------------
with tabs[1]:
    st.subheader(f"Fundamental & Forensic Scorecard: {forensics['total_score']} / 100 — {forensics['verdict']}")
    score_rows = [
        {"Pillar": k, "Score": v[0], "Max": v[1], "Score %": f"{round(v[0]/v[1]*100)}%"}
        for k, v in forensics["breakdown"].items()
    ]
    st.dataframe(pd.DataFrame(score_rows), width="stretch", hide_index=True)

    st.subheader("🔬 Forensic & Earnings Quality Audit")
    f1, f2, f3, f4 = st.columns(4)
    cfo3 = forensics["cfo_pat_3y"]
    cfo5 = forensics["cfo_pat_5y"]
    f1.metric("3Y CFO / PAT", f"{cfo3}x" if cfo3 is not None else "N/A", "🟢 Strong" if (cfo3 and cfo3 >= 0.8) else ("🔴 Weak" if (cfo3 and cfo3 < 0.6) else ""))
    f2.metric("5Y CFO / PAT", f"{cfo5}x" if cfo5 is not None else "N/A")
    f3.metric("Debt / Equity", f"{forensics['d_to_e']}x" if forensics["d_to_e"] is not None else "N/A")
    f4.metric("PEG Ratio (3Y)", f"{forensics['peg']}" if forensics["peg"] is not None else "N/A")

    st.subheader("🏛️ Smart Money — Shareholding Pattern")
    if not data["sh_df"].empty:
        st.dataframe(data["sh_df"], width="stretch", hide_index=True)
        sc1, sc2 = st.columns(2)
        sc1.metric("Promoter 4Q Change", f"{forensics['prom_delta']:+.2f}%" if forensics["prom_delta"] is not None else "N/A")
        sc2.metric("FII + DII 4Q Change", f"{forensics['inst_delta']:+.2f}%" if forensics["inst_delta"] is not None else "N/A")

    st.subheader("⚖️ Sector Peer Comparison")
    if not data["peers_df"].empty:
        st.dataframe(data["peers_df"], width="stretch", hide_index=True)
    else:
        st.caption("Peer table not available for this company.")

    with st.expander("📋 Working Capital & Efficiency Ratios (5–10Y)"):
        if not data["rat_df"].empty:
            st.dataframe(data["rat_df"], width="stretch", hide_index=True)

# ------------------------------------------------------------------------------
# TAB 3: ASK ANALYST & 2-STOCK COMPARATOR
# ------------------------------------------------------------------------------
with tabs[2]:
    st.subheader(f"💬 Ask a Follow-Up Question on {comp_name}")
    q_input = st.text_input("Ask anything about products, capex, debt, customers, or risks:", key="qa_input")
    if st.button("Ask Analyst"):
        if not api_key:
            st.error("Add GEMINI_API_KEY in Secrets or sidebar first.")
        elif not q_input.strip():
            st.warning("Type a question first.")
        else:
            base_context = st.session_state.get(f"report::{comp_name}", "")
            if not base_context:
                base_context = f"Screener Ratios: {data['ratios']}\nGrowth: {data['growth']}\nAbout: {data['about']}"
            with st.spinner("Thinking..."):
                client = genai.Client(api_key=api_key)
                ans = client.models.generate_content(
                    model=model_name,
                    contents=[
                        f"You are an equity analyst. Answer strictly using the context below for {comp_name}. "
                        f"If not in context, say 'Not disclosed in loaded report — generate the Deep Dive report first.'\n\n"
                        f"CONTEXT:\n{base_context}\n\nQUESTION: {q_input}"
                    ],
                )
                st.markdown(clean_markdown_report(ans.text))

    st.divider()
    st.subheader("⚖️ Side-by-Side 2-Stock Comparator (Instant, Zero AI)")
    comp2_query = st.text_input("Compare with another Indian company:", placeholder="e.g. Tata Steel, Jindal Steel")
    if comp2_query.strip():
        try:
            m2 = search_screener_companies(comp2_query.strip())
            if m2:
                c2_name = st.selectbox("Select 2nd Company", [x["name"] for x in m2[:6]], key="comp2_sel")
                c2_obj = next(x for x in m2 if x["name"] == c2_name)
                d2 = fetch_screener_snapshot(c2_obj["url"])
                f2_score = compute_forensics_and_score(d2)

                compare_rows = [
                    {"Metric": "Current Price", comp_name: data["ratios"].get("Current Price", "—"), c2_name: d2["ratios"].get("Current Price", "—")},
                    {"Metric": "Market Cap", comp_name: data["ratios"].get("Market Cap", "—"), c2_name: d2["ratios"].get("Market Cap", "—")},
                    {"Metric": "Stock P/E", comp_name: data["ratios"].get("Stock P/E", "—"), c2_name: d2["ratios"].get("Stock P/E", "—")},
                    {"Metric": "ROCE", comp_name: data["ratios"].get("ROCE", "—"), c2_name: d2["ratios"].get("ROCE", "—")},
                    {"Metric": "ROE", comp_name: data["ratios"].get("ROE", "—"), c2_name: d2["ratios"].get("ROE", "—")},
                    {"Metric": "3Y Sales CAGR", comp_name: f"{forensics['sales_3y']}%" if forensics["sales_3y"] is not None else "—", c2_name: f"{f2_score['sales_3y']}%" if f2_score["sales_3y"] is not None else "—"},
                    {"Metric": "3Y Profit CAGR", comp_name: f"{forensics['profit_3y']}%" if forensics["profit_3y"] is not None else "—", c2_name: f"{f2_score['profit_3y']}%" if f2_score["profit_3y"] is not None else "—"},
                    {"Metric": "3Y CFO / PAT", comp_name: f"{forensics['cfo_pat_3y']}x" if forensics["cfo_pat_3y"] is not None else "—", c2_name: f"{f2_score['cfo_pat_3y']}x" if f2_score["cfo_pat_3y"] is not None else "—"},
                    {"Metric": "Debt / Equity", comp_name: f"{forensics['d_to_e']}x" if forensics["d_to_e"] is not None else "—", c2_name: f"{f2_score['d_to_e']}x" if f2_score["d_to_e"] is not None else "—"},
                    {"Metric": "Fundamental Score", comp_name: f"{forensics['total_score']} / 100", c2_name: f"{f2_score['total_score']} / 100"},
                ]
                st.dataframe(pd.DataFrame(compare_rows), width="stretch", hide_index=True)
        except Exception as e:
            st.error(f"Could not compare: {e}")

# ------------------------------------------------------------------------------
# TAB 4: OPTIONAL TECHNICALS & ENTRY ZONE
# ------------------------------------------------------------------------------
if enable_technicals:
    with tabs[3]:
        nse_sym = data["nse_symbol"]
        if not nse_sym:
            st.warning("NSE symbol not detected on Screener for this stock.")
        else:
            with st.spinner(f"Fetching 1Y NSE chart for {nse_sym}.NS..."):
                tech = fetch_technicals(nse_sym)
            if not tech:
                st.warning(f"Could not fetch price history for {nse_sym}.NS.")
            else:
                st.subheader(f"Entry Timing Readout: {tech['zone']}")
                t1, t2, t3, t4, t5 = st.columns(5)
                t1.metric("NSE Price", f"₹{tech['cmp']}")
                t2.metric("50-DMA", f"₹{tech['dma50']}" if tech["dma50"] else "—")
                t3.metric("200-DMA", f"₹{tech['dma200']}" if tech["dma200"] else "—")
                t4.metric("14-Day RSI", f"{tech['rsi']}" if tech["rsi"] else "—")
                t5.metric("6M vs Nifty 50", f"{tech['rs_6m']:+.1f}%" if tech["rs_6m"] is not None else "—")

                import plotly.graph_objects as go
                df_h = tech["hist"]
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=df_h.index, y=df_h["Close"], name="Close", line=dict(width=2)))
                fig.add_trace(go.Scatter(x=df_h.index, y=df_h["DMA50"], name="50-DMA", line=dict(dash="dot")))
                fig.add_trace(go.Scatter(x=df_h.index, y=df_h["DMA200"], name="200-DMA", line=dict(dash="dash")))
                fig.update_layout(height=420, margin=dict(l=10, r=10, t=30, b=10), hovermode="x unified")
                st.plotly_chart(fig, width="stretch")
