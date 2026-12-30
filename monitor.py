import json, re, html, hashlib, time, datetime as dt, urllib.request as U, urllib.robotparser as RP
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

B = Path(__file__).resolve().parent
UA = "NoticeMonitor/1.0 (personal daily check)"
# 자동 수집을 제한하는 사이트: 화면에서 바로가기로만 제공
MANUAL = [("하이브레인넷","https://www.hibrain.net/research/researches/34/recruitments/425/recruits?keyword=%EB%94%94%EC%9E%90%EC%9D%B8&listType=ING"),
 ("평가의 신","https://pyeongga.com/jobs"),("위원투","https://www.wewanto.com/?sortBy=CreatedTime&filterId=21&sltFilterTab=2"),
 ("지원콕","https://jiwonkok.com/?field=%EB%AC%B8%ED%99%94"),("나라장터","https://www.g2b.go.kr/"),("서울시 고시공고","https://www.seoul.go.kr/news/news_notice.do"),
 ("서울디자인재단 입찰","https://seouldesign.or.kr/?menuno=18&cateno=132"),("서울디자인재단 공지","https://seouldesign.or.kr/?menuno=17&cateno=131"),
 ("공예디자인진흥원","https://kcdf.or.kr/"),("LH","https://www.lh.or.kr/")]
robots = {}

def get(url):
    p = urlsplit(url); root = f"{p.scheme}://{p.netloc}"
    if root not in robots:
        r = RP.RobotFileParser(root + "/robots.txt"); r.read(); robots[root] = r
    if not robots[root].can_fetch(UA, url): raise RuntimeError("robots.txt에서 자동 접근 금지")
    time.sleep(1)
    with U.urlopen(U.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
        return r.read(30_000_000), r.headers

def text(data, h):
    for enc in (h.get_content_charset(), "utf-8", "cp949"):
        try: return data.decode(enc)
        except Exception: pass
    return data.decode("utf-8", "replace")

class Links(HTMLParser):
    def __init__(s): super().__init__(); s.links=[]; s.cur=None
    def handle_starttag(s, t, a):
        if t == "a": s.cur = [dict(a).get("href") or "", ""]
    def handle_data(s, d):
        if s.cur: s.cur[1] += d
    def handle_endtag(s, t):
        if t == "a" and s.cur:
            s.links.append((s.cur[0], " ".join(s.cur[1].split()))); s.cur=None

def links(page):
    p = Links(); p.feed(page); return p.links

def attach(url, page, folder):
    out = []
    for href, name in links(page):
        if href.startswith(("#","javascript")) or not re.search(r"\.(hwpx?|pdf|docx?|xlsx?|zip)\b|down", href+" "+name, re.I): continue
        try:
            data, h = get(urljoin(url, href))
            if h.get_content_type() == "text/html": continue
            cd = h.get("Content-Disposition", "")
            m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd, re.I)
            fn = m.group(1) if m else name
            try: fn = fn.encode("latin-1").decode("utf-8")
            except UnicodeError:
                try: fn = fn.encode("latin-1").decode("cp949")
                except UnicodeError: pass
            fn = re.sub(r'[\\/:*?"<>|\r\n]', "_", unquote(fn)).strip()[-90:] or "첨부파일"
            folder.mkdir(parents=True, exist_ok=True); (folder/fn).write_bytes(data)
            out.append(fn)
        except Exception as e: print("첨부 실패:", name, e)
    return out

