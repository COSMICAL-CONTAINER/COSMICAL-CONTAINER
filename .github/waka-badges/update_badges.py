# -*- coding: utf-8 -*-
"""刷新 README.md 里两枚 WakaTime 徽章（Code Time / AI Code Time）。

取代第三方 anmol098/waka-readme-stats：数字来源、徽章 URL、提交信息都与它一致，
但只需要只读的 WakaTime OAuth Access Token，不需要任何个人 GitHub token
（提交用 Actions 自带的 GITHUB_TOKEN，不会过期）。

数字来源（与上游 sources/main.py 一致）：GET /users/current/stats/all_time
  - Code Time     = data.human_readable_total
  - AI Code Time  = data.categories 里 name == "AI Coding" 那项的 text（没有就不出这枚）

环境变量：
  WAKATIME_API_KEY   WakaTime OAuth Access Token（只读即可），不落盘、不回显

用法（固定读写当前目录的 README.md）：
  python update_badges.py            # 原地改写；数字没变就不写
  python update_badges.py --dry-run  # 只打印将写入的段落，不改文件
"""
import argparse, http.client, ipaddress, json, os, re, socket, sys, time
import urllib.request, urllib.error
from pathlib import Path
from urllib.parse import quote, urlsplit

API = "https://api.wakatime.com/api/v1/users/current/stats/all_time"
ALLOWED_SCHEME, ALLOWED_HOST = "https", "api.wakatime.com"
README = Path("README.md")
START_TEXT, END_TEXT = "<!--START_SECTION:waka-->", "<!--END_SECTION:waka-->"
BADGE_STYLE = "flat"
RETRY = 4
SECTION_RE = re.compile(re.escape(START_TEXT) + r".*?" + re.escape(END_TEXT), re.S)


def log(msg):
    print(msg, file=sys.stderr)


def _assert_public_ip(host):
    """解析域名并拒绝私网/环回/链路本地/保留地址（防 SSRF 与 DNS rebinding 落地）。"""
    for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP):
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            raise ValueError(f"目标域名解析到受限地址 {ip}，已拒绝请求")


def fetch_stats(token):
    """取 all_time 统计。429 / 5xx / 网络错误重试，401、403 等直接报错退出。"""
    u = urlsplit(API)
    if u.scheme != ALLOWED_SCHEME or u.hostname != ALLOWED_HOST:
        raise ValueError(f"非法请求地址: {API}")
    _assert_public_ip(u.hostname)
    req = urllib.request.Request(API, headers={
        "Authorization": "Bearer " + token, "User-Agent": "waka-badges/1.0"})
    for i in range(RETRY):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < RETRY - 1:
                time.sleep(min(int(e.headers.get("Retry-After", 5)), 60))
                continue
            if e.code >= 500 and i < RETRY - 1:
                time.sleep(3 * (i + 1))
                continue
            body = e.read()[:120].decode("utf-8", "replace")
            raise SystemExit(f"WakaTime API 返回 HTTP {e.code}: {body}")
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            if i < RETRY - 1:
                time.sleep(3 * (i + 1))
                continue
            raise SystemExit(f"WakaTime API 请求失败（已重试 {RETRY} 次）: {e}")
    raise SystemExit("WakaTime API 重试次数用尽")


def build_section(stats):
    """按上游格式拼 START/END 之间的内容：每枚徽章后跟两个换行。"""
    data = stats.get("data") or {}

    def badge(label, value):
        return (f"![{label}](http://img.shields.io/badge/{quote(label)}-{quote(str(value))}"
                f"-blue?style={quote(BADGE_STYLE)})")

    total = data.get("human_readable_total")
    if not total:
        raise SystemExit("WakaTime 没有返回 human_readable_total，拒绝写入空数字")
    pieces = [badge("Code Time", total)]
    # 没出过 AI 心跳的账号没有这一类，此时不出第二枚徽章（与上游一致）
    ai = next((c for c in data.get("categories") or []
               if c.get("name") == "AI Coding" and c.get("text")), None)
    if ai:
        pieces.append(badge("AI Code Time", ai["text"]))
    body = "".join(p + "\n\n" for p in pieces)
    return f"{START_TEXT}\n{body}\n{END_TEXT}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只打印将写入的段落，不改文件")
    args = ap.parse_args()

    token = os.environ.get("WAKATIME_API_KEY", "").strip()
    if not token:
        raise SystemExit("环境变量 WAKATIME_API_KEY 为空：仓库 secret 里要放 WakaTime OAuth Access Token")

    section = build_section(fetch_stats(token))
    readme = README.read_bytes().decode("utf-8")  # 字节级原样读入，保留换行符风格
    if not SECTION_RE.search(readme):
        raise SystemExit(f"{README} 里找不到 {START_TEXT} … {END_TEXT} 标记")
    if "\r\n" in readme:
        section = section.replace("\n", "\r\n")
    new_readme = SECTION_RE.sub(lambda m: section, readme, count=1)

    if args.dry_run:
        print(section)
    elif new_readme != readme:
        README.write_bytes(new_readme.encode("utf-8"))
        log("README 已更新")
    else:
        log("数字没变，不写文件")


if __name__ == "__main__":
    main()
