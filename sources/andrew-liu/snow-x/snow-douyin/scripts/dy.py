#!/usr/bin/env python3
"""dy - Douyin (douyin.com) single-post downloader.

Why this exists: yt-dlp's Douyin extractor depends on the signed web API and
now fails with "Fresh cookies (not necessarily logged in) are needed" no
matter what cookies you feed it. The iesdouyin share page, however, still
server-renders `window._ROUTER_DATA` with a plain play URL. Swapping
/playwm/ -> /play/ in that URL returns the watermark-free file.

You need your OWN logged-in cookie. Put it in cookie.json in the user configuration directory
(see references/usage.md), or pass --cookie-file.

Usage:
    dy <share-text-or-url> [more ...] [-o OUTDIR] [--json] [--force] [--proxy URL]

Exit codes: 0 all good, 1 some failed, 2 bad arguments / nothing to do.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = Path.cwd() / "downloads"
CONFIG_DIR = (Path(os.environ["LOCALAPPDATA"]) / "snow-douyin"
              if os.environ.get("LOCALAPPDATA") else Path.home() / ".config" / "snow-douyin")
DEFAULT_COOKIE = CONFIG_DIR / "cookie.json"
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
SHARE_PATHS = ("video", "note", "slides")

ID_IN_URL = re.compile(r"(?:video|note|slides|share/(?:video|note|slides))/(\d{15,25})")
URL_RE = re.compile(r"https?://[^\s一-鿿，。！？、；：）】」]+")
BARE_ID = re.compile(r"(?<!\d)(\d{19})(?!\d)")
ROUTER_RE = re.compile(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", re.S)

# Douyin answers a rate-limited client with a 200 plus a ~2.5KB Argus anti-bot
# shell instead of the share page. It looks like success, so it has to be
# detected by content rather than by status code.
BLOCK_MARKERS = ("argus-csp-token", "_$jsvmprt", "verify-center", "captcha")

COOKIE_TEMPLATE = {
    "cookie": "",
    "_help": (
        "把你在浏览器里登录抖音后拿到的 Cookie 整串粘贴到 cookie 字段里。"
        "获取方法见 references/usage.md。这个文件只放在本机，不要发给别人。"
    ),
}


# ---------------------------------------------------------------- targets ----

def extract_targets(text: str) -> list[tuple[str, str]]:
    """Pull douyin targets out of a URL or a whole pasted share message."""
    found: list[tuple[str, str]] = []
    for raw in URL_RE.findall(text):
        url = raw.rstrip(".,;:!?)'\"")
        host = (urlsplit(url).hostname or "").lower()
        if not (host == "douyin.com" or host.endswith(".douyin.com") or host == "iesdouyin.com" or host.endswith(".iesdouyin.com")):
            continue
        m = ID_IN_URL.search(url)
        if m:
            found.append(("id", m.group(1)))
        elif host == "v.douyin.com":
            found.append(("url", url))
    if not found:
        m = BARE_ID.search(text)
        if m:
            found.append(("id", m.group(1)))
    seen, out = set(), []
    for item in found:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ----------------------------------------------------------------- session ---

def make_session(proxy: str | None, cookie: str = "") -> requests.Session:
    s = requests.Session()
    s.trust_env = False  # douyin is domestic; a system proxy only gets in the way
    s.headers.update({
        "User-Agent": MOBILE_UA,
        "Referer": "https://www.douyin.com/",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    if cookie:
        for part in cookie.split(";"):
            key, sep, value = part.strip().partition("=")
            if sep and key:
                for domain in (".douyin.com", ".iesdouyin.com"):
                    s.cookies.set(key, value, domain=domain, path="/", secure=True)
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    return s


def load_cookie(explicit: str | None) -> str:
    """Use the user's own logged-in Douyin cookie.

    Lookup order: --cookie-file > $DY_COOKIE_FILE > the user configuration directory cookie.json. Anonymous share-page requests get a 2.5KB Argus anti-bot shell
    after a few hits; the same request carrying cookies returns the real page.
    """
    if explicit is not None:
        if not explicit:
            return ""  # --cookie-file "" forces anonymous mode
        path = Path(explicit)
    elif os.environ.get("DY_COOKIE_FILE"):
        path = Path(os.environ["DY_COOKIE_FILE"])
    else:
        path = DEFAULT_COOKIE
    if not path.exists():
        return ""
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("cookie") or "")
    except Exception:  # noqa: BLE001 - a broken cookie file just means anonymous
        return ""


def open_target(s: requests.Session, kind: str, value: str) -> tuple[str, str | None]:
    """Turn an input into (aweme_id, html).

    html is returned when following a short link already lands on a signed
    share page, so the same response can be parsed instead of asking again.
    """
    if kind == "id":
        return value, None
    r = s.get(value, allow_redirects=True, timeout=30)
    m = ID_IN_URL.search(r.url) or re.search(r'"aweme_id"\s*:\s*"(\d+)"', r.text)
    if not m:
        raise RuntimeError(f"短链解析失败，最终地址是 {r.url}")
    html = r.text if "iesdouyin.com/share/" in r.url else None
    return m.group(1), html


def find_item(node, aweme_id: str):
    """Depth-first search for the post dict carrying aweme_id."""
    if isinstance(node, dict):
        if str(node.get("aweme_id")) == aweme_id and ("video" in node or "images" in node):
            return node
        for v in node.values():
            hit = find_item(v, aweme_id)
            if hit:
                return hit
    elif isinstance(node, list):
        for v in node:
            hit = find_item(v, aweme_id)
            if hit:
                return hit
    return None


def is_blocked(html: str) -> bool:
    return len(html) < 6000 and any(marker in html for marker in BLOCK_MARKERS)


def parse_item(html: str, aweme_id: str):
    m = ROUTER_RE.search(html)
    if not m:
        return None
    try:
        return find_item(json.loads(m.group(1)), aweme_id)
    except json.JSONDecodeError:
        return None


def fetch_item(s: requests.Session, aweme_id: str, first_html: str | None, max_wait: float) -> dict:
    """One sweep over the share page kinds; on anti-bot blocks, back off and re-sweep."""
    deadline = time.time() + max_wait
    delay = 4.0
    last = "未知错误"
    while True:
        blocked = False
        live_page = False
        if first_html:
            item = parse_item(first_html, aweme_id)
            if item:
                return item
            blocked = is_blocked(first_html)
            live_page = not blocked
            if blocked:
                last = "反爬拦截（Argus 壳页）"
            first_html = None
        if not blocked:
            for path in SHARE_PATHS:
                url = f"https://www.iesdouyin.com/share/{path}/{aweme_id}/"
                try:
                    r = s.get(url, timeout=30)
                except Exception as exc:  # noqa: BLE001 - network flakiness is expected
                    last = f"{path}: {exc!r}"
                    continue
                if is_blocked(r.text):
                    blocked = True
                    last = "反爬拦截（Argus 壳页）"
                    break
                live_page = True
                item = parse_item(r.text, aweme_id)
                if item:
                    return item
                last = f"{path} 页有数据但没这条作品"
                time.sleep(0.6)
        # A real page that simply lacks the post means deleted/private: don't spin.
        if live_page and not blocked and "没这条作品" in last:
            raise RuntimeError(f"这条作品取不到（{last}）；可能已删除、私密或仅粉丝可见")
        if time.time() + delay > deadline:
            raise RuntimeError(
                f"被抖音风控挡住了（{last}）。等 5-10 分钟再试；"
                "短时间内反复请求会把封禁时间越拖越长"
            )
        print(f"… 触发风控，{delay:.0f}s 后重试", file=sys.stderr)
        time.sleep(delay)
        # Preserve the user-provided domain-scoped cookies during backoff.
        delay = min(delay * 2.0, 30.0)


# ------------------------------------------------------------------ saving ---

def safe_name(text: str, limit: int = 60) -> str:
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", text or "")
    text = re.sub(r"\s+", "_", text.strip())
    return (text.strip("._ ") or "douyin")[:limit]


def candidate_urls(item: dict) -> list[str]:
    video = item.get("video") or {}
    raw: list[str] = []
    for key in ("play_addr", "play_addr_h264", "play_addr_lowbr"):
        addr = video.get(key)
        if isinstance(addr, dict):
            raw += addr.get("url_list") or []
    out: list[str] = []
    for u in raw:
        clean = u.replace("/playwm/", "/play/")
        for cand in (clean.replace("ratio=720p", "ratio=1080p"), clean, u):
            if cand not in out:
                out.append(cand)
    return out


def stream_to(s: requests.Session, url: str, dest: Path, min_bytes: int = 20_000) -> int | None:
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        with s.get(url, stream=True, timeout=90) as r:
            ctype = r.headers.get("Content-Type", "")
            if r.status_code != 200 or "video" not in ctype:
                return None
            with part.open("wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    if chunk:
                        fh.write(chunk)
        if part.stat().st_size < min_bytes:
            part.unlink(missing_ok=True)
            return None
        os.replace(part, dest)
        return dest.stat().st_size
    except Exception:  # noqa: BLE001
        part.unlink(missing_ok=True)
        return None


def probe(path: Path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30,
        ).stdout
        data = json.loads(out or "{}")
        info: dict = {"duration_s": round(float(data.get("format", {}).get("duration", 0)), 2)}
        for st in data.get("streams", []):
            if st.get("codec_type") == "video":
                info["width"], info["height"] = st.get("width"), st.get("height")
                break
        return info
    except Exception:  # noqa: BLE001
        return {}


# -------------------------------------------------------------------- main ---

def grab(s: requests.Session, kind: str, value: str, outdir: Path,
         force: bool, wait: float) -> dict:
    aweme_id, first_html = open_target(s, kind, value)
    item = fetch_item(s, aweme_id, first_html, wait)
    author = ((item.get("author") or {}).get("nickname")) or ""
    desc = (item.get("desc") or "").strip()
    base = f"{aweme_id}_{safe_name(desc)}"
    video = item.get("video") or {}
    has_video = bool((video.get("play_addr") or {}).get("url_list"))

    if has_video:
        dest = outdir / f"{base}.mp4"
        if dest.exists() and dest.stat().st_size > 20_000 and not force:
            size = dest.stat().st_size
            skipped = True
        else:
            size, skipped = None, False
            for url in candidate_urls(item):
                size = stream_to(s, url, dest)
                if size:
                    break
            if not size:
                raise RuntimeError("所有直链都下不动（可能被风控限流，稍后再试）")
        info = probe(dest)
        return {
            "ok": True, "aweme_id": aweme_id, "type": "video", "skipped": skipped,
            "title": desc, "author": author, "file": str(dest), "bytes": size,
            "watermark": False, **info,
        }

    images = item.get("images") or []
    if images:
        folder = outdir / base
        folder.mkdir(parents=True, exist_ok=True)
        files = []
        for i, img in enumerate(images, 1):
            urls = img.get("url_list") or []
            if not urls:
                continue
            dest = folder / f"{i:02d}.jpg"
            for url in urls:
                try:
                    with s.get(url, timeout=60) as r:
                        if r.status_code == 200 and r.content[:2] == b"\xff\xd8":
                            dest.write_bytes(r.content)
                            files.append(str(dest))
                            break
                except Exception:  # noqa: BLE001
                    continue
        if not files:
            raise RuntimeError("图文作品里的图片一张都没下下来")
        return {
            "ok": True, "aweme_id": aweme_id, "type": "image", "skipped": False,
            "title": desc, "author": author, "dir": str(folder),
            "count": len(files), "files": files,
        }

    reason = json.dumps(item.get("filter_detail") or {}, ensure_ascii=False)
    raise RuntimeError(f"这条作品没有视频也没有图片 {reason}".strip())


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="dy", description="下载抖音单条作品（视频/图文）")
    ap.add_argument("targets", nargs="*", help="分享文案、短链、视频页地址或 aweme_id")
    ap.add_argument("-o", "--out", default=str(DEFAULT_OUT), help="输出目录（默认：当前目录的 downloads/）")
    ap.add_argument("--json", action="store_true", help="只输出 JSON，方便程序解析")
    ap.add_argument("--force", action="store_true", help="已存在也重新下载")
    ap.add_argument("--proxy", default=None, help="走代理，例如 http://127.0.0.1:7897")
    ap.add_argument("--no-cookie", action="store_true",
                    help="不用 cookie（匿名请求，大概率被风控挡）")
    ap.add_argument("--cookie-file", default=None,
                    help="指定自己的 cookie JSON（默认读用户配置目录）")
    ap.add_argument("--wait", type=float, default=45.0,
                    help="触发风控后最多等多少秒再重试（默认 45，0 表示不重试）")
    ap.add_argument("--init-cookie", action="store_true",
                    help="生成 cookie.json 模板，然后按 references/usage.md 填入自己的 Cookie")
    ap.add_argument("--version", action="version", version="dy 1.3")
    args = ap.parse_args(argv)

    if args.init_cookie:
        cookie_path = Path(args.cookie_file or os.environ.get("DY_COOKIE_FILE") or DEFAULT_COOKIE)
        if cookie_path.exists():
            print(f"已存在：{cookie_path}")
        else:
            cookie_path.parent.mkdir(parents=True, exist_ok=True)
            cookie_path.write_text(
                json.dumps(COOKIE_TEMPLATE, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"已生成：{cookie_path}\n请打开它，把你的 Cookie 填进 cookie 字段（见 references/usage.md）")
        return 0

    if not args.targets:
        ap.print_help()
        return 2

    pairs: list[tuple[str, str]] = []
    for raw in args.targets:
        found = extract_targets(raw)
        if not found:
            print(f"跳过：这段文本里没找到抖音链接 -> {raw[:60]}", file=sys.stderr)
        pairs += found
    if not pairs:
        print("没有可下载的目标。用法：dy <分享链接或整段分享文案>", file=sys.stderr)
        return 2

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    cookie = "" if args.no_cookie else load_cookie(args.cookie_file)
    if not cookie and not args.no_cookie:
        print(
            f"⚠️ 没读到 Cookie（{DEFAULT_COOKIE} 不存在或为空）。\n"
            "   匿名请求很快会被抖音风控挡住。先运行 `dy --init-cookie`，"
            "再按 README 填入你自己的 Cookie。\n",
            file=sys.stderr,
        )
    s = make_session(args.proxy, cookie)
    results: list[dict] = []
    for index, (kind, value) in enumerate(pairs):
        if index:
            time.sleep(2.5)  # keep bulk runs under the rate radar
        try:
            res = grab(s, kind, value, outdir, args.force, args.wait)
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "input": value, "error": str(exc)}
        results.append(res)
        if not args.json and res.get("ok"):
            if res["type"] == "video":
                tag = "已存在，跳过" if res.get("skipped") else "下载完成"
                dims = f"{res.get('width')}×{res.get('height')} " if res.get("width") else ""
                dur = f"{res.get('duration_s')}s " if res.get("duration_s") else ""
                print(f"[{tag}] {res['aweme_id']}  {res.get('title', '')}")
                print(f"    {dims}{dur}{res['bytes'] / 1048576:.1f} MB  无水印")
                print(f"    {res['file']}")
            else:
                print(f"[下载完成] {res['aweme_id']}  图文 {res['count']} 张")
                print(f"    {res['dir']}")
        elif not args.json:
            print(f"[失败] {value}\n    {res['error']}", file=sys.stderr)

    ok = [r for r in results if r.get("ok")]
    if args.json:
        print(json.dumps({"ok": len(ok) == len(results), "count": len(ok),
                          "items": results}, ensure_ascii=True))
    elif len(ok) != len(results):
        print(f"\n{len(results) - len(ok)} 条失败 / 共 {len(results)} 条", file=sys.stderr)
    return 0 if len(ok) == len(results) else 1


if __name__ == "__main__":
    if not sys.stdout.isatty():
        # piped / captured by another agent: emit UTF-8 instead of the GBK locale
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
