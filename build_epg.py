#!/usr/bin/env python3
"""Slaže jedan XMLTV vodič (epg.xml.gz) iz više javnih izvora. Samo standardna biblioteka.

  python3 build_epg.py [--cache MAPA] [--out MAPA]

--cache  koristi već skinute datoteke iz mape (za probu), inače skida svježe.
kanali.json (nazivi i tvg-id s playliste, bez adresa streamova) daje točna imena za spajanje.
"""
import argparse, datetime as dt, functools, gzip, io, json, os, re, sys, time, unicodedata, urllib.request, zlib
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from xml.sax.saxutils import escape, quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
IE = "https://iptv-epg.org/files/epg-%s.xml.gz"
ES = "https://epgshare01.online/epgshare01/epg_ripper_%s.xml.gz"
# naziv -> (adresa, zemlja, uzmi_sve). Kod uzmi_sve=False ulaze samo kanali s playliste.
SOURCES = {
    "ie_hr": (IE % "hr", "HR", True), "ie_rs": (IE % "rs", "RS", True), "ie_ba": (IE % "ba", "BA", True),
    "ie_si": (IE % "si", "SI", True), "ie_me": (IE % "me", "ME", True), "ie_mk": (IE % "mk", "MK", True),
    "ie_de": (IE % "de", "DE", True), "ie_at": (IE % "at", "AT", True),
    "es_HR1": (ES % "HR1", "HR", True), "es_RS1": (ES % "RS1", "RS", True), "es_BA1": (ES % "BA1", "BA", True),
    "es_DE1": (ES % "DE1", "DE", True), "es_AT1": (ES % "AT1", "AT", True),
    "es_SPORTKLUB1": (ES % "SPORTKLUB1", "HR", True),
    "es_UK1": (ES % "UK1", "UK", True), "es_IE1": (ES % "IE1", "UK", True),        # irski nosi iste britanske kanale
    "es_US2": (ES % "US2", "US", True), "ie_ru": (IE % "ru", "RU", True),
}
ORDER = ["HR", "RS", "BA", "SI", "ME", "MK", "DE", "AT", "UK", "US", "RU"]   # tko dobiva naziv bez oznake zemlje
TAGS = {"HR": ["HR", "CRO"], "RS": ["RS", "SRB", "SR"], "BA": ["BA", "BIH", "BH"], "SI": ["SI", "SLO"],
        "ME": ["ME", "MNE", "CG"], "MK": ["MK", "MKD"], "DE": ["DE", "GER"], "AT": ["AT", "AUT"],
        "UK": ["UK"], "US": ["US", "USA"], "RU": ["RU"]}
T2C = {t: c for c, ts in TAGS.items() for t in ts}
TAG_RE = "|".join(sorted(T2C, key=len, reverse=True))
PRIJE = "https://raw.githubusercontent.com/kresovuk-source/tv-vodic/epg/epg.xml.gz"      # zadnji objavljeni vodič
DAYS, DESC_MAX, MIN_CHANNELS = 4, 350, 700
# sati unatrag, za gledanje snimljenog: naši kanali i oni s playliste, pa svi ostali. Izvori daju 16-40 h, ostatak se skuplja
# iz zadnjeg objavljenog vodiča. Redoslijed izvora i dalje se bira prema onome što tek dolazi (FRESH_H).
BACK_H, BACK_OTHER_H, FRESH_H = 74, 30, 6
LANG = {"HR": "hr", "RS": "sr", "BA": "bs", "SI": "sl", "ME": "sr", "MK": "mk", "DE": "de", "AT": "de",
        "UK": "en", "US": "en", "RU": "ru"}


# ispravni logotipi za kanale kojima izvor šalje krivi, crnu kvačicu ili mrtvu sliku: (zemlja, ključ) -> slika
NOVA_HR = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/croatia/nova-hr.png"
HR_LOGO = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/croatia/%s-hr.png"
RS_LOGO = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/serbia/%s-rs.png"
LOGO = {("HR", "novatv"): NOVA_HR, ("BA", "novatv"): NOVA_HR, ("HR", "cmc"): HR_LOGO % "cmc-tv",
        ("HR", "filmboxextra"): HR_LOGO % "filmbox-extra", ("HR", "jugoton"): HR_LOGO % "jugoton-tv",
        ("HR", "sportklub1"): HR_LOGO % "sportklub-1", ("HR", "n1"): HR_LOGO % "n1",
        ("HR", "24kitchen"): RS_LOGO % "24-kitchen", ("HR", "disneychannel"): RS_LOGO % "disney-channel",
        ("HR", "disneyjunior"): RS_LOGO % "disney-jr", ("HR", "nicktoons"): RS_LOGO % "nick-toons",
        ("HR", "discoverychannel"): "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/netherlands/discovery-channel-nl.png",
        ("HR", "toonkids"): "https://toontv.net/wp-content/uploads/2021/03/toon-logo.png"}
