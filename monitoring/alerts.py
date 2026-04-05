"""
Alert System
Telegram bot alerts for risk signals and system errors.

Setup:
  1. Create a Telegram bot via @BotFather
  2. Get the bot token and your chat ID
  3. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env

Alert rules:
  - Risk Level 4+: immediate alert
  - Risk Level 3: alert if repeated within 1 hour
  - System errors: immediate alert
"""

import logging
import os
import time
from datetime import datetime, timezone

import requests

logger = logging.getLogger("alerts")

# Cooldown tracking to avoid spam
_last_alert_time: dict[str, float] = {}
COOLDOWN_SEC = 300  # 5 minutes between same-type alerts


def _get_config() -> tuple[str, str]:
    """Get Telegram bot config from environment."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    return token, chat_id


def _send_telegram(message: str) -> bool:
    """Send a message via Telegram bot."""
    token, chat_id = _get_config()
    if not token or not chat_id:
        logger.warning("Telegram not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID missing)")
        print(f"[ALERT] {message.encode('ascii', errors='replace').decode()}")
        return False

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "Markdown",
            },
            timeout=10,
        )
        resp.raise_for_status()
        return True
    except Exception as e:
        logger.error(f"Telegram send failed: {e}")
        print(f"[ALERT FAILED] {message}")
        return False


def _check_cooldown(alert_type: str) -> bool:
    """Check if we're in cooldown for this alert type."""
    last = _last_alert_time.get(alert_type, 0)
    if time.time() - last < COOLDOWN_SEC:
        return False
    _last_alert_time[alert_type] = time.time()
    return True


def send_telegram_alert(signal) -> bool:
    """
    Send risk alert based on signal.

    Args:
        signal: SimulationSignal or dict with risk_level, direction_score, etc.
    """
    if hasattr(signal, "model_dump"):
        s = signal.model_dump()
    elif isinstance(signal, dict):
        s = signal
    else:
        return False

    risk = s.get("risk_level", 1)

    if risk < 3:
        return False

    alert_type = f"risk_{risk}"
    if not _check_cooldown(alert_type):
        logger.debug(f"Alert cooldown active for {alert_type}")
        return False

    direction = s.get("direction_score", 0)
    cascade = s.get("cascade_probability", 0)
    cascade_path = s.get("dominant_cascade_path", "none")

    # Direction label
    if direction < -0.3:
        dir_label = "BEARISH"
    elif direction > 0.3:
        dir_label = "BULLISH"
    else:
        dir_label = "NEUTRAL"

    # Risk emoji
    risk_emoji = {3: "\u26a0\ufe0f", 4: "\ud83d\udea8", 5: "\ud83d\udd34"}
    emoji = risk_emoji.get(risk, "\u2139\ufe0f")

    # Agent summary
    aa = s.get("agent_actions", {})
    agent_lines = []
    for atype in ["hedge_fund", "market_maker", "etf", "onchain"]:
        a = aa.get(atype, {})
        action = a.get("action", "neutral")
        mag = a.get("magnitude", "none")
        agent_lines.append(f"  {atype}: {action} ({mag})")

    # Action recommendation
    actions = {
        3: "Consider position reduction",
        4: "Halt new entries, reduce exposure",
        5: "Close positions, defensive mode",
    }

    msg = (
        f"{emoji} *MiroFish Risk Level {risk}*\n"
        f"\n"
        f"Direction: {direction:+.4f} ({dir_label})\n"
        f"Cascade Prob: {cascade:.2f}\n"
        f"Path: {cascade_path}\n"
        f"\n"
        f"*Agents:*\n"
        + "\n".join(agent_lines) + "\n"
        f"\n"
        f"*Action:* {actions.get(risk, 'Monitor')}\n"
        f"\n"
        f"_Consensus: {s.get('simulation_metadata', {}).get('consensus_rate', 0):.0%} "
        f"({s.get('simulation_metadata', {}).get('num_runs', 0)} runs)_"
    )

    return _send_telegram(msg)


def send_error_alert(error_message: str) -> bool:
    """Send system error alert."""
    if not _check_cooldown("error"):
        return False

    msg = (
        f"\u274c *MiroFish System Error*\n"
        f"\n"
        f"{error_message}\n"
        f"\n"
        f"_Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}_"
    )

    return _send_telegram(msg)


def send_startup_alert() -> bool:
    """Send notification that the scheduler has started."""
    msg = (
        f"\u2705 *MiroFish Smart Money*\n"
        f"Scheduler started successfully.\n"
        f"_Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}_"
    )
    return _send_telegram(msg)
