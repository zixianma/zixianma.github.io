#!/usr/bin/env python3
"""Refresh the GitHub-star and Hugging Face-download badges in index.html.

For each paper below, sums the stars of its GitHub repos and the all-time
downloads of its Hugging Face models + datasets, then rewrites the badges at
the end of that paper's link row (<p class="paper-links">).

Rules (same as the hand-made badges):
  - a star badge is shown only when the paper's repos have >= STAR_MIN stars,
    and a download badge only when there are >= DOWNLOAD_MIN downloads
  - numbers are rounded down: 746 -> "740+", 84,186 -> "84K+", 4.71M -> "4.7M+"
  - papers in HIGHLIGHT get the bold "impact-hl" style

If any source for a paper can't be fetched, that paper is left untouched and
the script exits with status 1 (other papers are still updated).

Usage: python3 scripts/update_impact.py   (set GITHUB_TOKEN for a higher API rate limit)
"""
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

INDEX = Path(__file__).resolve().parent.parent / "index.html"
STAR_MIN = 50
DOWNLOAD_MIN = 1000
USER_AGENT = "zixianma.github.io-impact-updater"

# Paper id (the <li id="..."> in index.html) -> sources.
# Downloads deliberately leave out repos that aren't this paper's release or whose
# counts look automated (Molmo2-ER and reformatted academic datasets,
# MolmoPoint-Vid-4B, TaskMeAnything-v1-eval-db, community quantizations/mirrors).
PAPERS = {
    "molmo2": {
        "github": ["allenai/molmo2"],
        "hf_models": ["allenai/Molmo2-8B", "allenai/Molmo2-4B", "allenai/Molmo2-O-7B",
                      "allenai/Molmo2-VideoPoint-4B"],
        "hf_datasets": ["allenai/Molmo2-SynMultiImageQA", "allenai/Molmo2-Cap",
                        "allenai/Molmo2-VideoCapQA", "allenai/Molmo2-VideoSubtitleQA",
                        "allenai/Molmo2-AskModelAnything", "allenai/Molmo2-VideoPoint",
                        "allenai/Molmo2-VideoCountEval", "allenai/Molmo2-VideoPointEval",
                        "allenai/Molmo2-MultiImageQA", "allenai/Molmo2-MultiImagePoint",
                        "allenai/Molmo2-VideoTrack", "allenai/Molmo2-VideoTrackEval",
                        "allenai/Molmo2-CapEval"],
    },
    "molmopoint": {
        # code lives in the Molmo2 repo, so no star badge of its own
        "hf_models": ["allenai/MolmoPoint-8B", "allenai/MolmoPoint-GUI-8B"],
        "hf_datasets": ["allenai/MolmoPoint-GUISyn", "allenai/MolmoPoint-TrackAny",
                        "allenai/MolmoPoint-TrackSyn"],
    },
    "vfig": {
        "github": ["RAIVNLab/VFig"],
        "hf_models": ["XunmeiLiu/VFIG-4B", "XunmeiLiu/VFIG-8B", "QijiaHe/VFIG-4B-SFT", "QijiaHe/VFIG-8B-SFT"],
        "hf_datasets": ["QijiaHe/VFIG-Data", "QijiaHe/VFIG-Bench"],
    },
    "svg": {
        "github": ["jamespark3922/SyntheticVG"],
        "hf_models": ["jamepark3922/robin-qwen2.5-3b"],
        "hf_datasets": ["jamepark3922/svg"],
    },
    "molmoweb": {
        "github": ["allenai/molmoweb"],
        "hf_models": ["allenai/MolmoWeb-4B", "allenai/MolmoWeb-8B", "allenai/MolmoWeb-4B-Native",
                      "allenai/MolmoWeb-8B-Native", "allenai/MolmoWeb-Pretrained-4B",
                      "allenai/MolmoWeb-Pretrained-8B"],
        "hf_datasets": ["allenai/MolmoWeb-SyntheticGround", "allenai/MolmoWeb-HumanSkills",
                        "allenai/MolmoWeb-SyntheticSkills", "allenai/MolmoWeb-HumanTrajs",
                        "allenai/MolmoWeb-SyntheticTrajs", "allenai/MolmoWeb-SyntheticQA"],
    },
    "action-decision-models": {
        "github": ["RAIVNLab/action-decision-models"],
        "hf_models": ["zixianma/ADM-Decoder-4B", "zixianma/ADM-Head-4M", "zixianma/Web-4B-ADM-RL",
                      "davidan03/Web-4B-ADM-RPO", "DanielYanCua/OSWorld-9B-SFT",
                      "QijiaHe/ADM-Decoder-4B-ALFWorld", "QijiaHe/ADM-Decoder-4B-WebShop",
                      "DanielYanCua/OSWorld-9B-ADM"],
        "hf_datasets": ["zixianma/ADM-Web-Data", "davidan03/ADM-Web-Preference-Data",
                        "DanielYanCua/ADM-OSWorld-Data", "QijiaHe/ADM-ALFWorld-Data",
                        "QijiaHe/ADM-WebShop-Data"],
    },
    "molmoweb2": {
        # code lives in the MolmoWeb repo, so no star badge of its own
        "hf_models": [f"allenai/molmoweb2_{size}{stage}" for size in ("27B", "9B", "4B", "2B")
                      for stage in ("", "_stage2", "_stage1")],
        "hf_datasets": ["allenai/MolmoWebMix2", "allenai/molmoweb2-rl-tasks",
                        "allenai/MolmoWebMix2-Grounding", "allenai/MolmoWebMix2-VQA"],
    },
    "render-attribution": {
        "github": ["render-attribution/render-attribution"],
        "hf_models": ["render-attribution/Qwen3-VL-4B-SFT-HTML", "render-attribution/RA-GRPO-SVG-4B",
                      "render-attribution/RA-GRPO-SVG-Code-4B", "render-attribution/RA-GRPO-TikZ-4B",
                      "render-attribution/RA-GRPO-HTML-4B"],
    },
    "interactive-visual-gym": {"github": ["SalesforceAIResearch/Interactive-Visual-Gym"],
                               "hf_datasets": ["michaelzch001/IVG-Bench"]},
    "latte": {
        "github": ["SalesforceAIResearch/LATTE"],
        "hf_models": ["Salesforce/llama3-clip-pretrained-mantis-taco-8b",
                      "Salesforce/llama3-siglip-mantis-taco-8b",
                      "Salesforce/qwen2-siglip-llava-ov-taco-7b"],
        "hf_datasets": ["Salesforce/cota-llava", "Salesforce/cota-mantis",
                        "Salesforce/program-cota-llava", "Salesforce/program-cota-mantis"],
    },
    "mnms": {
        "github": ["RAIVNLab/mnms"],
        "hf_datasets": ["zixianma/mnms", "zixianma/mnms_exec_results"],
    },
    "task-me-anything": {
        "github": ["JieyuZ2/TaskMeAnything"],
        # jieyuz2/TaskMeAnything-v1-source left out: its count is dominated by automated re-downloads
        "hf_datasets": ["weikaih/TaskMeAnything-v1-videoqa-random",
                        "weikaih/TaskMeAnything-v1-imageqa-random", "weikaih/TaskMeAnything-v1-imageqa-2024",
                        "weikaih/TaskMeAnything-v1-videoqa-2024"],
    },
    "sugarcrepe": {"github": ["RAIVNLab/sugar-crepe"]},
    "crepe": {"github": ["RAIVNLab/CREPE"]},
    "collaborative-effort": {"github": ["clinicalml/collaborative-effort-scaling"]},
    "model-sketching": {"github": ["StanfordHCI/ModelSketchBook"]},
}