# izvor hrvatskom HTV-u stavlja logotip vijetnamskog HTV-a, a drugima tamnoplave brojke; svi HRT kanali dobivaju pravi
LOGO_HRT = {"hrt1": "1", "hrt1si": "1", "hrttv1": "1", "hrt2": "2", "hrt2si": "2", "hrt3": "3", "hrt4": "4", "hrt4cr": "4",
            "hrtint": "int", "hrthtvint": "int"}


# još imena pod kojima liste vode naše kanale
DRUGA_IMENA = {
    "sportskatelevizija": ["SPTV"], "sportskatv": ["SPTV"], "mrezatvzagreb": ["Mreža TV", "Mreža"],
    "cinestartv1": ["CineStar TV", "CineStar 1"], "cinestartv2": ["CineStar 2"], "cinestartvfantasy": ["CineStar Fantasy"],
    "cinestartvactionandthriller": ["CineStar TV Action", "CineStar Action", "CineStar Action & Thriller"],
    "cinestartvcomedyandfamily": ["CineStar TV Comedy", "CineStar Comedy", "CineStar Comedy & Family"],
    "cinestartvpremiere1": ["CineStar Premiere 1"], "cinestartvpremiere2": ["CineStar Premiere 2"],
    "hrtint": ["HRT Int.", "HRT International"], "z1": ["Z1 TV", "Z1 televizija"]}
# hrvatski kanali koje imaju samo vodiči drugih zemalja
IZ_DRUGIH = {"hrtint": ("DE", "hrtint", "HRT Int"), "rtlcroatiaworld": ("RS", "rtlcroatiaworld", "RTL Croatia World"),
             "z1": ("SI", "z1televizija", "Z1")}


def fix_icon(u):
    """A1 šalje "https://www.a1.hr/rasporedhttps://ssc.a1.hr/…/Discovery black.png": uzmi pravu adresu i sredi razmake."""
    u = (u or "").strip()
    i = u.rfind("https://")
    return re.sub(r"\s", "%20", u[i:] if i > 0 else u) or None


NASI = {"HR", "RS", "BA", "SI", "ME", "MK"}
# njemački kanali koje i izvori za naše zemlje nose pod tim imenom; ALIAS bi ih spojio s hrvatskim RTL-om i RTL-om 2
NJEMACKI = {"rtlzwei", "rtlii", "rtltelevision"}


def raw_key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def twin(name):
    """"HRT 1hr", "RTL2 HRhr" -> naziv bez dometka; izvor tako duplira kanale, često s krivim programom."""
    m = re.match(r"^(.*?[^\s])\s?(?:HR)?hr$", name)
    return m.group(1).strip() if m and m.group(1).strip() else None


def clean(name):
    """Naziv bez oznake zemlje, kvalitete i napomena; uz njega zemlja ako piše u nazivu."""
    cc = None
    m = re.match(r"^\s*(%s)\s*[-:|]\s*(.+)$" % TAG_RE, name)
    if m:
        cc, name = T2C[m.group(1)], m.group(2)
    tags = [t for t in re.findall(r"\(([A-Z]{2,3})\)", name) if t in T2C]
    if tags:                                  # "N1 HD (HR)/(BIH)" -> hrvatski N1
        cc = T2C[tags[0]]
    name = re.sub(r"\([^)]*\)|\[[^\]]*\]|[ⒼⓈ/]\s*$|[ⒼⓈ]", " ", name)
    name = re.sub(r"\)?/\(?", " ", name) if tags else name
    name = re.sub(r"(?i)\b(U?F?HD|HD\+|SD|4K|HEVC|H\.?265|RAW)\b", " ", name)
    name = re.sub(r"\s+", " ", name).strip(" -|:")
    m = re.match(r"(?i)^(.+?) (HR|CROATIA|HRVATSKA|SERBIA|SRBIJA|RS|BIH|BOSNA|UK)$", name)
    if m:                                     # "N1 HR", "N1 SERBIA", "Eurosport 1 UK"
        name = m.group(1)
        cc = cc or {"H": "HR", "C": "HR", "S": "RS", "R": "RS", "B": "BA", "U": "UK"}[m.group(2)[0].upper()]
    return re.sub(r"^(SK .*) HR$", r"\1", name), cc


