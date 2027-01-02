"""Daily refresh. Python standard library only: no installs, no API keys.
If a source is down, the last good data stays in place."""
import csv, io, json, re, sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
RAW = "https://raw.githubusercontent.com/hiring-lab/"
SECTORS = f"{RAW}job_postings_tracker/master/US/job_postings_by_sector_US.csv"
TOTAL = f"{RAW}job_postings_tracker/master/US/aggregate_job_postings_US.csv"
AI = f"{RAW}ai-tracker/main/AI_posting.csv"
# Indeed's Sales and Legal fields are left out: they include retail and law office jobs, not just tech.
KEEP = {"Data & Analytics": "Data & Analytics", "IT Systems & Solutions": "IT Systems",
        "Project Management": "Project Management", "Software Development": "Software Development"}

# Add or remove news sources here: (name, RSS address)
FEEDS = [("Cybersecurity Dive", "https://www.cybersecuritydive.com/feeds/news/"),
         ("CIO Dive", "https://www.ciodive.com/feeds/news/"),
         ("CFO Dive", "https://www.cfodive.com/feeds/news/"),
         ("HR Dive", "https://www.hrdive.com/feeds/news/"),
         ("CyberScoop", "https://cyberscoop.com/feed/"),
         ("SaaStr", "https://www.saastr.com/feed/"),
         ("Indeed Hiring Lab", "https://hiringlab.indeed.com/feed/")]

# Headlines may link only to these sites. Each article is also checked for a paywall or sign-in; see locked().
# A new news source must be added here too. PCAOB and ISC2 stories are added by the monthly check.
FREE_SITES = {"cybersecuritydive.com", "ciodive.com", "cfodive.com", "hrdive.com", "cyberscoop.com", "fedscoop.com",
              "defensescoop.com", "statescoop.com", "edscoop.com", "saastr.com", "hiringlab.indeed.com",
              "hiringlab.org", "pcaobus.org", "isc2.org"}

# Which headlines belong to which role. Edit the words to tune the list.
ROLES = {
 "Cybersecurity": r"cyber|remediation|\bpatch|\bhack|breach(?! of contract)|ransomware|malware|vulnerab|zero.day|exploit|(?<!social )(?<!job )(?<!food )security|attacker|encryption",
 "Tech GRC": r"complian|regulat|\blaws?\b|governance|\brisks?\b|audit|privacy|framework|policy|rules?\b",
 "IT Audit": r"\baudit|internal controls?\b|\bSOX\b|Sarbanes|\bISACA\b|\bPCAOB\b|inspector general|\bGAO\b",
 "Data": r"\bdata\b(?! breach)|analytics|machine learning|\bAI\b|artificial intelligence",
 "Business Analyst": r"business analys|digital transformation|tech investments?|cost playbook|predictions|productivity|automation",
 "Tech Sales": r"\baccount executive|(?-i:\bAEs?\b|\bSDRs?\b|\bBDRs?\b)|\bquota\b|(?:tech|software|SaaS|B2B) sales|sales (?:team|rep|leader|hiring|job)|revenue leaders",
 "Sales Operations": r"sales op|revenue op|revops|\bCRM\b|salesforce|sales pipeline|revenue leaders|go.to.market|\bGTM\b|customer relationships",
 "Sales Engineering": r"sales engineer|solutions? (?:engineer|architect|consultant)|pre.?sales|forward.deployed",
}
WORK = r"\bjobs?\b|hiring|\bhires?\b|workforce|skill|talent|layoff|unemploy|labor market|job postings|career|certificat|training|salar|wages?\b|recruit|employment (?:data|growth)"
KEYTECH = r"\bAI\b|\b[Tt]ech|\bIT\b|[Cc]yber|[Dd]ata|[Ss]oftware|[Dd]igital|[Ss]uper.?[Ii]ntelligence"

# AI headlines feed the "AI Risks" section. Risk words send a headline to the risk list.
AI_NEWS = r"\bAI\b|super.?intelligence|artificial intelligence|\bagentic\b|chatbot|deepfake|\bLLMs?\b|OpenAI|Anthropic|\bGemini\b"
AI_RISK = (r"risk|attack|\bhack|breach|steal|stole|theft|scam|fraud|deepfake|lawsuit|\bsue[sd]?\b|layoff|job cuts|warn|threat|"
           r"exploit|vulnerab|leak|rogue|malicious|abuse|harm|outcry|\bdebt\b|fail|danger|going after|made off|bias|misuse|outage")

