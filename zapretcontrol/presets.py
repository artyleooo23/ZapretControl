"""Готовые наборы доменов («семейства») для быстрого добавления.

Записи в списках zapret покрывают поддомены автоматически, поэтому здесь
указаны только корневые домены сервисов.
"""

from __future__ import annotations

FAMILIES: dict[str, dict] = {
    "youtube": {
        "title": "YouTube",
        "target": "include",
        "domains": [
            "youtube.com",
            "youtu.be",
            "youtube-nocookie.com",
            "googlevideo.com",
            "ytimg.com",
            "yt3.ggpht.com",
            "ggpht.com",
            "ytstatic.com",
            "youtubei.googleapis.com",
            "youtube.googleapis.com",
            "wide-youtube.l.google.com",
        ],
    },
    "discord": {
        "title": "Discord",
        "target": "include",
        "domains": [
            "discord.com",
            "discord.gg",
            "discord.gift",
            "discordapp.com",
            "discordapp.net",
            "discordcdn.com",
            "discord.media",
            "discordstatus.com",
        ],
    },
    "google": {
        "title": "Google (общий)",
        "target": "include",
        "domains": [
            "google.com",
            "google.ru",
            "gstatic.com",
            "googleapis.com",
            "googleusercontent.com",
            "googlesyndication.com",
            "google-analytics.com",
            "googletagmanager.com",
            "recaptcha.net",
        ],
    },
    "instagram": {
        "title": "Instagram / Facebook",
        "target": "include",
        "domains": [
            "instagram.com",
            "cdninstagram.com",
            "facebook.com",
            "fbcdn.net",
            "fb.com",
            "fb.watch",
            "messenger.com",
        ],
    },
    "twitter": {
        "title": "X / Twitter",
        "target": "include",
        "domains": ["x.com", "twitter.com", "twimg.com", "t.co", "ads-twitter.com"],
    },
    "telegram": {
        "title": "Telegram",
        "target": "include",
        "domains": [
            "telegram.org",
            "telegram.me",
            "t.me",
            "tdesktop.com",
            "telesco.pe",
            "telegram-cdn.org",
            "cdn-telegram.org",
            "web.telegram.org",
        ],
        # Telegram Desktop подключается к DC по IP, без SNI: нужен ipset.
        "ipset": [
            "91.108.4.0/22",
            "91.108.8.0/22",
            "91.108.12.0/22",
            "91.108.16.0/22",
            "91.108.20.0/22",
            "91.108.56.0/22",
            "149.154.160.0/20",
            "185.76.151.0/24",
        ],
    },
    "openai": {
        "title": "OpenAI / ChatGPT",
        "target": "include",
        "domains": [
            "openai.com",
            "chatgpt.com",
            "chat.com",
            "oaistatic.com",
            "oaiusercontent.com",
            "sora.com",
            "openai.azure.com",
        ],
    },
    "anthropic": {
        "title": "Claude / Anthropic",
        "target": "include",
        "domains": ["anthropic.com", "claude.ai", "claude.com", "claudeusercontent.com"],
    },
    "spotify": {
        "title": "Spotify",
        "target": "include",
        "domains": ["spotify.com", "scdn.co", "spotifycdn.com", "spotify.link", "spotifycharts.com"],
    },
    "soundcloud": {
        "title": "SoundCloud",
        "target": "include",
        "domains": ["soundcloud.com", "sndcdn.com", "soundcloud.cloud", "soundcloud.app.goo.gl"],
    },
    "twitch": {
        "title": "Twitch",
        "target": "include",
        "domains": ["twitch.tv", "ttvnw.net", "jtvnw.net", "twitchcdn.net"],
    },
    "reddit": {
        "title": "Reddit",
        "target": "include",
        "domains": ["reddit.com", "redd.it", "redditmedia.com", "redditstatic.com"],
    },
    "notion": {
        "title": "Notion",
        "target": "include",
        "domains": ["notion.so", "notion.site", "notionusercontent.com"],
    },
    "linkedin": {
        "title": "LinkedIn",
        "target": "include",
        "domains": ["linkedin.com", "licdn.com"],
    },
    "rutracker": {
        "title": "RuTracker",
        "target": "include",
        # static.rutracker.cc — картинки и стили; без него страница открывается криво.
        "domains": ["rutracker.org", "rutracker.net", "rutracker.nl", "rutracker.cc", "rutracker.me"],
    },
    "proton": {
        "title": "Proton Mail / VPN",
        "target": "include",
        "domains": ["proton.me", "protonmail.com", "protonvpn.com", "protonmail.ch"],
    },
    "torrent": {
        "title": "Трекеры (общий набор)",
        "target": "include",
        "domains": [
            "rutor.info",
            "nnmclub.to",
            "nnmstatic.win",
            "1337x.to",
            "thepiratebay.org",
            "yts.mx",
            "libgen.is",
            "z-lib.io",
        ],
    },
    "exclude-ru": {
        "title": "Исключения: RU-госуслуги и банки",
        "target": "exclude",
        "domains": [
            "gosuslugi.ru",
            "nalog.gov.ru",
            "mos.ru",
            "sberbank.ru",
            "sber.ru",
            "online.sberbank.ru",
            "tinkoff.ru",
            "tbank.ru",
            "alfabank.ru",
            "vtb.ru",
            "gazprombank.ru",
            "raiffeisen.ru",
            "psbank.ru",
            "yoomoney.ru",
            "qiwi.com",
            "mts.ru",
            "megafon.ru",
            "beeline.ru",
            "tele2.ru",
            "rt.ru",
            "mail.ru",
            "yandex.ru",
            "ya.ru",
            "vk.com",
            "ok.ru",
            "wildberries.ru",
            "ozon.ru",
            "avito.ru",
        ],
    },
    "exclude-local": {
        "title": "Исключения: локальные и служебные сети",
        "target": "exclude",
        "domains": ["localhost", "local", "lan", "router", "modem", "printer"],
    },
}


def family_titles() -> list[str]:
    return [f'{item["title"]}' for item in FAMILIES.values()]


def family_by_title(title: str) -> dict | None:
    for item in FAMILIES.values():
        if item["title"] == title:
            return item
    return None


def family_domains(key: str) -> list[str]:
    return list(FAMILIES.get(key, {}).get("domains", []))


def default_family_keys(target: str) -> list[str]:
    return [key for key, item in FAMILIES.items() if item["target"] == target]
