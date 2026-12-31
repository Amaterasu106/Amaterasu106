#!/usr/bin/env python3
"""
Fetches live GitHub profile telemetry and release download counts for Amaterasu106
and generates animated Itachi-themed SVG cards:
  - assets/git-stats.svg
  - assets/download-graph.svg
Also syncs live metric counters in assets/sharingan-banner.svg and README.md.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OWNER = os.environ.get("GITHUB_OWNER", "Amaterasu106")
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def get_token() -> str:
    for env_key in ("GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    try:
        out = subprocess.check_output(["gh", "auth", "token"], text=True, stderr=subprocess.DEVNULL).strip()
        if out:
            return out
    except Exception:
        pass
    return ""


TOKEN = get_token()


def api_request(url: str, method: str = "GET", body: dict | None = None) -> dict | list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Amaterasu106-Profile-Updater",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_graphql_profile(owner: str) -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
              }
            }
          }
        }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
          totalCount
          nodes {
            name
            stargazerCount
            primaryLanguage { name }
            languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
              }
            }
          }
        }
      }
    }
    """
    res = api_request("https://api.github.com/graphql", method="POST", body={"query": query, "variables": {"login": owner}})
    if "errors" in res:
        raise RuntimeError(f"GraphQL error: {res['errors']}")
    return res["data"]["user"]


def fetch_release_downloads(owner: str, repo_names: list[str]) -> list[dict]:
    items = []
    for name in repo_names:
        try:
            releases = api_request(f"https://api.github.com/repos/{owner}/{name}/releases?per_page=100")
        except urllib.error.HTTPError:
            continue
        if not releases:
            continue
        total_dl = 0
        latest_tag = releases[0].get("tag_name", "v1.0.0")
        latest_date = releases[0].get("published_at", "")
        asset_count = 0
        for rel in releases:
            for asset in rel.get("assets", []):
                total_dl += int(asset.get("download_count", 0))
                asset_count += 1
        if asset_count > 0 or total_dl > 0:
            items.append({
                "name": name,
                "tag": latest_tag,
                "downloads": total_dl,
                "published_at": latest_date,
            })
    items.sort(key=lambda x: (-x["downloads"], x["name"].lower()))
    return items