def ai_kind(title):
    if not re.search(AI_NEWS, title, re.I):
        return None
    return "risk" if re.search(AI_RISK, title, re.I) else "update"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; daily news reader)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def rows(url):
    return csv.DictReader(io.StringIO(get(url).decode("utf-8-sig")))

def market():
    sec = {v: {} for v in KEEP.values()}
    for r in rows(SECTORS):
        if r["variable"] == "total postings" and r["display_name"] in KEEP:
            sec[KEEP[r["display_name"]]][r["date"]] = float(r["indeed_job_postings_index"])
    allp = {r["date"]: float(r["indeed_job_postings_index_SA"]) for r in rows(TOTAL)
            if r["variable"] == "total postings" and r["indeed_job_postings_index_SA"]}
    sec = {k: v for k, v in sec.items() if v}
    if not sec:
        raise ValueError("no sectors matched; Indeed may have renamed them")
    days = sorted(set(allp).intersection(*sec.values()))
    days = days[::-1][::7][::-1]                       # one point a week, ending on the newest day
    ai = {}
    for r in rows(AI):
        if r["jobcountry"] == "US" and r["AI_share_postings"]:
            ai[r["date"][:7]] = (r["date"], round(float(r["AI_share_postings"]), 2))   # last day of each month
    return {"dates": days, "all": [round(allp[d], 1) for d in days],
            "sectors": {k: [round(v[d], 1) for d in days] for k, v in sec.items()},
            "ai": [list(v) for _, v in sorted(ai.items())]}

BLS_HIRES = "https://api.bls.gov/publicAPI/v1/timeseries/data/JTS000000000000000HIR"
HIRES_FEB_2020 = 3.9      # official hires rate, February 2020

def compare(m):
    """Refresh the numbers that have free data feeds. The page works out the label,
    and shows "Needs Review" if a new number changes how the sources compare."""
    path = DATA / "compare.json"
    c = json.loads(path.read_text("utf-8"))
    nice = lambda d: datetime.fromisoformat(d).strftime("%B %d, %Y").replace(" 0", " ")
    year = lambda v: round((v[-1] / v[-53] - 1) * 100)
    new = {"indeed_all": (round(m["all"][-1] - 100), nice(m["dates"][-1])),
           "indeed_ai": (round((m["ai"][-1][1] / m["ai"][-13][1] - 1) * 100),
                         datetime.fromisoformat(m["ai"][-1][0]).strftime("%B %Y"))}
    if "Software Development" in m["sectors"]:
        new["indeed_software"] = (year(m["sectors"]["Software Development"]), nice(m["dates"][-1]))
    try:
        d = json.loads(get(BLS_HIRES))["Results"]["series"][0]["data"][0]
        new["bls_hires"] = (round((float(d["value"]) / HIRES_FEB_2020 - 1) * 100), f'{d["periodName"]} {d["year"]}')
        print("BLS hires: updated")
    except Exception as e:
        print("BLS hires: kept old copy -", e)
    for s in c["stats"]:
        for r in s["rows"]:
            if r.get("auto") in new:
                r["value"], r["date"] = new[r["auto"]]
    path.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")

def tag(title, source=""):
    """Return (roles, score) or None if the headline is off topic."""
    work = re.search(WORK, title, re.I)
    tech = re.search(KEYTECH, title)                   # case matters: "IT", not "it"
    roles = [k for k, p in ROLES.items() if re.search(p, title, re.I)]
    if not re.search(KEYTECH + r"|security|hack|breach|encryption", title):
        roles = [k for k in roles if k not in ("Tech GRC", "IT Audit")]   # technology only, not general law or accounting
    if work and (tech or source == "Indeed Hiring Lab"):
        return roles, 3
    if "Tech GRC" in roles and len(roles) > 1:
        return roles, 2
    if roles and roles != ["Tech GRC"]:
        return roles, 1
    return None

def clean(url):
    return url if re.match(r"https://[\w.-]+/", url or "") else None

