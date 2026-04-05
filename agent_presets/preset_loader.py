"""
Preset Loader
Converts agent presets into OASIS-compatible profile files (CSV for Twitter, JSON for Reddit).
"""

import csv
import json
import os
from typing import Optional

from .presets import ALL_PRESETS, HEDGE_FUND_PRESETS, MARKET_MAKER_PRESETS, ETF_PRESETS, ONCHAIN_PRESETS


def generate_twitter_csv(output_path: str, presets: Optional[list] = None) -> int:
    """Generate OASIS Twitter-format CSV from presets.

    CSV columns: user_id, name, username, user_char, description
    """
    presets = presets or ALL_PRESETS
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["user_id", "name", "username", "user_char", "description"])
        for i, p in enumerate(presets):
            # OASIS replaces newlines in user_char with spaces
            user_char = p["user_char"].replace("\n", " ").replace("\r", "")
            writer.writerow([
                i,
                p["name"],
                p["username"],
                user_char,
                p["bio"],
            ])
    return len(presets)


def generate_reddit_json(output_path: str, presets: Optional[list] = None) -> int:
    """Generate OASIS Reddit-format JSON from presets."""
    presets = presets or ALL_PRESETS
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    profiles = []
    for i, p in enumerate(presets):
        profiles.append({
            "user_id": i,
            "username": p["username"],
            "name": p["name"],
            "bio": p["bio"],
            "persona": p["user_char"],
            "profession": p.get("profession", "Finance"),
            "interested_topics": ["BTC", "crypto derivatives", "market structure", "risk management"],
        })

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(profiles, f, indent=2, ensure_ascii=False)
    return len(profiles)


def generate_agent_configs(presets: Optional[list] = None) -> list[dict]:
    """Generate simulation agent_configs section for simulation_config.json."""
    presets = presets or ALL_PRESETS
    configs = []
    for i, p in enumerate(presets):
        # Determine activity level based on agent type
        if p in HEDGE_FUND_PRESETS:
            activity = 0.8
            posts_per_hour = 2.0
        elif p in MARKET_MAKER_PRESETS:
            activity = 0.9  # MMs are very active
            posts_per_hour = 2.5
        elif p in ETF_PRESETS:
            activity = 0.5  # ETFs are less chatty
            posts_per_hour = 1.0
        else:  # On-chain
            activity = 0.7
            posts_per_hour = 1.5

        configs.append({
            "agent_id": i,
            "entity_name": p["name"],
            "activity_level": activity,
            "posts_per_hour": posts_per_hour,
            "agent_type": _get_agent_type(p),
        })
    return configs


def _get_agent_type(preset: dict) -> str:
    if preset in HEDGE_FUND_PRESETS:
        return "hedge_fund"
    elif preset in MARKET_MAKER_PRESETS:
        return "market_maker"
    elif preset in ETF_PRESETS:
        return "etf"
    else:
        return "onchain_protocol"


def summary() -> dict:
    """Return a summary of preset counts by type."""
    return {
        "hedge_fund": len(HEDGE_FUND_PRESETS),
        "market_maker": len(MARKET_MAKER_PRESETS),
        "etf": len(ETF_PRESETS),
        "onchain_protocol": len(ONCHAIN_PRESETS),
        "total": len(ALL_PRESETS),
    }