# Badges shown in bold: (paper id, "stars" | "downloads")
HIGHLIGHT = {
    ("molmo2", "stars"), ("molmo2", "downloads"),
    ("molmoweb", "stars"), ("molmoweb", "downloads"),
    ("molmopoint", "downloads"),
    ("task-me-anything", "downloads"),
    ("latte", "downloads"),
}


def get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def github_stars(repo):
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return get_json(f"https://api.github.com/repos/{repo}", headers)["stargazers_count"]


def hf_downloads(kind, repo_id):
    data = get_json(f"https://huggingface.co/api/{kind}/{repo_id}?expand%5B%5D=downloadsAllTime")
    return data["downloadsAllTime"]


def fmt(n):
    """Round down so the badge never overstates: 98, 100, 740+, 3.7K+, 84K+, 4.7M+.
    The "+" appears only when rounding actually dropped something."""
    def trim(x):
        return f"{x:.1f}".rstrip("0").rstrip(".")
    if n < 100:
        return str(n)
    if n < 1_000:
        shown, label = n // 10 * 10, str(n // 10 * 10)
    elif n < 10_000:
        shown = n // 100 * 100
        label = f"{trim(shown / 1000)}K"
    elif n < 1_000_000:
        shown = n // 1000 * 1000
        label = f"{shown // 1000}K"
    else:
        shown = n // 100_000 * 100_000
        label = f"{trim(shown / 1_000_000)}M"
    return label if shown == n else label + "+"