class Text(HTMLParser):
    """Keep the words from a feed's description and drop every tag, script and style."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0
    def handle_starttag(self, t, attrs):
        self.skip += t in ("script", "style")
        self.out.append(" " if t in ("p", "br", "div", "li") else "")
    def handle_endtag(self, t):
        if t in ("script", "style") and self.skip:
            self.skip -= 1
        self.out.append(" " if t in ("p", "div", "li") else "")
    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)

def summary(raw, title, limit=320):
    """The publisher's own short description as plain text, or None if there is nothing useful."""
    p = Text()
    p.feed(raw or "")
    p.close()
    s = " ".join("".join(p.out).split())
    s = re.sub(r"\s*The post .{1,400}? (?:appeared first on|first appeared on) .*$", "", s)   # WordPress footer
    s = re.sub(r"\s*(?:\[(?:…|\.\.\.)\]|(?:\.\.\. )?(?:Continue [Rr]eading|Read [Mm]ore)\b.{0,200})\s*$", "…", s)
    if len(s) > limit:
        cut = s[:limit]
        end = max(cut.rfind(m) for m in (". ", "? ", "! "))
        s = cut[:end + 1] if end > limit // 3 else cut.rsplit(" ", 1)[0].rstrip(",;:. ") + "…"
    same = lambda t: re.sub(r"\W+", "", t.lower())
    return s if len(s) >= 30 and same(s) != same(title) else None

def feed(name, url):
    out = []
    for it in ET.fromstring(get(url)).iter("item"):
        title = " ".join((it.findtext("title") or "").split())
        link = clean((it.findtext("link") or "").strip())
        when = it.findtext("pubDate")
        try:
            date = parsedate_to_datetime(when).date().isoformat()
        except (TypeError, ValueError):                # one bad date should not lose the whole feed
            continue
        if title and link:
            item = {"title": title, "url": link, "source": name, "date": date}
            about = summary(it.findtext("description"), title)
            if about:
                item["summary"] = about
            out.append(item)
    return out

def free_site(url):
    host = re.match(r"https://(?:www\.)?([\w.-]+)/", url or "")
    return bool(host) and host[1].lower() in FREE_SITES