def main():
    cfg = json.loads((B/"config.json").read_text("utf-8"))
    db = B/"data.json"
    items = json.loads(db.read_text("utf-8")) if db.exists() else {}
    status, today = [], str(dt.date.today())
    for src in cfg["sources"]:
        try:
            u = src["url"]
            urls = [u.replace("{page}", str(n)) for n in range(1, 6)] if "{page}" in u else [u]
            found = [(h,t) for x in urls for h,t in links(text(*get(x))) if re.search("평가위원|심사위원", t)]
            added = 0
            for href, title in found:
                if href.startswith(("#","javascript")): continue
                url = urljoin(src["url"], href)
                key = hashlib.md5(url.encode()).hexdigest()[:12]
                if key in items: continue
                page = text(*get(url))
                plain = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
                field = " ".join(re.findall(r"(?:모집\s*분야|용\s*역\s*명|사\s*업\s*명)(.{0,100})", plain))
                hit = [k for k in cfg["keywords"] if k in title + " " + field]
                if not hit: continue
                d = re.search(r"(?:등록일|게시일|작성일)\D{0,10}(20\d\d)\D{1,3}(\d\d?)\D{1,3}(\d\d?)", plain)
                items[key] = dict(title=title, url=url, org=src["name"], keys=hit, found=today,
                    posted="%s-%02d-%02d" % (d[1], int(d[2]), int(d[3])) if d else "",
                    files=attach(url, page, B/"files"/key))
                added += 1
            note = f"정상, 신규 {added}건" if found else "평가위원 링크 0건 (해당 글이 없거나 읽지 못함)"
        except Exception as e: note = f"실패: {e}"
        status.append((src["name"], note)); print(src["name"], note)
    db.write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    render(items, status)

def render(items, status):
    E = html.escape; now = dt.datetime.now(); yday = str(now.date()-dt.timedelta(1))
    def card(k, v):
        new = v["posted"] == yday or (not v["posted"] and v["found"] == str(now.date()))
        files = "".join(f'<a class="f" href="files/{k}/{U.quote(f)}" download>{E(f)}</a>' for f in v["files"]) or "<small>자동으로 받은 첨부 없음. 원문에서 확인하세요.</small>"
        return (f'<li class="{"new" if new else ""}"><time>{v["posted"] or v["found"]+" 수집"}</time><div>'
          f'<h2><a href="{E(v["url"])}" target="_blank">{E(v["title"])}</a></h2>'
          f'<p>{"<b>전일 신규</b> " if new else ""}{E(v["org"])} / {E(", ".join(v["keys"]))}</p>{files}</div></li>')
    rows = "".join(card(k,v) for k,v in sorted(items.items(), key=lambda x: x[1]["posted"] or x[1]["found"], reverse=True))
    page = f'''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>공공디자인 평가위원 모집</title><style>
:root{{--bg:#f3f5f4;--fg:#17221f;--line:#c5cfcb;--a:#00694f;--hi:#ffd93d;color-scheme:light}}
@media(prefers-color-scheme:dark){{:root{{--bg:#121a18;--fg:#e7eeeb;--line:#34433e;--a:#5fd0ad;--hi:#6b5a00;color-scheme:dark}}}}
body{{background:var(--bg);color:var(--fg);font:16px/1.6 "Pretendard","Malgun Gothic",sans-serif;max-width:860px;margin:auto;padding:24px}}
h1{{font-size:30px;border-bottom:8px solid var(--a);padding-bottom:8px}}a{{color:var(--a)}}nav a{{margin-right:16px}}
input{{width:100%;box-sizing:border-box;padding:10px;margin:16px 0;font:inherit}}ul{{padding:0}}
li{{display:flex;gap:18px;padding:16px 0;border-bottom:1px solid var(--line)}}time{{flex:0 0 105px}}h2{{font-size:18px;margin:0}}p{{margin:4px 0}}
b{{background:var(--hi);padding:0 6px}}.f{{display:block}}@media(max-width:560px){{li{{display:block}}}}</style>
<h1>공공디자인 제안서 평가위원 모집</h1><p>마지막 확인 {now:%Y-%m-%d %H:%M}</p>
<nav>직접 확인: {"".join(f'<a href="{E(u)}" target="_blank">{n}</a>' for n,u in MANUAL)}</nav>
<input placeholder="기관명이나 공고명으로 찾기" oninput="for(const l of document.querySelectorAll('li'))l.style.display=l.textContent.includes(this.value)?'':'none'">
<ul>{rows or "<p>아직 수집된 공고가 없습니다. 아래 수집 상태를 확인하세요.</p>"}</ul>
<h3>수집 상태</h3>{"".join(f"<p>{E(n)}: {E(s)}</p>" for n,s in status)}'''
    (B/"index.html").write_text(page, "utf-8")

if __name__ == "__main__": main()