ALIAS = [(r"^htv(\d)$", r"hrt\1"), (r"^sk(\d+)$", r"sportklub\1"), (r"^sport(\d+)klub$", r"sportklub\1"),
         (r"^slo(\d)$", r"tvslo\1"), (r"^rtltelevizija$|^rtlcroatia$|^rtltelevision$", "rtl"),
         (r"^rtl2croatia$", "rtl2"), (r"^erste$|^ard$|^ardaserste$", "daserste"), (r"^rtlzwei$|^rtlii$", "rtl2"),
         (r"^kabel1(.*)$", r"kabeleins\1"), (r"^kronohit$", "kronehit"), (r"^prosieben$|^pro7$", "prosieben"),
         (r"^sat1$", "sat1"), (r"^bhtv?1$", "bht1"), (r"^televizijarepublikesrpske$|^rtrstv$", "rtrs"),
         (r"^bntv$|^rtvbn$|^tvbn$|^bn$", "bn"), (r"^arenapremium(\d)$", r"arenasportpremium\1"),
         (r"^arenasport(\d)premium$", r"arenasportpremium\1"), (r"^wdrfernsehen$", "wdr"),
         (r"^ndrfernsehen$", "ndr"), (r"^swrfernsehen$", "swr"), (r"^mdrfernsehen$", "mdr"),
         (r"^(br|bayerisches)fernsehen(sud)?$", "br"), (r"^narodna$", "narodnatv"), (r"^extra$", "extratv"),
         (r"^nova$", "novatv"), (r"^cmctv$", "cmc"), (r"^klapeitamburetv$", "klapeitambure"),
         (r"^cinestar(?!tv)(.+)$", r"cinestartv\1"),
         (r"^starchannelinternational$", "starchannel"), (r"^crimeinvestigation.*", "crimeandinvestigation")]


CYR = dict(zip("абвгдежзийклмнопрстуфхцчшщъыьэюяёјљњќѓџѕ",
               "a b v g d e zh z i y k l m n o p r s t u f h ts ch sh sch  y  e yu ya e j lj nj kj gj dz dz".split(" ")))
# naziv s playliste (nakon clean+key) -> ključ kanala u vodiču
MANUAL = {"otvoreniradio": ["radiootvoreni"], "radiotelevizijabanovina": ["rtvbanovina"], "radioextrafmzagreb": ["radioextrafm"],
          "euronewsenglish": ["euronews"], "bloombergtveurope": ["bloomberg", "bloombergeuropetv"], "bloomberg": ["bloombergtv"],
          "cnbceurope": ["cnbc"], "axnadria": ["axn"], "swr": ["swrbw"], "skyf1": ["skysportsf1", "skysportf1"],
          "russiak": ["rossiyak"], "matchpremier": ["matchpremer"], "moscow24": ["moskva24"], "tvcgmne": ["tvcgmne"],
          "filmboxplusemotionadria": ["filmboxplusemotion"], "filmboxplushitsadria": ["filmboxplushits"],
          "filmboxpluslovecrimeadria": ["filmboxplusloveandcrime"], "filmboxplusloveandcrimeadria": ["filmboxplusloveandcrime"]}


@functools.lru_cache(maxsize=None)
def key(name):
    s = "".join(CYR.get(c, c) for c in name.lower()) if re.search("[а-яА-Я]", name) else name
    s = s.replace("đ", "d").replace("Đ", "D").replace("ß", "ss").replace("&", " and ").replace("+", " plus ")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = "".join(c for c in s if c.isalnum())
    for a, b in ALIAS:
        if re.match(a, s):
            return re.sub(a, b, s)
    return s