def locked(url):
    """True if the article asks people to pay or sign in, False if not, None if the page could not be checked."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; daily news reader)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            if re.search(r"/(?:log-?in|sign-?in|sign-?up|register|subscribe)\b", r.geturl(), re.I):
                return True
            page = r.read(3_000_000).decode("utf-8", "replace")
    except Exception:
        return None
    # Publishers use this standard label to tell search engines that an article is behind a paywall.
    return bool(re.search(r'"isAccessibleForFree"\s*:\s*"?false', page, re.I))

def readable(items):
    """Drop articles behind a paywall or sign-in. Each is checked once; one that cannot be opened is tried again next time."""
    out, missed = [], 0
    for n in items:
        if not n.get("free"):
            shut = locked(n["url"])
            if shut:
                print("left out, needs payment or sign-in:", n["url"])
                continue
            missed += shut is None
            n = {**n, "free": True} if shut is False else n
        out.append(n)
    print(f"article access: {len(out)} kept, {missed} could not be checked")
    return out

def merge(old, new, today):
    cutoff = (today - timedelta(days=45)).isoformat()
    latest = (today + timedelta(days=1)).isoformat()
    seen, items = set(), []
    known = {n["url"] for n in old if n.get("free")}
    for n in new + old:                                # newest copy of a story wins
        if not free_site(n["url"]):
            continue
        if n["url"] in known:
            n = {**n, "free": True}
        key = re.sub(r"\W+", "", n["title"].lower())
        if key in seen or not cutoff <= n["date"] <= latest:
            continue
        t = tag(n["title"], n["source"])               # retag every time, so edits to ROLES apply
        kind = ai_kind(n["title"])
        if t is None:
            if not kind:
                continue
            t = ([], 1)
        seen.add(key)
        items.append({**n, "roles": t[0], "score": t[1], "ai": kind})
    # Job-market stories rise; each week of age costs one point.
    age = lambda n: (today - datetime.fromisoformat(n["date"]).date()).days
    items.sort(key=lambda n: (n["score"] - age(n) / 7, n["date"]), reverse=True)
    return items[:40]

# Biggest Tech News: ten large stories from general technology outlets, kept apart from the role headlines.
BIG_FEEDS = [("TechCrunch", "https://techcrunch.com/feed/"),
             ("Engadget", "https://www.engadget.com/rss.xml"),
             ("SiliconANGLE", "https://siliconangle.com/feed/"),
             ("NBC News", "https://feeds.nbcnews.com/nbcnews/public/tech"),
             ("MIT News", "https://news.mit.edu/rss/topic/artificial-intelligence2")]
BIG_SITES = FREE_SITES | {"techcrunch.com", "engadget.com", "siliconangle.com", "nbcnews.com", "news.mit.edu"}
BIG_MAX, BIG_EACH, BIG_ADVANCES = 10, 4, 3     # stories shown, most from one outlet, AI advances to aim for

BIG_TECH = (r"\bAI\b|artificial intelligence|\b[Tt]ech|[Cc]yber|[Hh]ack|[Dd]ata (?:center|breach)|[Ss]oftware|[Cc]hip(?:s|maker|making)?\b|[Rr]obot|"
            r"[Qq]uantum|[Ss]atellite|[Cc]rypto|[Aa]lgorithm|[Bb]rowser|\b[Aa]pps?\b|[Ss]ocial media|[Oo]nline|[Ii]nternet|[Ss]martphone|"
            r"OpenAI|ChatGPT|Anthropic|Claude|Google|Gemini|Meta\b|Microsoft|Apple|iPhone|Amazon|Nvidia|Tesla|SpaceX|Starlink|Grok|TikTok|Snap\b|"
            r"Samsung|Intel\b|\bAMD\b|Oracle|\bIBM\b|Waymo|YouTube|Instagram|WhatsApp|Reddit|Netflix")
# A subject and an achievement in the same headline make an AI advance.
ADVANCE_WHAT = r"\bAI\b|artificial intelligence|\bLLMs?\b|language model|\bmodels?\b|robot|neural|machine.learning|OpenAI|Anthropic|Gemini|\bGrok\b|DeepMind"
ADVANCE_DID = (r"breakthrough|discover(?:s|ed)?\b|\bproof\b|\bproves?\b|\bmath|solv(?:e|es|ed|ing)\b|outperform|\bbeats?\b|unlock|milestone|\bcures?\b|"
               r"\b(?:releases?|launch(?:es|ed)?|unveils?|debuts?|introduces?|opens)\b.*\b(?:model|beta|robot|Grok|Gemini|GPT|Claude|Llama)|"
               r"\b(?:engineers|researchers|scientists)\b.*\buse|helps? (?:researchers|scientists|doctors|robots)|new (?:model|approach|technique|form)|could (?:help|lead)")
IMPACT = (r"\$[\d.]+ ?(?:B|T|[bt]rillion|billion)\b|\b(?:billion|trillion)|\bsigns?\b|\bbans?\b|\bbanning\b|outlaw|\blaws?\b|Congress|Supreme Court|"
          r"antitrust|lawsuit|settle|\bFCC\b|\bFTC\b|approv|\bIPO\b|acquir|merger|breach|\bhack|cyberattack|stole|steal|\bemergency\b|recall|outage|shut(?:s|ting)? down")
# Reviews, shopping, how-to pieces, lists, opinion and year-end roundups are not news events.
NOT_NEWS = (r"\breview\b|\bvs\.?\s|\bhow to\b|\bhands.on\b|\bdeals?\b (?:on|of the|under)|\bbest\b|\bgifts?\b|^\d+ |^the \d+ |^why |^should |^are |^is |^will |^can |^what |"
            r"^how |\bQ&A\b|\btop \d+|\bfavorite|\bso far\b|look (?:back|ahead)|roundup|running list|here they are|\bof 2026\b|will be the year|named head|elected to|step down|"
            r"\bpodcast\b|\bsponsored\b|\?$|\bretard")
COMMON = set("the and for with from that this into over after about its his her their they says said say new more than will would could amid how why what "
             "are was were has have had been not but you your who report reportedly reports year years first top big use uses used using made make makes gets get "
             "2026 2027 be it in on of to at is as an or by if so no up we he she do go off tech chief company companies users user plan back now one two out off near between against".split())

# Two stories about one company are often different events, so these words alone never link them.
NAMES = set("ai model openai chatgpt anthropic claude google gemini meta microsoft apple amazon nvidia tesla spacex spacexsi grok tiktok snap samsung intel amd oracle ibm trump".split())

def stems(title):
    low = re.sub(r"(\d) ?(m|b|t)(?:illion|rillion)\b", r"\1\2", title.lower().replace(",", ""))     # "$350 million" is "$350M"
    words = re.findall(r"[a-z0-9.]+", re.sub(r"[’']s?\b", "", low))
    words = [re.sub(r"(?:ements?|ing|ed|es|al|e|s)$", "", w.strip(".")) if len(w) > 4 else w.strip(".") for w in words if w not in COMMON]
    return {w for w in words if len(w) > 1}

def same_story(items):
    """Group headlines from different outlets that describe one event, by the uncommon words they share."""
    bags = [stems(n["title"]) for n in items]
    seen = {}
    for b in bags:
        for w in b:
            seen[w] = seen.get(w, 0) + 1
    weight = lambda b: sum(1 / seen[w] ** 0.5 for w in b)
    def match(i, j):
        days = abs((datetime.fromisoformat(items[i]["date"]) - datetime.fromisoformat(items[j]["date"])).days)
        both = bags[i] & bags[j]
        return days <= 3 and len(both - NAMES) >= 2 and weight(both) >= 0.3 * min(weight(bags[i]), weight(bags[j]))
    groups = []
    for i in range(len(items)):
        home = next((g for g in groups if any(match(i, j) for j in g)), None)
        if home is None:
            groups.append([i])
        else:
            home.append(i)
    return [[items[i] for i in g] for g in groups]

def biggest(found, old, today):
    """Pick the ten biggest stories. A story rises when more outlets cover it, when it is an AI advance or has wide
    impact, and when it is new. Every rule is a word list or a count, so the order can be explained."""
    age = lambda n: max((today - datetime.fromisoformat(n["date"]).date()).days, 0)
    latest = (today + timedelta(days=1)).isoformat()
    pool, urls = [], set()
    for n in found + old:                              # newest copy of a story wins
        if n["url"] not in urls and n["date"] <= latest and age(n) <= 14:
            urls.add(n["url"])
            pool.append(n)
    was = {n["url"]: n for n in old}
    ranked = []
    for group in same_story(pool):
        show = [n for n in group if re.match(r"https://(?:www\.)?([\w.-]+)/", n["url"])[1].lower() in BIG_SITES
                and "/video/" not in n["url"] and not re.search(NOT_NEWS, n["title"], re.I) and re.search(BIG_TECH, n["title"])]
        if not show:
            continue
        own = {re.sub(r"\W+", "", n["title"].lower()): n["source"] for n in group}     # one article run by sister sites counts once
        outlets = set(own.values()) | {s for n in group for s in was.get(n["url"], {}).get("also", [])}
        text = " ".join(n["title"] for n in show)
        advance = any(re.search(ADVANCE_WHAT, n["title"], re.I) and re.search(ADVANCE_DID, n["title"], re.I)
                      and not re.search(AI_RISK, n["title"], re.I) for n in show)
        score = 2 * (len(outlets) - 1) + 2 * advance + 1.5 * bool(re.search(IMPACT, text, re.I)) - 0.4 * min(age(n) for n in show)
        ranked.append((score, max(n["date"] for n in show), advance, outlets, show))
    ranked.sort(key=lambda r: (r[0], r[1]), reverse=True)
    out, count, told = [], {}, []
    def repeat(title):
        """A follow-up to a story already on the list: same company plus two more shared words."""
        return any((b := stems(title) & t) & NAMES and len(b - NAMES) >= 2 for t in told)
    def take(r):
        if any(repeat(n["title"]) for n in r[4]):
            return
        # the outlet shown least so far gets the link, which keeps the list varied
        for n in sorted(r[4], key=lambda n: count.get(n["source"], 0)):
            if count.get(n["source"], 0) >= BIG_EACH:
                continue
            free = was.get(n["url"], {}).get("free")
            shut = False if free else locked(n["url"])
            if shut:
                print("left out, needs payment or sign-in:", n["url"])
                continue
            count[n["source"]] = count.get(n["source"], 0) + 1
            item = {k: n[k] for k in ("title", "url", "source", "date", "summary") if k in n}
            item.update(also=sorted(r[3] - {n["source"]}), advance=r[2])
            if shut is False:
                item["free"] = True
            out.append((r[0], r[1], item))
            told.extend(stems(n["title"]) for n in r[4])
            return
    advances = [r for r in ranked if r[2]][:BIG_ADVANCES]
    for r in advances + [r for r in ranked if r not in advances]:
        if len(out) < BIG_MAX:
            take(r)
    out.sort(key=lambda o: o[:2], reverse=True)
    return [o[2] for o in out]

KEV = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.csv"

def signals(today, old):
    """Live numbers shown as the reason for a project. Each keeps its old value if its source is down."""
    out = dict(old)
    try:
        since = (today - timedelta(days=30)).isoformat()
        n = sum(r["dateAdded"] >= since for r in rows(KEV))
        if not n:
            raise ValueError("no recent entries, so the list may be out of date")
        out.update(kev_count=n, kev_on=today.isoformat(),
                   kev=f"The US government added {n} actively exploited software flaws to its list in the past 30 days.")
        print("Exploited flaws list: updated")
    except Exception as e:
        if out.get("kev_on", "") < (today - timedelta(days=7)).isoformat():
            for k in ("kev", "kev_count", "kev_on"):   # "the past 30 days" is no longer true, so drop it
                out.pop(k, None)
        print("Exploited flaws list: kept old copy -", e)
    try:
        m = json.loads((DATA / "market.json").read_text("utf-8"))
        now, ago = m["ai"][-1][1], m["ai"][-13][1]
        month = datetime.fromisoformat(m["ai"][-1][0]).strftime("%B %Y")
        out["ai"] = f"In {month}, {now:.1f}% of US job postings on Indeed mentioned AI, compared with {ago:.1f}% a year earlier."
        v = m["sectors"]["Data & Analytics"]
        g = round((v[-1] / v[-53] - 1) * 100)
        word = f"up {g}%" if g > 0 else f"down {-g}%" if g < 0 else "flat"
        day = datetime.fromisoformat(m["dates"][-1]).strftime("%B %d, %Y").replace(" 0", " ")
        out["data"] = f"As of {day}, US job postings for data and analytics were {word} from a year earlier."
    except Exception as e:
        print("Project job signals: kept old copy -", e)
    return out

def rank_projects(items, today):
    """Score each project in projects.json by recent headlines that match its words.
    Newer headlines count more. Edit "words" there to change what moves a project up."""
    lib = json.loads((DATA / "projects.json").read_text("utf-8"))["roles"]
    path = DATA / "project-ranks.json"
    old = json.loads(path.read_text("utf-8")) if path.exists() else {}
    sig = signals(today, old.get("signals", {}))
    ranks = {}
    for role, projects in lib.items():
        for p in projects:
            words = re.compile(rf"\b(?:{p['words']})", re.I)      # whole words, so "suspends" is not "spend"
            hits = []
            for n in items:
                age = (today - datetime.fromisoformat(n["date"]).date()).days
                if age <= 30 and words.search(n["title"]):
                    own = 1 if role in n["roles"] else 0.4       # news about this role counts most
                    hits.append((own * (1 - max(age, 0) / 40), n))
            top = sum(sorted((h[0] for h in hits), reverse=True)[:4])   # cap, so broad topics do not always win
            if p.get("boost") and "kev_count" in sig:
                top += min(sig["kev_count"] / 25, 3)       # many newly exploited flaws make patching urgent
            hits.sort(key=lambda h: (round(h[0], 1), h[1]["date"]), reverse=True)
            ranks[p["id"]] = {"score": round(top, 2), "count": len(hits),
                              "because": [{k: h[1][k] for k in ("title", "url", "source", "date")} for h in hits[:2]]}
    save("project-ranks.json", {"updated": today.isoformat(), "signals": sig, "ranks": ranks})

def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

def main():
    now, ok = datetime.now(timezone.utc), 0
    try:
        m = market(); save("market.json", m); compare(m); ok += 1; print("market data: updated")
    except Exception as e:
        print("market data: kept old copy -", e)
    path = DATA / "news.json"
    old = json.loads(path.read_text("utf-8"))["items"] if path.exists() else []
    new = []
    for name, url in FEEDS:
        try:
            got = feed(name, url); new += got; ok += 1; print(f"{name}: {len(got)} headlines, {sum('summary' in g for g in got)} with a summary")
        except Exception as e:
            print(f"{name}: skipped -", e)
    if new:
        save("news.json", {"updated": now.isoformat(timespec="minutes"), "items": readable(merge(old, new, now.date()))})
    big, path_big = [], DATA / "bignews.json"
    for name, url in BIG_FEEDS:
        try:
            got = feed(name, url); big += got; print(f"{name}: {len(got)} headlines")
        except Exception as e:
            print(f"{name}: skipped -", e)
    if big:
        try:
            kept = json.loads(path_big.read_text("utf-8"))["items"] if path_big.exists() else []
            top = biggest(big + new, kept, now.date())
            if top:
                save("bignews.json", {"updated": now.isoformat(timespec="minutes"), "items": top})
            print(f"biggest tech news: {len(top)} stories")
        except Exception as e:
            print("biggest tech news: kept old list -", e)
    if ok:
        try:
            rank_projects(json.loads(path.read_text("utf-8"))["items"], now.date()); print("projects: ranked")
        except Exception as e:
            print("projects: kept old order -", e)
    if not ok:
        sys.exit("Every source failed; nothing was changed.")

if __name__ == "__main__":
    main()
