#!/usr/bin/env python3
"""ビルドしたサイトを Windows 側の Chrome で開き、幅ごとにスクリーンショットと計測値を取る。

WSL2（NAT）では、Windows 側の Chrome の DevTools ポート（loopback）に WSL から届かない。
そのため、Chrome の起動は WSL から行い、DevTools の操作は Windows の PowerShell
（scripts/browser_cdp.ps1）が行う。Python は標準ライブラリだけを使う。

使い方:
  python3 scripts/build.py
  python3 scripts/browser_check.py --out <保存先> [--pages index,levels/integration-testing] [--widths 1280,390,360]
  python3 scripts/browser_check.py --out <保存先> --pages levels/integration-testing --widths 1280,390 --sections

--sections を付けると、ページと幅ごとに、h2 の節（冒頭を含む）を1つずつ切り出した画像も保存する。
ファイル名は <ページ>_w<幅>_s<節の順番>-<節の id>_<分割の番号>.png。節が長ければ、上限の高さで続きの画像に分ける。
どの画像がどの節かは、標準出力と <保存先>/sections.json に出す。レビュー担当に渡す画面はこれにする。

保存先はリポジトリの外にする（スクリーンショットは git に入れない）。
終了時に、このスクリプトが起動した http.server と Chrome だけを止める。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INIT = "/init"
CHROME = "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
EDGE = "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
PS = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
WORK_WSL = Path("/mnt/c/Users/Public")  # Windows 側の作業場所（UNC パスは PowerShell で使えない）
WORK_WIN = "C:\\Users\\Public"

DEFAULT_PAGES = ["index", "levels/integration-testing", "design/what-to-test",
                 "techniques/boundary-value-analysis", "about/labels", "search"]
DEFAULT_WIDTHS = [1280, 390, 360]

# ページの計測。横にはみ出す要素は、overflow-x が auto/scroll の枠の中にあるものを除いて数える。
MEASURE = r"""(function(){
  var de=document.documentElement, vw=window.innerWidth;
  function clipped(el){
    for(var p=el.parentElement;p&&p!==document.body;p=p.parentElement){
      var o=getComputedStyle(p).overflowX; if(o==='auto'||o==='scroll'||o==='hidden') return true;
    } return false;
  }
  var over=[];
  document.querySelectorAll('body *').forEach(function(el){
    var r=el.getBoundingClientRect();
    if(r.width>0 && r.right>vw+1 && !clipped(el) && getComputedStyle(el).position!=='fixed'){
      over.push(el.tagName.toLowerCase()+(el.className&&typeof el.className==='string'?'.'+el.className.split(' ')[0]:'')+' right='+Math.round(r.right));
    }});
  var scrollers=[]; document.querySelectorAll('body *').forEach(function(el){
    var o=getComputedStyle(el).overflowX;
    if((o==='auto'||o==='scroll') && el.scrollWidth>el.clientWidth+1) scrollers.push(el.tagName.toLowerCase()+(typeof el.className==='string'&&el.className?'.'+el.className.split(' ')[0]:'')+' '+el.clientWidth+'/'+el.scrollWidth);});
  var b=getComputedStyle(document.body), h1=document.querySelector('h1');
  var nav=document.getElementById('site-nav'), tg=document.querySelector('.nav-toggle');
  return {innerWidth:vw, docScrollWidth:de.scrollWidth, bodyScrollWidth:document.body.scrollWidth,
    hOverflow: de.scrollWidth>vw+1, overflowingElements: over.slice(0,12), innerScrollers: scrollers.slice(0,12),
    bodyFont:b.fontFamily, bodyFontSize:b.fontSize, lineHeight:b.lineHeight,
    h1Font: h1?getComputedStyle(h1).fontSize:null,
    navDisplay: nav?getComputedStyle(nav).display:null, navLeft: nav?Math.round(nav.getBoundingClientRect().left):null,
    toggleDisplay: tg?getComputedStyle(tg).display:null, toggleExpanded: tg?tg.getAttribute('aria-expanded'):null,
    tables:document.querySelectorAll('table').length, svgs:document.querySelectorAll('svg').length,
    mermaidBlocks:document.querySelectorAll('.mermaid,pre.mermaid').length,
    mermaidRendered:document.querySelectorAll('.mermaid svg').length,
    pre:document.querySelectorAll('pre').length, details:document.querySelectorAll('details').length,
    brokenImages:Array.prototype.filter.call(document.images,function(i){return i.complete&&i.naturalWidth===0}).length,
    title:document.title};
})()"""

# 操作の例。search は検索語を入れて結果の件数を返す。
ACT_MENU = ("(function(){var t=document.querySelector('.nav-toggle'); if(!t||getComputedStyle(t).display==='none') return 'toggle-hidden';"
            "t.click(); return 'expanded='+t.getAttribute('aria-expanded');})()")
ACT_DETAILS = ("(function(){var d=document.querySelectorAll('details'); d.forEach(function(x){x.open=true}); return 'details-opened='+d.length;})()")
ACT_SCROLL = ("(function(){var w=document.querySelectorAll('.table-wrap,pre,figure.diagram'); var n=0; w.forEach(function(x){if(x.scrollWidth>x.clientWidth+1){x.scrollLeft=Math.round((x.scrollWidth-x.clientWidth)/2); n++;}});"
              "return 'scrolled-to-middle='+n;})()")
ACT_SEARCH = ("(function(){var i=document.querySelector('input[type=search]'); return i?('search-value='+i.value):'no-search-input';})()")


def start_server(port):
    p = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "-d", str(ROOT / "_site")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p


def ps_cmd(command):
    return subprocess.run([INIT, PS, "-NoProfile", "-Command", command], cwd=str(WORK_WSL),
                          capture_output=True, timeout=120)


def kill_chrome(marker):
    ps_cmd("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' or Name='msedge.exe'\" | "
           f"Where-Object {{$_.CommandLine -match '{marker}'}} | "
           "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="スクリーンショットの保存先（リポジトリの外）")
    ap.add_argument("--pages", default=",".join(DEFAULT_PAGES))
    ap.add_argument("--widths", default=",".join(map(str, DEFAULT_WIDTHS)))
    ap.add_argument("--port", type=int, default=8000, help="http.server のポート")
    ap.add_argument("--cdp-port", type=int, default=9333)
    ap.add_argument("--browser", choices=["chrome", "edge"], default="chrome")
    ap.add_argument("--clip-selector", help="この CSS セレクターの要素から撮る（長いページの一部を見る）")
    ap.add_argument("--clip-height", type=int, default=1400)
    ap.add_argument("--tag", default="", help="ファイル名の後ろに付ける")
    ap.add_argument("--max-height", type=int, default=12000)
    ap.add_argument("--sections", action="store_true", help="h2 の節ごとに切り出した画像も保存する（sections.json に一覧）")
    ap.add_argument("--section-max-height", type=int, default=0,
                    help="節の画像1枚の高さの上限。0なら幅1280以上は3000、それ未満は4000")
    args = ap.parse_args()

    if not (ROOT / "_site").is_dir():
        sys.exit("_site がありません。先に python3 scripts/build.py を実行してください")
    out = Path(args.out).resolve()
    if ROOT in out.parents or out == ROOT:
        sys.exit("保存先はリポジトリの外にしてください")
    out.mkdir(parents=True, exist_ok=True)

    run = uuid.uuid4().hex[:8]
    work = WORK_WSL / f"stg-{run}"
    work.mkdir()
    marker = f"stg-{run}"
    jobs = []
    for page in args.pages.split(","):
        for w in [int(x) for x in args.widths.split(",")]:
            mobile = w < 800
            url = f"http://localhost:{args.port}/{page}.html"
            if page == "search":
                url += "?q=" + "境界値"
            base = {"url": url, "width": w, "height": 844 if mobile else 900, "mobile": mobile,
                    "measure": MEASURE, "settle": 1500, "maxHeight": args.max_height}
            if args.clip_selector:
                base.update(clipSelector=args.clip_selector, clipHeight=args.clip_height)
            tag = page.replace("/", "_")
            jobs.append({**base, "name": f"{tag}-{w}{args.tag}", "actions": [ACT_SEARCH] if page == "search" else []})
            if mobile and page != "search":
                jobs.append({**base, "name": f"{tag}-{w}-menu", "actions": [ACT_MENU], "maxHeight": 1600})
            if mobile and page != "search":
                jobs.append({**base, "name": f"{tag}-{w}-scrolled", "actions": [ACT_SCROLL]})
            if mobile and w == 390 and page != "search":
                jobs.append({**base, "name": f"{tag}-{w}-details", "actions": [ACT_DETAILS]})
            if args.sections and page != "search":
                limit = args.section_max_height or (4000 if mobile else 3000)
                jobs.append({**base, "name": f"{tag}-{w}-sections", "sections": True, "page": page,
                             "sectionPrefix": page.replace("/", "-"), "sectionMaxHeight": limit})

    (work / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8-sig")
    # Windows PowerShell 5.1 は BOM のない UTF-8 を読み違えるため、BOM つきで置く
    (work / "browser_cdp.ps1").write_text((ROOT / "scripts" / "browser_cdp.ps1").read_text(encoding="utf-8"), encoding="utf-8-sig")

    server = start_server(args.port)
    chrome_log = open(os.devnull, "wb")
    exe = CHROME if args.browser == "chrome" else EDGE
    try:
        time.sleep(1)
        subprocess.Popen([INIT, exe, "--headless=new", "--disable-gpu", "--no-first-run",
                          f"--user-data-dir={WORK_WIN}\\{marker}", f"--remote-debugging-port={args.cdp_port}",
                          "about:blank"], cwd=str(WORK_WSL), stdout=chrome_log, stderr=chrome_log,
                         stdin=subprocess.DEVNULL, start_new_session=True)
        r = subprocess.run([INIT, PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", f"{WORK_WIN}\\{marker}\\browser_cdp.ps1",
                            "-Port", str(args.cdp_port), "-Jobs", f"{WORK_WIN}\\{marker}\\jobs.json", "-Out", f"{WORK_WIN}\\{marker}"],
                           cwd=str(WORK_WSL), capture_output=True, timeout=900)
        if r.returncode != 0:
            sys.stderr.write(r.stdout.decode("cp932", "replace") + r.stderr.decode("cp932", "replace"))
        res = work / "results.json"
        if not res.exists():
            sys.exit("results.json ができませんでした")
        for p in work.glob("*.png"):
            shutil.copy(p, out / p.name)
        shutil.copy(res, out / "results.json")
    finally:
        kill_chrome(marker)
        server.terminate()
        time.sleep(1)
        shutil.rmtree(work, ignore_errors=True)

    data = json.loads((out / "results.json").read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = [data]
    if args.sections:
        listing = []
        for d in data:
            secs = d.get("sections")
            if secs is None:
                continue
            if isinstance(secs, dict):
                secs = [secs]
            for s in secs:
                listing.append({"page": d.get("page"), "width": d["width"], **s})
        (out / "sections.json").write_text(json.dumps(listing, ensure_ascii=False, indent=2), encoding="utf-8")
        for s in listing:
            print(f"節 {s['page']} w{s['width']} #{s['index']:02d} {s['id']} ({s['part']}/{s['parts']}, h={s['height']}): {s['file']}")
        print(f"節の画像: {len(listing)} 枚。一覧: {out / 'sections.json'}")
    bad = 0
    for d in data:
        m = d["metrics"] or {}
        flag = "NG" if (m.get("hOverflow") or d["consoleErrors"]) else "ok"
        bad += flag == "NG"
        print(f"{flag} {d['name']}: vw={m.get('innerWidth')} scrollW={m.get('docScrollWidth')} h={d['pageHeight']} "
              f"over={m.get('overflowingElements')} scrollers={m.get('innerScrollers')} "
              f"mermaid={m.get('mermaidRendered')}/{m.get('mermaidBlocks')} actions={d['actions']} errors={d['consoleErrors']}")
    print(f"スクリーンショット: {out}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
