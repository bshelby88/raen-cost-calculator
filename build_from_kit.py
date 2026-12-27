#!/usr/bin/env python3
"""build_from_kit.py - regenerate the RAEN Cost Simulator service table from the canonical kit.

Source of truth: ../../ops/growth/machine-buyer-kit/kit.json
  (written by machine-buyer-kit.py; every price_usdc is a raw HTTP 402 amount
   probed live on Base mainnet).

Writes: index.html
  - the JS block between the BEGIN/END markers below
      // BEGIN GENERATED SERVICE TABLE (build_from_kit.py)
      // END GENERATED SERVICE TABLE
  - the {{KIT_*}} tokens (counts, price range, data date, sha256, build date).

Services advertised elsewhere but absent from kit.json are listed in UNVERIFIED
with price: null and note "not in kit (no verified price)" - never an invented number.

Usage:
  python3 build_from_kit.py                  # rewrite index.html
  python3 build_from_kit.py --check          # exit 1 if index.html is stale (today's date)
  python3 build_from_kit.py --date 2026-12-26
  python3 build_from_kit.py --kit /path/to/kit.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX_HTML = HERE / "index.html"
KIT_REL = Path("../../ops/growth/machine-buyer-kit/kit.json")
KIT_LABEL = "RAEN/ops/growth/machine-buyer-kit/kit.json"
NOT_IN_KIT = "not in kit (no verified price)"

BEGIN_MARK = "// BEGIN GENERATED SERVICE TABLE (build_from_kit.py)"
END_MARK = "// END GENERATED SERVICE TABLE"

SERVICE_LABELS = {
    "raen-mcp-gateway": "RAEN MCP Gateway",
    "royal-ruby": "Royal Ruby",
    "contract-eye": "Contract Eye",
    "dispute-forge": "Dispute Forge",
    "nanobanana": "Nanobanana",
    "briefsnap": "BriefSnap",
    "sentry-forge": "Sentry Forge",
}

# Advertised elsewhere in the RAEN directory but absent from kit.json, so no
# verified price exists. Kept visible as price: null instead of a guessed number.
UNVERIFIED = [
    {"service": "nft-alpha", "label": "NFT Alpha", "endpoint": "https://nft-alpha-x402.fly.dev"},
    {"service": "tradingagents", "label": "TradingAgents", "endpoint": "https://tradingagents-x402.fly.dev"},
    {"service": "escrow", "label": "Escrow", "endpoint": "https://escrow-x402.fly.dev"},
    {"service": "vault-pro", "label": "Vault Pro", "endpoint": "https://vault-pro-x402.fly.dev"},
    {"service": "dispatch", "label": "Dispatch", "endpoint": "https://dispatch-x402.fly.dev"},
    {"service": "staci-tradingagents", "label": "Staci TradingAgents", "endpoint": "https://staci-tradingagents.fly.dev"},
    {"service": "dispute-forge-worker", "label": "Dispute Forge Worker", "endpoint": "https://dispute-forge-worker.raen.workers.dev"},
]


def find_kit() -> Path:
    override = os.environ.get("RAEN_KIT_JSON")
    if override:
        return Path(override).resolve()
    return (HERE / KIT_REL).resolve()


def load_kit(path: Path | None = None):
    path = Path(path) if path else find_kit()
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    kit = json.loads(raw.decode("utf-8"))
    if "entries" not in kit:
        raise SystemExit(f"{path} has no 'entries' array")
    return kit, sha


def fmt_usd(v: float) -> str:
    """$0.001 / $0.005 / $0.01 / $1.00 / $5.00 (at least 2 decimals, never rounds to $0.00)."""
    s = f"{v:.6f}".rstrip("0")
    if s.endswith("."):
        s += "00"
    elif len(s.split(".")[1]) == 1:
        s += "0"
    return "$" + s


def kit_rows(kit: dict):
    rows = []
    seen = set()
    for e in kit["entries"]:
        key = (e["service"], e["sku"])
        if key in seen:
            raise SystemExit(f"duplicate kit entry for service/sku {key}")
        seen.add(key)
        rows.append({
            "service": e["service"],
            "sku": e["sku"],
            "label": f"{SERVICE_LABELS.get(e['service'], e['service'])} — {e['sku']}",
            "price_usdc": e["price_usdc"],
        })
    if not rows:
        raise SystemExit("kit.json has no entries")
    rows.sort(key=lambda r: (r["price_usdc"], r["service"], r["sku"]))
    return rows


def build_meta(kit: dict, sha: str, rows, build_date: str) -> dict:
    return {
        "source": KIT_LABEL,
        "sha256": sha,
        "data_date": kit["generated_at"],
        "data_date_day": kit["generated_at"][:10],
        "generated": build_date,
        "network": kit["network"],
        "payTo": kit["payTo"],
        "price_usd_min": rows[0]["price_usdc"],
        "price_usd_max": rows[-1]["price_usdc"],
    }


def render_block(rows, meta: dict) -> str:
    header = [
        BEGIN_MARK,
        f"// source: {KIT_LABEL}",
        f"// sha256: {meta['sha256']}",
        f"// data date: {meta['data_date']} (kit.json generated_at)",
        f"// generation date: {meta['generated']}",
        "const KIT_META = " + json.dumps(meta, ensure_ascii=False) + ";",
    ]
    svc_entries = ["  " + json.dumps(r, ensure_ascii=False) for r in rows]
    unverified_entries = []
    for u in UNVERIFIED:
        entry: dict = dict(u)
        entry["price_usdc"] = None
        entry["note"] = NOT_IN_KIT
        unverified_entries.append("  " + json.dumps(entry, ensure_ascii=False))
    lines = header + [
        "const SVCS = [",
        ",\n".join(svc_entries),
        "];",
        "const UNVERIFIED = [",
        ",\n".join(unverified_entries),
        "];",
        END_MARK,
    ]
    return "\n".join(lines)


def tokens(rows, meta: dict) -> dict:
    services = sorted({r["service"] for r in rows})
    return {
        "{{KIT_SKU_COUNT}}": str(len(rows)),
        "{{KIT_SERVICE_COUNT}}": str(len(services)),
        "{{KIT_PRICE_MIN}}": fmt_usd(meta["price_usd_min"]),
        "{{KIT_PRICE_MAX}}": fmt_usd(meta["price_usd_max"]),
        "{{KIT_DATA_DATE}}": meta["data_date_day"],
        "{{KIT_SHA256}}": meta["sha256"],
        "{{KIT_BUILD_DATE}}": meta["generated"],
    }


def render_index(template: str, kit: dict, sha: str, build_date: str) -> str:
    rows = kit_rows(kit)
    meta = build_meta(kit, sha, rows, build_date)
    block = render_block(rows, meta)
    pattern = re.compile(re.escape(BEGIN_MARK) + r".*?" + re.escape(END_MARK), re.S)
    if len(pattern.findall(template)) != 1:
        raise SystemExit("index.html must contain exactly one BEGIN/END generated marker block")
    out = pattern.sub(lambda _m: block, template)
    for tok, val in tokens(rows, meta).items():
        out = out.replace(tok, val)
    leftover = re.findall(r"\{\{KIT_[A-Z0-9_]+\}\}", out)
    if leftover:
        raise SystemExit(f"unreplaced tokens in index.html: {leftover}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Regenerate cost-simulator/index.html from kit.json")
    ap.add_argument("--kit", default=None, help="path to kit.json (default: " + str(KIT_REL) + " relative to this dir)")
    ap.add_argument("--date", default=None, help="generation date YYYY-MM-DD (default: today)")
    ap.add_argument("--check", action="store_true", help="exit 1 if index.html is not what the generator would write")
    args = ap.parse_args(argv)

    kit_path = Path(args.kit).resolve() if args.kit else find_kit()
    kit, sha = load_kit(kit_path)
    build_date = args.date or date.today().isoformat()
    template = INDEX_HTML.read_text(encoding="utf-8")
    rendered = render_index(template, kit, sha, build_date)

    if args.check:
        if template == rendered:
            print(f"OK {INDEX_HTML.name} matches kit.json (sha256 {sha}, {len(kit['entries'])} entries, generated {build_date})")
            return 0
        print(f"STALE {INDEX_HTML.name} differs from generator output; run python3 build_from_kit.py", file=sys.stderr)
        return 1

    INDEX_HTML.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"Wrote {INDEX_HTML} from {KIT_LABEL} (sha256 {sha}, {len(kit['entries'])} kit entries, generated {build_date})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