def build_git_stats_svg(user_data: dict) -> str:
    contrib_col = user_data["contributionsCollection"]
    total_contribs = int(contrib_col["contributionCalendar"]["totalContributions"])
    total_commits = int(contrib_col["totalCommitContributions"])
    repos = user_data["repositories"]["nodes"]
    repo_count = int(user_data["repositories"]["totalCount"])
    total_stars = sum(int(r.get("stargazerCount", 0)) for r in repos)

    # Aggregate real language bytes
    lang_bytes: dict[str, int] = {}
    repo_lang_map: dict[str, str] = {}
    for r in repos:
        if r.get("primaryLanguage"):
            repo_lang_map[r["name"]] = r["primaryLanguage"]["name"]
        for edge in r.get("languages", {}).get("edges", []):
            lname = edge["node"]["name"]
            lang_bytes[lname] = lang_bytes.get(lname, 0) + int(edge["size"])

    total_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: -kv[1])[:4]
    lang_palette = ["#ef4444", "#dc2626", "#991b1b", "#71717a"]

    # Last 14 weeks (2 rows x 14 columns = 28 recent half-week/week buckets, or last 28 active days)
    weeks = contrib_col["contributionCalendar"]["weeks"][-14:]
    week_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    max_w = max(week_totals) if week_totals and max(week_totals) > 0 else 1

    # Also take last 28 days for a crisp 2x14 grid
    all_days = [d for w in weeks for d in w["contributionDays"]][-28:]
    max_d = max((d["contributionCount"] for d in all_days), default=1) or 1
    heat_colors = ["#18181b", "#450a0a", "#7f1d1d", "#b91c1c", "#ef4444"]

    heat_rects = []
    for idx, day in enumerate(all_days):
        cnt = day["contributionCount"]
        if cnt == 0:
            lvl = 0
        else:
            ratio = cnt / max_d
            lvl = 1 if ratio <= 0.25 else 2 if ratio <= 0.5 else 3 if ratio <= 0.75 else 4
        col = idx % 14
        row = idx // 14
        x = 28 + col * 33
        y = 186 + row * 28
        fill = heat_colors[lvl]
        delay = f"{(col * 0.12):.2f}s"
        anim = (
            f'<animate attributeName="opacity" values="0.6;1;0.6" dur="2.8s" begin="{delay}" repeatCount="indefinite"/>'
            if lvl > 0
            else ""
        )
        heat_rects.append(f'<rect x="{x}" y="{y}" width="24" height="22" rx="4" fill="{fill}">{anim}</rect>')

    lang_rows = []
    for idx, (lname, size) in enumerate(sorted_langs):
        pct = round((size / total_bytes) * 100, 1)
        bar_w = max(18, round((size / total_bytes) * 484))
        y_top = 86 + idx * 42
        color = lang_palette[idx % len(lang_palette)]
        delay = f"{idx * 0.15:.2f}s"
        lang_rows.append(
            f"""
            <text x="588" y="{y_top}" fill="#f4f4f5" font-size="12.5" font-weight="600">{html.escape(lname)}</text>
            <text x="1072" y="{y_top}" fill="#f87171" font-size="12.5" font-weight="700" text-anchor="end">{pct}%</text>
            <rect x="588" y="{y_top + 8}" width="484" height="10" rx="5" fill="#18181b"/>
            <rect x="588" y="{y_top + 8}" width="{bar_w}" height="10" rx="5" fill="{color}">
              <animate attributeName="width" from="0" to="{bar_w}" dur="0.9s" begin="{delay}" fill="freeze"/>
            </rect>
            """
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 272" width="100%" height="272">
  <defs>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b0608"/>
      <stop offset="55%" stop-color="#09090b"/>
      <stop offset="100%" stop-color="#140709"/>
    </linearGradient>
    <linearGradient id="topBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#dc2626" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ef4444" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="#dc2626" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
  </style>

  <rect width="1120" height="272" rx="16" fill="url(#cardBg)"/>
  <rect x="1" y="1" width="1118" height="270" rx="15" fill="none" stroke="#dc2626" stroke-opacity="0.32" stroke-width="1.4"/>
  <rect x="40" y="0" width="1040" height="2" fill="url(#topBeam)"/>
  <line x1="560" y1="24" x2="560" y2="248" stroke="#27272a" stroke-width="1.2"/>

  <!-- LEFT PANEL: TSUKUYOMI GIT PULSE -->
  <g class="mono">
    <text x="28" y="40" fill="#ef4444" font-size="12" font-weight="700" letter-spacing="1.8">TSUKUYOMI GIT PULSE</text>
    <text x="28" y="60" fill="#a1a1aa" font-size="12">Live GitHub Contributions, Commits &amp; Repository Stars</text>

    <rect x="28" y="76" width="118" height="68" rx="10" fill="#120b0d" stroke="#dc2626" stroke-opacity="0.28"/>
    <text x="42" y="98" fill="#a1a1aa" font-size="11.5">CONTRIBS</text>
    <text x="42" y="129" fill="#ef4444" font-size="24" font-weight="700">{total_contribs}</text>

    <rect x="158" y="76" width="118" height="68" rx="10" fill="#120b0d" stroke="#27272a"/>
    <text x="172" y="98" fill="#a1a1aa" font-size="11.5">COMMITS</text>
    <text x="172" y="129" fill="#fafafa" font-size="24" font-weight="700">{total_commits}</text>

    <rect x="288" y="76" width="118" height="68" rx="10" fill="#120b0d" stroke="#27272a"/>
    <text x="302" y="98" fill="#a1a1aa" font-size="11.5">REPOS</text>
    <text x="302" y="129" fill="#fafafa" font-size="24" font-weight="700">{repo_count}</text>

    <rect x="418" y="76" width="116" height="68" rx="10" fill="#120b0d" stroke="#dc2626" stroke-opacity="0.28"/>
    <text x="432" y="98" fill="#a1a1aa" font-size="11.5">STARS</text>
    <text x="432" y="129" fill="#f87171" font-size="24" font-weight="700">{total_stars} ★</text>

    <text x="28" y="172" fill="#a1a1aa" font-size="12">CHAKRA COMMIT CADENCE (LAST 28 DAYS)</text>
    <text x="488" y="172" fill="#ef4444" font-size="12" text-anchor="end">ACTIVE</text>
    {''.join(heat_rects)}
  </g>

  <!-- RIGHT PANEL: CHAKRA LANGUAGE MIX -->
  <g class="mono">
    <text x="588" y="40" fill="#ef4444" font-size="12" font-weight="700" letter-spacing="1.8">CHAKRA LANGUAGE MIX</text>
    <text x="588" y="60" fill="#a1a1aa" font-size="12">Byte-weighted distribution across public repositories</text>
    {''.join(lang_rows)}
  </g>
</svg>
"""


def build_download_graph_svg(releases: list[dict], repo_lang_map: dict[str, str], owner: str = OWNER) -> str:
    total_downloads = sum(r["downloads"] for r in releases)
    max_dl = max((r["downloads"] for r in releases), default=1) or 1
    display_items = releases[:6]

    bar_rows = []
    for idx, item in enumerate(display_items):
        y = 92 + idx * 46
        dl = item["downloads"]
        share = round((dl / total_downloads) * 100, 1) if total_downloads > 0 else 0.0
        bar_w = max(20, round((dl / max_dl) * 330))
        lang = repo_lang_map.get(item["name"], "App")
        delay = f"{idx * 0.12:.2f}s"

        bar_rows.append(
            f"""
            <g>
              <text x="28" y="{y + 13}" fill="#fafafa" font-size="13" font-weight="700">{html.escape(item['name'])}</text>
              <text x="28" y="{y + 29}" fill="#71717a" font-size="11.5">{html.escape(item['tag'])} · {html.escape(lang)}</text>

              <rect x="176" y="{y + 6}" width="330" height="18" rx="6" fill="#14090b" stroke="#3f1016" stroke-width="1"/>
              <rect x="176" y="{y + 6}" width="{bar_w}" height="18" rx="6" fill="url(#flameBar)">
                <animate attributeName="width" from="0" to="{bar_w}" dur="0.95s" begin="{delay}" fill="freeze"/>
              </rect>
              <circle cx="{176 + bar_w - 5}" cy="{y + 15}" r="3" fill="#fecaca">
                <animate attributeName="opacity" values="0.3;1;0.3" dur="2s" begin="{delay}" repeatCount="indefinite"/>
              </circle>

              <text x="585" y="{y + 19}" fill="#fafafa" font-size="13" font-weight="700" text-anchor="end">{dl}</text>
              <text x="635" y="{y + 19}" fill="#f87171" font-size="12" text-anchor="end">{share}%</text>
            </g>
            """
        )

    # Trajectory Curve (oldest / smallest -> newest / highest cumulative)
    chronological = sorted(display_items, key=lambda x: x.get("published_at") or "")
    if not chronological:
        chronological = list(reversed(display_items))

    cum_points = []
    running = 0
    for item in chronological:
        running += item["downloads"]
        cum_points.append((item["name"], running))

    n_pts = len(cum_points)
    x_start, x_end = 716, 1072
    y_bottom, y_top = 315, 130
    max_cum = max((p[1] for p in cum_points), default=1) or 1

    coords = []
    for i, (name, cum_val) in enumerate(cum_points):
        px = x_start if n_pts == 1 else round(x_start + (i / (n_pts - 1)) * (x_end - x_start), 1)
        py = round(y_bottom - (cum_val / max_cum) * (y_bottom - y_top), 1)
        coords.append((name, cum_val, px, py))

    polyline_pts = " ".join(f"{px},{py}" for _, _, px, py in coords)
    area_pts = f"{coords[0][2]},{y_bottom} " + polyline_pts + f" {coords[-1][2]},{y_bottom}" if coords else ""

    node_svgs = []
    for i, (name, cum_val, px, py) in enumerate(coords):
        short_name = name[:8]
        is_last = i == len(coords) - 1
        r_dot = 6 if is_last else 4.5
        dot_fill = "#fafafa" if is_last else "#ef4444"
        label_fill = "#f87171" if is_last else "#a1a1aa"
        node_svgs.append(
            f"""
            <circle cx="{px}" cy="{py}" r="{r_dot}" fill="{dot_fill}" stroke="#ef4444" stroke-width="2.5">
              <animate attributeName="r" values="{r_dot};{r_dot + 2};{r_dot}" dur="2.4s" begin="{i * 0.25:.2f}s" repeatCount="indefinite"/>
            </circle>
            <text x="{px}" y="{y_bottom + 20}" fill="{label_fill}" font-size="11" text-anchor="middle">{html.escape(short_name)}</text>
            """
        )

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    y_mid = round((y_bottom + y_top) / 2)
    half_cum = round(max_cum / 2)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 390" width="100%" height="390">
  <defs>
    <linearGradient id="dlBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b0507"/>
      <stop offset="55%" stop-color="#09090b"/>
      <stop offset="100%" stop-color="#160609"/>
    </linearGradient>
    <linearGradient id="flameBar" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#450a0a"/>
      <stop offset="55%" stop-color="#b91c1c"/>
      <stop offset="100%" stop-color="#ef4444"/>
    </linearGradient>
    <linearGradient id="areaFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ef4444" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#ef4444" stop-opacity="0.02"/>
    </linearGradient>
    <linearGradient id="dlTopBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#dc2626" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ef4444" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="#dc2626" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    .draw-line {{
      stroke-dasharray: 900;
      stroke-dashoffset: 900;
      animation: drawPath 2.2s ease-out forwards;
    }}
    @keyframes drawPath {{
      to {{ stroke-dashoffset: 0; }}
    }}
  </style>

  <rect width="1120" height="390" rx="16" fill="url(#dlBg)"/>
  <rect x="1" y="1" width="1118" height="388" rx="15" fill="none" stroke="#dc2626" stroke-opacity="0.35" stroke-width="1.4"/>
  <rect x="40" y="0" width="1040" height="2" fill="url(#dlTopBeam)"/>

  <!-- HEADER -->
  <g class="mono">
    <text x="28" y="38" fill="#ef4444" font-size="12" font-weight="700" letter-spacing="1.8">AMATERASU RELEASE DOWNLOAD GRAPH</text>
    <text x="28" y="58" fill="#a1a1aa" font-size="12">Live GitHub Releases APK telemetry across {len(releases)} shipped applications</text>

    <text x="1092" y="42" fill="#fafafa" font-size="26" font-weight="800" text-anchor="end">{total_downloads}</text>
    <text x="1092" y="60" fill="#f87171" font-size="11.5" font-weight="700" text-anchor="end">TOTAL APK DOWNLOADS</text>
  </g>

  <line x1="28" y1="74" x2="1092" y2="74" stroke="#27272a" stroke-width="1"/>
  <line x1="654" y1="88" x2="654" y2="348" stroke="#27272a" stroke-width="1"/>

  <!-- LEFT: RANKED FLAME BARS -->
  <g class="mono">
    {''.join(bar_rows)}
  </g>

  <!-- RIGHT: CUMULATIVE GROWTH TRAJECTORY -->
  <g class="mono">
    <text x="676" y="102" fill="#ef4444" font-size="12" font-weight="700" letter-spacing="1.4">CUMULATIVE TRAJECTORY</text>
    <g stroke="#27272a" stroke-width="1" stroke-dasharray="4 4">
      <line x1="704" y1="{y_top}" x2="1088" y2="{y_top}"/>
      <line x1="704" y1="{y_mid}" x2="1088" y2="{y_mid}"/>
      <line x1="704" y1="{y_bottom}" x2="1088" y2="{y_bottom}"/>
    </g>
    <text x="698" y="{y_top + 4}" fill="#71717a" font-size="11" text-anchor="end">{max_cum}</text>
    <text x="698" y="{y_mid + 4}" fill="#71717a" font-size="11" text-anchor="end">{half_cum}</text>
    <text x="698" y="{y_bottom + 4}" fill="#71717a" font-size="11" text-anchor="end">0</text>

    <polygon points="{area_pts}" fill="url(#areaFill)"/>
    <polyline points="{polyline_pts}" fill="none" stroke="#ef4444" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" class="draw-line"/>
    {''.join(node_svgs)}
  </g>

  <!-- FOOTER METADATA -->
  <g class="mono" font-size="11.5">
    <text x="28" y="372" fill="#71717a">Source: api.github.com/repos/{html.escape(owner)}/*/releases</text>
    <text x="1092" y="372" fill="#71717a" text-anchor="end">Auto-synced: {now_str}</text>
  </g>
</svg>
"""


def update_banner_and_readme(total_downloads: int, total_contribs: int, repo_count: int, total_stars: int) -> None:
    banner_path = ASSETS / "sharingan-banner.svg"
    if banner_path.exists():
        text = banner_path.read_text(encoding="utf-8")
        text = re.sub(
            r'(<text id="chip-downloads"[^>]*>)[^<]*(</text>)',
            rf"\g<1>{total_downloads} DOWNLOADS\g<2>",
            text,
        )
        text = re.sub(
            r'(<text id="chip-contribs"[^>]*>)[^<]*(</text>)',
            rf"\g<1>{total_contribs} CONTRIBS\g<2>",
            text,
        )
        text = re.sub(
            r'(<text id="chip-repos"[^>]*>)[^<]*(</text>)',
            rf"\g<1>{repo_count} PUBLIC REPOS\g<2>",
            text,
        )
        banner_path.write_text(text, encoding="utf-8")

    readme_path = ROOT / "README.md"
    if readme_path.exists():
        readme = readme_path.read_text(encoding="utf-8")
        readme = re.sub(
            r"https://img\.shields\.io/badge/APK_DOWNLOADS-\d+-09090B",
            f"https://img.shields.io/badge/APK_DOWNLOADS-{total_downloads}-09090B",
            readme,
        )
        readme = re.sub(
            r"https://img\.shields\.io/badge/REPOSITORIES-\d+-09090B",
            f"https://img.shields.io/badge/REPOSITORIES-{repo_count}-09090B",
            readme,
        )
        readme = re.sub(
            r"https://img\.shields\.io/badge/STARS-\d+-09090B",
            f"https://img.shields.io/badge/STARS-{total_stars}-09090B",
            readme,
        )
        readme_path.write_text(readme, encoding="utf-8")


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    user_data = fetch_graphql_profile(OWNER)
    repos = user_data["repositories"]["nodes"]
    repo_names = [r["name"] for r in repos]
    repo_lang_map = {
        r["name"]: (r["primaryLanguage"]["name"] if r.get("primaryLanguage") else "App")
        for r in repos
    }

    releases = fetch_release_downloads(OWNER, repo_names)
    total_downloads = sum(r["downloads"] for r in releases)
    total_contribs = int(user_data["contributionsCollection"]["contributionCalendar"]["totalContributions"])
    repo_count = int(user_data["repositories"]["totalCount"])
    total_stars = sum(int(r.get("stargazerCount", 0)) for r in repos)

    (ASSETS / "git-stats.svg").write_text(build_git_stats_svg(user_data), encoding="utf-8")
    (ASSETS / "download-graph.svg").write_text(
        build_download_graph_svg(releases, repo_lang_map, OWNER),
        encoding="utf-8",
    )
    update_banner_and_readme(total_downloads, total_contribs, repo_count, total_stars)
    print(f"Updated SVGs for {OWNER}: {total_downloads} downloads, {total_contribs} contribs, {repo_count} repos, {total_stars} stars")


if __name__ == "__main__":
    main()
