"""Default blocklist entries and first-run data setup."""

from inblock_agent.blocker.store import BlockListStore
from inblock_agent.webguard.url_guard import DEFAULT_BLOCKED_DOMAINS

PRESETS = (
    {"id": "discord", "name": "Discord", "process_names": ["discord.exe"]},
    {
        "id": "steam",
        "name": "Steam",
        "process_names": ["steam.exe", "steamwebhelper.exe"],
    },
    {"id": "spotify", "name": "Spotify", "process_names": ["spotify.exe"]},
    {"id": "telegram", "name": "Telegram", "process_names": ["telegram.exe"]},
    {
        "id": "epic",
        "name": "Epic Games",
        "process_names": ["epicgameslauncher.exe"],
    },
    {"id": "instagram", "name": "Instagram", "process_names": ["instagram.exe"]},
    {"id": "tiktok", "name": "TikTok", "process_names": ["tiktok.exe"]},
)

def seed_default_data(store: BlockListStore) -> None:
    """Initialize a first-use list with the schema's website presets."""
    for domain in DEFAULT_BLOCKED_DOMAINS:
        if not any(website["domain"] == domain for website in store.list_websites()):
            store.add_website(domain)