def when(v):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", v or "")
    if not m:
        return None
    t = dt.datetime.strptime(m.group(1), "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc).timestamp()
    z = m.group(2) or "+0000"
    return int(t - (1 if z[0] == "+" else -1) * (int(z[1:3]) * 3600 + int(z[3:]) * 60))


FETCH_S = 180      # najviše po izvoru: spor izvor koji šalje na kapaljku ne smije zaustaviti cijeli vodič


def fetch(item):
    sid, url = item[0], item[1][0]
    err, end = None, time.monotonic() + FETCH_S
    for i in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
            b = bytearray()
            while len(b) < 80_000_000:
                part = r.read1(1 << 20)
                if not part:
                    break
                b += part
                if time.monotonic() > end:
                    raise TimeoutError("prespor izvor")
            if r.length:                          # veza prekinuta prije kraja datoteke
                raise ValueError("nedostaje %d bajtova" % r.length)
            b = bytes(b)
            if b[:2] != b"\x1f\x8b":
                raise ValueError("nije gzip")
            return sid, b, None
        except Exception as e:
            err = str(e)
            if "404" in err or time.monotonic() > end:
                break
            time.sleep(3 * (i + 1))
    return sid, None, err


def parse(args):
    sid, blob, lo, hi, wanted = args
    cc0 = SOURCES[sid][1]
    chans, progs, broken = {}, {}, None
    try:
        for _, el in ET.iterparse(gzip.GzipFile(fileobj=io.BytesIO(blob))):
            if el.tag == "channel":
                n = (el.findtext("display-name") or "").strip()
                name, cc = clean(n)
                k = key(name)
                cc = cc or cc0
                if cc in NASI and raw_key(name) in NJEMACKI:
                    el.clear()
                    continue
                if k and (wanted is None or k in wanted):
                    ic = el.find("icon")
                    chans[el.get("id")] = (cc, k, name, fix_icon(ic.get("src")) if ic is not None else None)
                    if sid == "ie_ba" and k == "novatv":     # izvor tako zove bugarsku Novu
                        chans[el.get("id")] = (cc, "novatelevision", "Nova Television", None)
                    if k == "novatv" and chans[el.get("id")][0] == "RS":      # Nova S danas se zove samo Nova
                        chans[el.get("id")] = (cc, "novas") + chans[el.get("id")][2:]
                el.clear()
            elif el.tag == "programme":
                a, b = when(el.get("start")), when(el.get("stop"))
                title = (el.findtext("title") or "").strip()
                if a and b and b > lo and a < hi and b > a and title:
                    d = (el.findtext("desc") or "").strip()
                    if len(d) > DESC_MAX:
                        d = d[:DESC_MAX].rsplit(" ", 1)[0] + "…"
                    progs.setdefault(el.get("channel"), []).append(
                        (a, b, title, (el.findtext("sub-title") or "").strip(), d, (el.findtext("category") or "").strip()))
                el.clear()
    except (ET.ParseError, EOFError, OSError, zlib.error) as e:
        # izvor zna objaviti prerezanu datoteku; jedan takav ne smije srušiti cijeli vodič
        broken = "XML prekinut" if isinstance(e, ET.ParseError) else "datoteka prerezana"
        print("  ! %s: %s (%s), uzimam pročitano" % (sid, broken, e), file=sys.stderr)
    out = []
    for i, (cc, k, name, icon) in chans.items():
        ps = sorted(progs.get(i, []))
        if ps:
            out.append((cc, k, name, icon, ps))
    return sid, out, broken


def previous(blob, lo, hi, now, fresh):
    """Zadnji objavljeni vodič: kanali kojih danas nema ni u jednom izvoru, dok im program ne istekne, i odgledane emisije svih ostalih."""
    chans, progs, past, seen = {}, {}, {}, {}
    try:
        for _, el in ET.iterparse(gzip.GzipFile(fileobj=io.BytesIO(blob))):
            if el.tag == "channel":
                m = re.match(r"^(.+)\.([a-z]{2})$", el.get("id") or "")
                n = re.match(r"^(.+) \(([A-Z]{2})\)$", el.findtext("display-name") or "")
                if m and n and n.group(2) in ORDER and m.group(2) == n.group(2).lower():
                    k, cc, ic = m.group(1), n.group(2), el.find("icon")
                    if (cc, k) in fresh:
                        past[el.get("id")] = (cc, k)
                    # naše zemlje dijele kanale, pa je svjež program susjeda bolji od starog
                    if not any((c, k) in fresh for c in (NASI if cc in NASI else {cc})) and key(clean(n.group(1))[0]) == k:
                        chans[el.get("id")] = (n.group(2), k, n.group(1), ic.get("src") if ic is not None else None)
                el.clear()
            elif el.tag == "programme":
                i = el.get("channel")
                if i in chans or i in past:
                    a, b = when(el.get("start")), when(el.get("stop"))
                    if a and b and b > lo and a < (hi if i in chans else now) and (i in chans or b <= now):
                        (progs if i in chans else seen).setdefault(i, []).append((a, b, el.findtext("title") or "", el.findtext("sub-title") or "",
                                                                                  el.findtext("desc") or "", el.findtext("category") or ""))
                el.clear()
    except (ET.ParseError, EOFError, OSError, zlib.error) as e:
        print("  ! zadnji vodič: %s" % e, file=sys.stderr)
    return {(cc, k): {"names": [nm], "icon": ic, "lists": [("prije", sorted(progs[i]))]}
            for i, (cc, k, nm, ic) in chans.items() if i in progs and max(p[1] for p in progs[i]) > now}, \
        {past[i]: sorted(ps) for i, ps in seen.items()}


def add_past(ps, old):
    """Rasporedu dodaj već odgledane emisije kojih izvor više nema."""
    j, add, last = 0, [], 0
    for p in old:
        while j < len(ps) and ps[j][1] <= p[0]:
            j += 1
        if p[0] >= last and (j >= len(ps) or ps[j][0] >= p[1]) and not EMPTY.match(p[2]):
            add.append(p)
            last = p[1]
    return sorted(ps + add) if add else ps


def offset(a, b):
    """Koliko sekundi b kasni za a (isti naslovi unutar 3 h); None ako se ne može pouzdano reći."""
    T, d = {}, {}
    for p in a:
        T.setdefault(key(p[2]), []).append(p[0])
    n = 0
    for p in b:
        near = [p[0] - t for t in T.get(key(p[2]), []) if abs(p[0] - t) <= 10800]
        if len(near) == 1:                    # višeznačne (reprize u blizini) preskačemo
            n += 1
            x = round(near[0] / 900) * 900
            d[x] = d.get(x, 0) + 1
    if n < 6:
        return None
    x = max(d, key=d.get)
    return x if d[x] >= 0.6 * n else None


def fix_groups(pool):
    """Cijeli blok izvora može kasniti za puni sat. Ako se većina kanala slaže oko pomaka, ispravi cijeli blok,
    osim kanala za koje je izmjereno da ne kasne (u istom bloku zna biti i takvih)."""
    votes, on_time = {}, set()
    for h, e in pool.items():
        for x, (g, ps) in enumerate(e["lists"]):
            for g2, ps2 in e["lists"]:
                if g2.startswith("ie_") and g != g2:
                    o = offset(ps2, ps)
                    if o is not None:
                        votes.setdefault(g, []).append(o)
                        if o == 0:
                            on_time.add((h, x))
    fix = {}
    for g, v in votes.items():
        o = max(set(v), key=v.count)
        if not g.startswith("ie_") and o and len(v) >= 10 and v.count(o) >= 0.6 * len(v):
            fix[g] = o
            print("ispravak vremena: %s kasni %+.2f h (%d od %d kanala)" % (g, o / 3600, v.count(o), len(v)))
    for h, e in pool.items():
        e["lists"] = [(g, [(p[0] - fix[g], p[1] - fix[g]) + p[2:] for p in ps] if g in fix and (h, x) not in on_time else ps)
                      for x, (g, ps) in enumerate(e["lists"])]
    return fix


def agree(a, b):
    """Dio emisija iz b koje a ima u isto vrijeme pod istim naslovom; None ako se ne može usporediti."""
    lo, hi = max(a[0][0], b[0][0]), min(a[-1][1], b[-1][1])
    T = {}
    for p in a:
        T.setdefault(key(p[2]), []).append(p[0])
    c = [p for p in b if lo <= p[0] < hi]
    return sum(any(abs(t - p[0]) <= 900 for t in T.get(key(p[2]), ())) for p in c) / len(c) if len(c) >= 8 else None


def drop_foreign(lists, near, far):
    """Iz našeg kanala izbaci raspored istoimenog njemačkog kanala, ali samo ako postoji i pravi, domaći."""
    if len(lists) < 2 or not far:
        return lists
    top = lambda ps, os_: max([agree(o, ps) or 0 for o in os_] or [0])
    bad = [i for i, ps in enumerate(lists) if top(ps, far) >= .5 and top(ps, near) < .2]
    good = [ps for i, ps in enumerate(lists) if i not in bad]
    return good if any(top(ps, far) < .2 for ps in good) else lists


EMPTY = re.compile(r"(?i)^\s*(najava programa|nema informacij.*|nema podataka.*|program nije dostupan|no information.*|tba)\s*\.?$")


def merge(lists, others, since=0):
    """Osnova je izvor s kojim se slaže najviše drugih (i iz susjednih zemalja), pa najpotpuniji.
    Ostali popunjavaju samo rupe; izvor pomaknut u odnosu na osnovu ne koristi se.
    Izvori se uspoređuju samo po emisijama nakon since, da dulja prošlost nekoga od njih ne pretegne."""
    late = lambda ps: [p for p in ps if p[1] > since]
    late_others = [late(q) for q in others]
    if len(lists) > 1:
        cut = [late(ps) for ps in lists]
        rank = []
        for i, ps in enumerate(cut):
            os_ = [offset(ps, q) for q in cut[:i] + cut[i + 1:] + late_others]
            rank.append((sum(o == 0 for o in os_) - sum(bool(o) for o in os_), sum(p[1] - p[0] for p in ps), -i))
        order = [-r[2] for r in sorted(rank, reverse=True)]
        lists = [lists[order[0]]] + [lists[i] for i in order[1:] if not offset(cut[order[0]], cut[i])]
    full = lists
    # "Najava programa" nije podatak: prvo stvarne emisije, pa isti kanal iz susjedne zemlje ako se termini
    # dokazano poklapaju, a tek na kraju prazne najave
    lists = [[p for p in ps if not EMPTY.match(p[2])] for ps in full]
    base = max((late(ps) for ps in lists), key=len, default=[])
    lists += [q for q, l in zip(others, late_others) if offset(base, l) == 0] + full
    res = []
    for ps in lists:
        busy = [(p[0], p[1]) for p in res]
        add, j, last = [], 0, 0
        for p in ps:
            while j < len(busy) and busy[j][1] <= p[0]:
                j += 1
            if p[0] >= last and (j >= len(busy) or busy[j][0] >= p[1]):
                add.append(p)
                last = p[1]
        res = sorted(res + add)
    return res


def variants(name, cc, plain):
    out = []
    names = [name]
    m = re.match(r"(?i)^(arena) ?sport (premium )?(\d.*)$", name)
    if m:
        names += ["Arena Sport %s%s" % (m.group(2) or "", m.group(3)), "Arenasport %s%s" % (m.group(2) or "", m.group(3))]
        if m.group(2):
            names += ["Arena Premium " + m.group(3), "Arena Sport %s Premium" % m.group(3)]
    m = re.match(r"(?i)^arena premium (\d)$", name)
    if m:
        names += [x % m.group(1) for x in ("Arena Sport Premium %s", "Arena Sport %s Premium", "Arena Sport Premium%s")]
    m = re.match(r"(?i)^(sport ?klub|SK) (\d+)$", name)
    if m:
        names += ["Sport Klub " + m.group(2), "SK " + m.group(2), "SportKlub " + m.group(2)]
    m = re.match(r"(?i)^(HRT|HTV) ?(\d)$", name)
    if m:
        names += ["HRT " + m.group(2), "HRT" + m.group(2), "HTV " + m.group(2), "HTV" + m.group(2)]
    for n in dict.fromkeys(names):
        qs = ["", " HD", " FHD"]
        if plain:
            out += [n + q for q in qs]
        for t in TAGS[cc]:
            for q in qs:
                out += ["%s: %s%s" % (t, n, q), "%s - %s%s" % (t, n, q), "%s | %s%s" % (t, n, q), "%s %s%s" % (t, n, q),
                        "%s%s (%s)" % (n, q, t)]
            out.append("%s %s" % (n, t))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache")
    ap.add_argument("--out", default=os.path.join(HERE, "public"))
    a = ap.parse_args()
    t0 = time.time()
    now = int(t0)
    lo, hi, since = now - BACK_H * 3600, now + DAYS * 86400, now - FRESH_H * 3600
    mine = []
    p = os.path.join(HERE, "kanali.json")
    if os.path.exists(p):
        mine = json.load(open(p, encoding="utf-8"))
    for c in mine:
        nm, cc = clean(c["naziv"])
        c["k"] = key(nm)
        c["cc"] = [cc] if cc else c["zemlje"]
        near = {"UK": ["HR"], "AT": ["DE"], "ME": ["HR"]}          # kanal koji se kod nas emitira pod istim imenom
        if c["k"] in ("bbcearth", "redbulltv", "tvcgmne"):
            c["cc"] = c["cc"] + near.get(c["cc"][0], [])
        if c["cc"] == ["RS"] and c["k"] == "novatv":
            c["k"] = "novas"
        kid = key(re.sub(r"\.[a-z]{2}(@.*)?$", "", c["id"])) if c["id"] else ""
        c["ks"] = [x for x in dict.fromkeys([c["k"], kid] + MANUAL.get(c["k"], []) + [ *([re.sub(r"tv$|^tv", "", c["k"]), c["k"] + "tv", "tv" + c["k"]] if len(c["k"]) > 2 else [])]) if len(x) > 1]
    wanted = {k for c in mine if set(c["cc"]) & {"UK", "US", "RU"} for k in c["ks"]}

    blobs, failed = {}, []
    if a.cache:
        for sid in [*SOURCES, "prije"]:
            f = os.path.join(a.cache, sid + ".gz")
            if os.path.exists(f):
                blobs[sid] = open(f, "rb").read()
    miss = [(s, v) for s, v in SOURCES.items() if s not in blobs]
    with ThreadPoolExecutor(5) as ex:
        for sid, b, err in ex.map(fetch, miss):
            if b:
                blobs[sid] = b
            else:
                failed.append("%s (%s)" % (sid, err))
    jobs = [(s, b, lo, hi, None if SOURCES[s][2] else wanted) for s, b in blobs.items() if s in SOURCES]
    pool, partial = {}, []
    with ProcessPoolExecutor(min(4, os.cpu_count() or 2)) as ex:
        for sid, chans, broken in ex.map(parse, jobs):
            if broken:
                partial.append("%s (%s)" % (sid, broken))
            print("%-14s %4d kanala s programom" % (sid, len(chans)))
            for cc, k, name, icon, ps in chans:
                if ps[-1][1] <= since:              # u izvoru je ostala samo prošlost
                    continue
                e = pool.setdefault((cc, k), {"names": [], "icon": None, "lists": []})
                e["names"].append(name)
                if icon and "ssc.a1.hr" in icon:      # crni logotipi za bijelu podlogu: samo ako nema drugog
                    e["spare"] = e.get("spare") or icon
                else:
                    e["icon"] = e["icon"] or icon
                # izvor je spojen od više dijelova, a pojedini dio zna kasniti sat vremena; razlikuju se po logotipu
                e["lists"].append((sid + ("/mts" if "mts.rs" in (icon or "") else "" if icon else "/bez"), ps))

    # duplikat hrvatskog kanala: izbaci ga ako pravi postoji, a vrati mu ime ako ga nema ni jedna druga zemlja
    known = {k for _, k in pool}
    for h in [h for h, e in pool.items() if h[0] == "HR" and twin(e["names"][0])]:
        base = twin(pool[h]["names"][0])
        if ("HR", key(base)) in pool:
            del pool[h]
        elif key(base) not in known:
            e = pool.pop(h)
            e["names"] = [base]
            pool["HR", key(base)] = e
    for k, (cc, k2, nm) in IZ_DRUGIH.items():
        if ("HR", k) not in pool and (cc, k2) in pool:
            pool["HR", k] = dict(pool[cc, k2], names=[nm])
    for (cc, k), e in pool.items():
        if not e["icon"] and cc in NASI:
            e["icon"] = next((pool[c, k]["icon"] for c in ORDER if c in NASI and c != cc and (c, k) in pool and pool[c, k]["icon"]), None)
        e["icon"] = e["icon"] or e.get("spare")
    fixed = fix_groups(pool)
    fresh = len(pool)
    old = blobs.pop("prije", None) or fetch(("prije", (PRIJE,)))[1]
    kept_old, past = previous(old, lo, hi, now, set(pool)) if old else ({}, {})
    pool.update(kept_old)
    for (cc, k), e in pool.items():
        e["icon"] = LOGO.get((cc, k)) or (HR_LOGO % ("hrt-" + LOGO_HRT[k]) if k in LOGO_HRT else e["icon"])
    same = {}
    for (cc, k), e in pool.items():
        same.setdefault(k, []).append((cc, e))

    # tko dobiva naziv bez oznake zemlje
    plain = {}
    for cc, k in sorted(pool, key=lambda x: ORDER.index(x[0])):
        plain.setdefault(k, cc)
    # točna imena i tvg-id s playliste
    extra, ids, report = {}, {}, []
    for c in mine:
        hit = next(((cc, k) for cc in c["cc"] for k in c["ks"] if (cc, k) in pool), None)
        report.append((c["naziv"], hit))
        if hit:
            extra.setdefault(hit, []).append(c["naziv"])
            if c["id"]:
                ids.setdefault(c["id"], hit)
    by = {}
    for i, h in ids.items():
        by.setdefault(h, []).append(i)

    os.makedirs(a.out, exist_ok=True)
    tmp = os.path.join(a.out, "epg.xml.gz.tmp")
    used, owner, n_ch, n_pr, dropped, back = set(), {}, 0, 0, [], []
    order = sorted(pool, key=lambda x: (ORDER.index(x[0]), x[1]))
    for h, ns in extra.items():
        for n in ns:
            owner[n.lower()] = h
    fmt = lambda t: time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(t))
    body = io.StringIO()
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="moj-epg">\n')
        for h in order:
            cc, k = h
            e = pool[h]
            own, others = [x[1] for x in e["lists"]], [(c2, x[1]) for c2, e2 in same[k] if c2 != cc for x in e2["lists"]]
            if cc == "HR":
                near = [q for c2, q in others if c2 in NASI]
                late = lambda ls: [[p for p in q if p[1] > since] for q in ls]
                kept = drop_foreign(late(own), late(near), late([q for c2, q in others if c2 not in NASI]))
                if len(kept) < len(own):
                    dropped.append(e["names"][0])
                    own, others = [q for q in own if late([q])[0] in kept], [(cc, q) for q in near]
            ps = add_past(merge(own, [q for _, q in others][:8], since), past.get(h, []))
            old_lo = lo if cc in NASI or h in extra else now - BACK_OTHER_H * 3600
            ps = [p for p in ps if p[1] > old_lo]
            if cc == "HR":
                back.append((now - ps[0][0]) / 3600 if ps else 0)
            base = "%s.%s" % (k, cc.lower())
            all_ids = [i for i in dict.fromkeys(by.get(h, []) + [base]) if i not in used]
            used.update(all_ids)
            nm = e["names"][0]
            known_as = variants(nm, cc, plain[k] == cc)
            for n in DRUGA_IMENA.get(k, []) if cc == "HR" else []:
                known_as += variants(n, cc, True)
            names = [n for n in known_as if owner.setdefault(n.lower(), h) == h]
            names = list(dict.fromkeys(["%s (%s)" % (nm, cc)] + extra.get(h, []) + names))
            for x, i in enumerate(all_ids):
                f.write("<channel id=%s>" % quoteattr(i))
                for n in (names if x == 0 else names[:1]):
                    f.write("<display-name>%s</display-name>" % escape(n))
                if e["icon"] and e["icon"].startswith("https://"):
                    f.write("<icon src=%s/>" % quoteattr(e["icon"]))
                f.write("</channel>\n")
                for s, t, ti, st, d, c in ps:
                    L = ' lang="%s"' % LANG[cc]
                    body.write('<programme start="%s" stop="%s" channel=%s><title%s>%s</title>' % (fmt(s), fmt(t), quoteattr(i), L, escape(ti)))
                    if st:
                        body.write("<sub-title%s>%s</sub-title>" % (L, escape(st)))
                    if d:
                        body.write("<desc%s>%s</desc>" % (L, escape(d)))
                    if c:
                        body.write("<category%s>%s</category>" % (L, escape(c)))
                    body.write("</programme>\n")
                    n_pr += 1
            n_ch += 1
        f.write(body.getvalue())
        f.write("</tv>\n")

    per = {}
    for cc, _ in pool:
        per[cc] = per.get(cc, 0) + 1
    hits = sum(1 for _, h in report if h)
    lines = ["Složeno: %s" % time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(now)),
             "Kanala: %d, emisija: %d, datoteka: %.1f MB" % (n_ch, n_pr, os.path.getsize(tmp) / 1e6),
             "Po zemljama: " + ", ".join("%s %d" % (c, per[c]) for c in ORDER if c in per),
             "Nedostupni izvori: " + (", ".join(failed) or "nijedan"),
             "Nepotpuni izvori: " + (", ".join(partial) or "nijedan"),
             "Iz prethodnog vodiča: %d kanala" % len(kept_old),
             "Ispravljeni pomaci: " + (", ".join("%s %+.2f h" % (g, -o / 3600) for g, o in fixed.items()) or "nijedan"),
             "Izbačen strani raspored: " + (", ".join(dropped) or "nigdje"),
             "Hrvatski kanali unatrag: najmanje %.0f h, obično %.0f h" % (min(back or [0]), sorted(back or [0])[len(back) // 2]),
             "Kanali s playliste: %d od %d" % (hits, len(report)), "", "Bez vodiča:"]
    lines += ["  " + n for n, h in report if not h]
    lines += ["", "Spojeno:"] + ["  %s -> %s (%s)" % (n, pool[h]["names"][0], h[0]) for n, h in report if h]
    print("\n".join(lines[:10]), "\ntrajanje %.0f s" % (time.time() - t0))
    if fresh < MIN_CHANNELS:
        os.remove(tmp)
        sys.exit("Premalo kanala (%d) - stari vodič ostaje na mjestu." % fresh)
    os.replace(tmp, os.path.join(a.out, "epg.xml.gz"))
    open(os.path.join(a.out, "izvjestaj.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