def badges_html(pid, stars, downloads):
    out = []
    if stars is not None and stars >= STAR_MIN:
        cls = "impact impact-hl" if (pid, "stars") in HIGHLIGHT else "impact"
        out.append(f'<span class="{cls}" title="GitHub stars"><i class="fas fa-star"></i>{fmt(stars)}</span>')
    if downloads >= DOWNLOAD_MIN:
        cls = "impact impact-hl" if (pid, "downloads") in HIGHLIGHT else "impact"
        out.append(f'<span class="{cls}" title="Hugging Face downloads (models + data)">'
                   f'<i class="fas fa-download"></i>{fmt(downloads)}</span>')
    return "".join(out)


def collect(pid, src):
    stars = sum(github_stars(r) for r in src.get("github", [])) if src.get("github") else None
    downloads = (sum(hf_downloads("models", m) for m in src.get("hf_models", []))
                 + sum(hf_downloads("datasets", d) for d in src.get("hf_datasets", [])))
    return stars, downloads


def replace_badges(html, pid, new_badges):
    """Swap the impact badges in one paper's link row; returns (html, changed)."""
    visible = re.sub(r"<!--.*?-->", lambda m: " " * len(m.group(0)), html, flags=re.S)
    starts = [m.start() for m in re.finditer(rf'<li class="[^"]*\bpaper\b[^"]*" id="{re.escape(pid)}">', visible)]
    if len(starts) != 1:
        raise ValueError(f"expected one visible <li id=\"{pid}\">, found {len(starts)}")
    li_end = visible.index("</li>", starts[0])
    p_start = visible.index('<p class="paper-links">', starts[0], li_end)
    p_end = visible.index("</p>", p_start)
    row = html[p_start:p_end]
    links = re.sub(r'\s*<span class="impact[^"]*"[^>]*>.*?</span>', "", row, flags=re.S).rstrip()
    new_row = links + (f"\n\t\t\t\t\t\t\t{new_badges}\n\t\t\t\t\t\t" if new_badges else "")
    return html[:p_start] + new_row + html[p_end:], new_row != row


def main():
    html = INDEX.read_text()
    failed = []
    for pid, src in PAPERS.items():
        try:
            stars, downloads = collect(pid, src)
            html, changed = replace_badges(html, pid, badges_html(pid, stars, downloads))
        except Exception as e:  # network/API error or markup not found: leave this paper alone
            failed.append(pid)
            print(f"WARNING {pid}: {e}", file=sys.stderr)
            continue
        star_txt = "-" if stars is None else stars
        print(f"{pid:22s} stars={star_txt!s:>6}  downloads={downloads:>10,}  {'updated' if changed else 'unchanged'}")
    INDEX.write_text(html)
    if failed:
        print(f"Could not update: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
