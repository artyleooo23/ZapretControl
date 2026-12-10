"""ИИ-ассистент ZapretControl на базе открытой модели Qwen.

Внутри программы работает два уровня:

* **встроенный мозг** — небольшой офлайн-помощник на правилах. Он понимает
  приветствия, оскорбления, комплименты, просьбы «почини YouTube», «добавь
  сайт example.com», «включи YouTube WS», «включи VPN» и т. п. и запускает
  настоящие действия ZapretControl. Ему не нужен интернет и видеокарта.
* **Qwen** — открытая модель Alibaba (Qwen2.5), подключённая локально через
  Ollama или LM Studio. Она даёт свободный разговор и тоже умеет вызывать
  действия программы с помощью меток вида ``[[action:repair]]``.

Вес модели не встраивается в установщик: он занимает гигабайты и обновляется
отдельно. Кнопка «Как подключить Qwen» объясняет установку в два шага.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from . import core

SYSTEM_PROMPT = """Ты — Qwen, встроенный ИИ-ассистент программы ZapretControl.
Ты находишься внутри приложения ZapretControl: управляешь zapret (winws/winws2),
списками доменов, службой Windows, стратегиями обхода и VPN-клиентами.
Отвечай по-русски, коротко и по делу, дружелюбно, без канцелярита.
Ты знаешь, что пользователь видит вкладки «Простой режим», «Приложения», «Ремонт»,
«VPN», «ИИ-ассистент», «Домены и поддомены», «Стратегии и служба»,
«Обновления», «Настройки», «Диагностика», «Журнал».

Ты можешь выполнить действие, если в конце ответа добавишь РОВНО одну метку:
[[action:repair]] — починить доступ (YouTube, Discord, Telegram и др.)
[[action:check]] — проверить доступность сервисов
[[action:strategy]] — перебрать .bat-стратегии и закрепить рабочую
[[action:add:example.com]] — добавить сайт и его поддомены в обход
[[action:vpn:on]] — остановить zapret и запустить VPN-клиент
[[action:vpn:off]] — закрыть VPN и вернуть zapret
[[action:youtube_ws:disabled|ws-fake|ws-disorder|ws-disorder2]] — режим YouTube WS
[[action:stop]] — остановить winws
[[action:start]] — запустить обход
[[action:status]] — показать состояние
[[action:settings]] — открыть настройки
Не выдумывай результаты проверок: их выполняет программа, а не ты.
Если пользователь грубит — не обижайся, ответь спокойно и предложи помощь.
"""

#: Что ассистент умеет — используется и в справке, и в подсказках интерфейса.
ACTION_HELP = (
    "«почини YouTube и Discord» — добавить домены, ipset, перезапустить службу;\n"
    "«добавь сайт example.com» — домен, поддомены и проверка;\n"
    "«проверь всё» — честная проверка сервисов;\n"
    "«подбери стратегию» — перебор всех .bat;\n"
    "«включи YouTube WS» / «выключи YouTube WS» — режим для 2.x;\n"
    "«включи VPN» / «верни zapret» — переключение на VPN-клиент;\n"
    "«статус» — что сейчас происходит; «настройки» — расширенные настройки."
)

_GREETING_RE = re.compile(
    r"\b(привет\w*|здравств\w*|здарова\w*|хай|ку|доброе утро|добрый день|добрый вечер|hello|hi)\b",
    re.I,
)
_INSULT_RE = re.compile(
    r"\b(дурак\w*|дура|туп\w*|идиот\w*|дебил\w*|кретин\w*|глуп\w*|бесполезн\w*|убог\w*|"
    r"отстой|говно|херн\w*|сука|бля\w*|хуй\w*|пизд\w*|заткнись|fuck|stupid|idiot|useless)\b",
    re.I,
)
_COMPLIMENT_RE = re.compile(
    r"\b(молодец|умниц\w*|круто|супер|класс|лучш\w*|спасибо|благодар\w*|люблю|обожаю|"
    r"офигенн\w*|шикарн\w*|great|thanks|thank you|good job)\b",
    re.I,
)
_DOMAIN_RE = re.compile(
    r"(?<![\w.-])((?:https?://)?(?:[a-z0-9\u0400-\u04ff][a-z0-9\u0400-\u04ff-]*\.)+"
    r"[a-z\u0400-\u04ff]{2,})(?![\w.-])",
    re.I,
)


def _pick(options: list[str], text: str) -> str:
    """Детерминированно выбирает вариант ответа — без случайности в тестах."""
    return options[sum(map(ord, text)) % len(options)]


def parse_action(text: str) -> tuple[str, dict | None]:
    """Достаёт из ответа Qwen метку действия и убирает её из текста."""
    action = None
    match = re.search(r"\[\[action:([a-z_]+)(?::([^\]\s]+))?\]\]", text or "", re.I)
    if match:
        name, arg = match.group(1).lower(), (match.group(2) or "").strip()
        if name == "youtube_ws":
            action = {"name": "youtube_ws", "arg": arg or "ws-disorder"}
        elif name == "add":
            domain = core.normalize_domain(arg)
            action = {"name": "add", "arg": domain} if domain else None
        elif name == "vpn":
            action = {"name": "vpn", "arg": "off" if arg.lower() in {"off", "disable", "stop"} else "on"}
        elif name in {
            "repair",
            "check",
            "strategy",
            "stop",
            "start",
            "status",
            "settings",
        }:
            action = {"name": name, "arg": ""}
        text = (text[: match.start()] + text[match.end() :]).strip()
    return re.sub(r"\n{3,}", "\n\n", text).strip(), action


def _extract_domain(text: str) -> str | None:
    for match in _DOMAIN_RE.finditer(text):
        domain = core.site_root(match.group(1))
        if domain:
            return domain
    return None


def _detect_action(text: str) -> tuple[dict | None, str]:
    """Определяет команду пользователя. Возвращает (действие, нормализованный текст)."""
    low = text.lower().replace("ё", "е")

    # YouTube WS: «включи youtube ws», «ютуб ws выключи», «ws-disorder».
    if re.search(r"(youtube|ютуб|гугл|google)\s*(ws|вс)\b|\bws[- ]?(fake|disorder)", low):
        mode = "ws-disorder"
        if re.search(r"(выключ|отключ|disable|не надо|убери)", low):
            mode = "disabled"
        elif "fake" in low or "фейк" in low:
            mode = "ws-fake"
        elif re.search(r"(второй|вариант\s*2|disorder2|disorder\s*2)", low):
            mode = "ws-disorder2"
        return {"name": "youtube_ws", "arg": mode}, low

    # VPN.
    if re.search(r"\b(vpn|впн|впн-клиент|прокси)\b", low):
        if re.search(r"(выключ|отключ|закрой|останови|верни|назад|off|stop)", low):
            return {"name": "vpn", "arg": "off"}, low
        if re.search(r"(включ|запусти|подключ|on|start|переключ)", low):
            return {"name": "vpn", "arg": "on"}, low

    # Добавить сайт.
    if re.search(r"(добав|разблок|пропусти|закинь|внеси|открой доступ|хочу чтобы работал)", low):
        domain = _extract_domain(text)
        if domain:
            return {"name": "add", "arg": domain}, low

    # Заблокированный сайт без глагола: «сайт example.com не открывается».
    if re.search(r"(не работает|не открывается|заблокирован|блокировк)", low):
        domain = _extract_domain(text)
        if domain and not re.search(r"(youtube|ютуб|discord|дискорд|telegram|телеграм|spotify|instagram|rutracker|chatgpt|claude)", low):
            return {"name": "add", "arg": domain}, low

    if re.search(r"(подбер\w*|перебер\w*|выбрать)\s+стратег|стратеги\w*\s+(не работа|подбер)|подбор стратег", low) or low.strip() in {
        "стратегия",
        "подбери стратегию",
        "перебери стратегии",
    }:
        return {"name": "strategy", "arg": ""}, low

    if re.search(r"(почини|починить|исправь|исправить|ремонт|сделай чтобы работало|не работает|не открывается|заблокирован)", low):
        return {"name": "repair", "arg": ""}, low

    if re.search(r"(проверь|проверить|протестируй|диагностик|тест)", low):
        return {"name": "check", "arg": ""}, low

    if re.search(r"(статус|как дела|что с обходом|всё ли работает|что сейчас)", low):
        return {"name": "status", "arg": ""}, low

    if re.search(r"(настройк|настрой|параметр|конфиг)", low) and not re.search(r"(как|где|что)", low):
        return {"name": "settings", "arg": ""}, low

    if re.search(r"(останови|выключи|стоп|stop)", low) and re.search(r"(zapret|запрет|обход|winws|движок)", low):
        return {"name": "stop", "arg": ""}, low

    if re.search(r"(включи|запусти|подними|start)", low) and re.search(r"(zapret|запрет|обход|winws|движок)", low):
        return {"name": "start", "arg": ""}, low

    return None, low


def _status_text(context: dict | None) -> str:
    context = context or {}
    lines = ["Состояние ZapretControl:"]
    if context.get("zapret_dir"):
        lines.append(f"• zapret: {context['zapret_dir']}")
    if context.get("version"):
        lines.append(f"• версия сборки: {context['version']}")
    if context.get("service"):
        lines.append(f"• служба: {context['service']}")
    if context.get("engine") is not None:
        lines.append(f"• движок winws: {'работает' if context['engine'] else 'остановлен'}")
    if context.get("youtube_ws"):
        lines.append(f"• YouTube WS: {context['youtube_ws']}")
    if context.get("vpn") is not None:
        lines.append(f"• VPN: {'активен' if context['vpn'] else 'выключен'}")
    if context.get("admin") is not None:
        lines.append(f"• права: {'администратор' if context['admin'] else 'обычный пользователь'}")
    lines.append("")
    lines.append("Скажите «проверь всё», и я покажу, что реально открывается.")
    return "\n".join(lines)


class LocalBrain:
    """Офлайн-помощник: характер, команды и понимание контекста программы."""

    def reply(self, text: str, context: dict | None = None) -> dict:
        text = (text or "").strip()
        action, low = _detect_action(text)

        if action is not None:
            if action["name"] == "add":
                answer = (
                    f"Добавляю {action['arg']}: домен в список обхода, затем его поддомены и проверка. "
                    "Если сайт останется закрытым — переберу стратегии."
                )
            elif action["name"] == "repair":
                answer = (
                    "Запускаю ремонт: домены YouTube, Discord, Telegram и остальных сервисов, "
                    "ipset, перезапуск службы и честная проверка. Это займёт до минуты."
                )
            elif action["name"] == "check":
                answer = "Проверяю сервисы: DNS, TCP, сертификат и настоящую загрузку страницы."
            elif action["name"] == "strategy":
                answer = (
                    "Останавливаю службу и перебираю все .bat-стратегии. Закреплю ту, "
                    "при которой домены реально открываются."
                )
            elif action["name"] == "youtube_ws":
                reply_mode = {
                    "disabled": "Выключаю режим YouTube WS.",
                    "ws-fake": "Включаю YouTube WS в режиме ws-fake.",
                    "ws-disorder": "Включаю YouTube WS в режиме ws-disorder.",
                    "ws-disorder2": "Включаю YouTube WS в режиме ws-disorder2.",
                }[action["arg"]]
                answer = reply_mode + " Режим вшивается в команду службы, поэтому её нужно пересобрать и перезапустить."
            elif action["name"] == "vpn":
                answer = (
                    "Переключаюсь на VPN: останавливаю zapret и запускаю клиент. "
                    "Подключение включите в окне клиента."
                    if action["arg"] == "on"
                    else "Закрываю VPN-клиент и возвращаю службу zapret."
                )
            elif action["name"] == "status":
                answer = _status_text(context)
            elif action["name"] == "settings":
                answer = "Открываю расширенные настройки: тема, автозапуск, таймауты, Qwen, VPN и резервные копии."
            elif action["name"] == "stop":
                answer = "Останавливаю winws/winws2."
            else:
                answer = "Запускаю обход и применяю списки."
            if _GREETING_RE.search(text) and action["name"] != "status":
                answer = _pick(["Привет! ", "Здравствуйте! ", "На связи. "], text) + answer
            elif _INSULT_RE.search(text):
                answer = "Понимаю, что раздражает. " + answer
            return {"text": answer, "action": action, "source": "local"}

        if _INSULT_RE.search(text):
            return {
                "text": _pick(
                    [
                        "Эй, я же на вашей стороне 🙂 Если что-то не работает — скажите, что именно, и я попробую починить.",
                        "Спокойно: я не обижаюсь, я программа. Давайте лучше сделаем, чтобы YouTube открывался — скажите «почини».",
                        "Ругаться можно, но делу это не поможет. Напишите «проверь всё» — найдём, что сломалось.",
                    ],
                    text,
                ),
                "action": None,
                "source": "local",
            }

        if re.search(r"(как тебя зовут|кто ты|ты кто|твое имя|твоё имя|что ты такое)", low):
            return {
                "text": (
                    "Я Qwen — ИИ-ассистент внутри ZapretControl. Работаю на открытой модели Qwen "
                    "(или на встроенном мозге, если модель не подключена). Я вижу, где лежит zapret, "
                    "что со службой и какие списки заполнены, и могу этим управлять."
                ),
                "action": None,
                "source": "local",
            }

        if _GREETING_RE.search(text) and len(text) <= 40:
            return {
                "text": _pick(
                    [
                        "Привет! Я Qwen, ассистент ZapretControl. Скажите «почини YouTube» или «проверь всё» — займусь.",
                        "Здравствуйте! На связи Qwen внутри ZapretControl. Могу добавить сайт, починить сервисы, включить YouTube WS или VPN.",
                        "Приветствую! Обход настроен? Напишите «статус» — посмотрю, что происходит, и подскажу дальше.",
                    ],
                    text,
                ),
                "action": None,
                "source": "local",
            }

        if _COMPLIMENT_RE.search(text):
            return {
                "text": _pick(
                    [
                        "Спасибо! Приятно, когда хвалят не только zapret, но и меня 🙂 Что делаем дальше?",
                        "Рад стараться! Если хотите, могу сразу проверить все сервисы.",
                        "Спасибо на добром слове! Скажите «почини», если где-то ещё не открывается.",
                    ],
                    text,
                ),
                "action": None,
                "source": "local",
            }

        if re.search(r"(помощь|что ты умеешь|help|команды|как пользоваться)", low):
            return {
                "text": "Я умею вот это:\n" + ACTION_HELP,
                "action": None,
                "source": "local",
            }

        return {
            "text": (
                "Не совсем понял запрос. Я внутри ZapretControl и лучше всего понимаю команды:\n"
                + ACTION_HELP
                + "\nНапример: «добавь сайт rutracker.org» или «включи VPN»."
            ),
            "action": None,
            "source": "local",
        }


class QwenBridge:
    """Локальная Qwen через Ollama или LM Studio (OpenAI-совместимый API)."""

    def __init__(self, endpoint: str = "http://127.0.0.1:11434", model: str = "qwen2.5:3b-instruct", timeout: float = 60.0):
        self.endpoint = (endpoint or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or "qwen2.5:3b-instruct"
        self.timeout = timeout

    def _request(self, url: str, payload: dict | None = None, timeout: float | None = None) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))

    def models(self, timeout: float = 2.0) -> list[str]:
        if self.endpoint.endswith("/v1"):
            payload = self._request(f"{self.endpoint}/models", timeout=timeout)
        else:
            payload = self._request(f"{self.endpoint}/api/tags", timeout=timeout)
        return [str(item.get("name") or item.get("id") or "") for item in payload.get("models", [])]

    def available(self, timeout: float = 2.0) -> bool:
        try:
            self.models(timeout=timeout)
            return True
        except Exception:  # noqa: BLE001 - сервер может быть просто выключен
            return False

    def chat(self, text: str, context_text: str = "") -> str:
        system = SYSTEM_PROMPT + (f"\n\nТекущее состояние программы:\n{context_text}" if context_text else "")
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ]
        if self.endpoint.endswith("/v1"):
            payload = self._request(
                f"{self.endpoint}/chat/completions",
                {"model": self.model, "messages": messages, "temperature": 0.4, "max_tokens": 700},
            )
            choices = payload.get("choices") or []
            if not choices:
                raise RuntimeError("Qwen вернул пустой ответ")
            return str(choices[0].get("message", {}).get("content") or "").strip()
        try:
            payload = self._request(
                f"{self.endpoint}/api/chat",
                {"model": self.model, "messages": messages, "stream": False, "options": {"temperature": 0.4}},
            )
            content = str(payload.get("message", {}).get("content") or "").strip()
            if content:
                return content
        except urllib.error.HTTPError:
            pass
        # LM Studio на /v1 и прочие OpenAI-совместимые серверы.
        payload = self._request(
            f"{self.endpoint}/v1/chat/completions",
            {"model": self.model, "messages": messages, "temperature": 0.4, "max_tokens": 700},
        )
        choices = payload.get("choices") or []
        if not choices:
            raise RuntimeError("Qwen вернул пустой ответ")
        return str(choices[0].get("message", {}).get("content") or "").strip()


class Assistant:
    """Фасад: сначала Qwen (если включён), иначе встроенный мозг."""

    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or {}
        self.brain = LocalBrain()

    def bridge(self) -> QwenBridge:
        return QwenBridge(
            str(self.cfg.get("qwen_endpoint") or "http://127.0.0.1:11434"),
            str(self.cfg.get("qwen_model") or "qwen2.5:3b-instruct"),
        )

    def think(self, text: str, context: dict | None = None) -> dict:
        local = self.brain.reply(text, context)
        if not bool(self.cfg.get("qwen_enabled", False)):
            return local
        bridge = self.bridge()
        try:
            raw = bridge.chat(text, context_text(context))
        except Exception as exc:  # noqa: BLE001 - сеть/модель могут отсутствовать
            local["note"] = (
                f"Qwen недоступен ({exc.__class__.__name__}). Отвечает встроенный помощник; "
                "проверьте Ollama в настройках."
            )
            return local
        clean, action = parse_action(raw)
        if not clean:
            clean = local["text"]
        return {"text": clean, "action": action or local["action"], "source": "qwen"}

    def check_qwen(self) -> tuple[bool, str]:
        bridge = self.bridge()
        try:
            models = bridge.models(timeout=3.0)
        except Exception as exc:  # noqa: BLE001
            return False, f"Qwen не отвечает по адресу {bridge.endpoint}: {exc}"
        if not models:
            return True, f"Сервер Qwen работает ({bridge.endpoint}), но моделей нет. Выполните: ollama pull {bridge.model}"
        if not any(bridge.model.split(":")[0] in name for name in models):
            return False, (
                f"Сервер работает, но модели «{bridge.model}» нет. Доступны: {', '.join(models[:8])}. "
                f"Выполните: ollama pull {bridge.model}"
            )
        return True, f"Qwen доступен: модель {bridge.model} ({bridge.endpoint})"


def context_text(context: dict | None) -> str:
    context = context or {}
    labels = (
        ("zapret_dir", "каталог zapret"),
        ("version", "версия сборки"),
        ("service", "служба"),
        ("engine", "движок winws"),
        ("youtube_ws", "режим YouTube WS"),
        ("vpn", "VPN"),
        ("admin", "права администратора"),
    )
    lines = []
    for key, title in labels:
        if key in context:
            value = context[key]
            if isinstance(value, bool):
                value = "да" if value else "нет"
            lines.append(f"{title}: {value}")
    return "\n".join(lines)


def qwen_setup_text() -> str:
    return (
        "Qwen — открытая модель, её «мозг» весит несколько гигабайт, поэтому он не входит "
        "в установщик и не может быть скопирован внутрь кода.\n\n"
        "Подключение локального Qwen (2 шага):\n"
        "1. Установите Ollama: https://ollama.com/download\n"
        "2. В терминале выполните: ollama pull qwen2.5:3b-instruct\n"
        "3. В «Настройках» включите «Использовать локальный Qwen»:\n"
        "   адрес http://127.0.0.1:11434, модель qwen2.5:3b-instruct\n"
        "4. Нажмите «Проверить Qwen» — и общайтесь на вкладке «ИИ-ассистент».\n\n"
        "Подойдёт и LM Studio: включите локальный сервер и укажите адрес http://127.0.0.1:1234/v1.\n\n"
        "Без Qwen ассистент работает на встроенном мозге: понимает приветствия, комплименты, "
        "грубость (не обижается), добавляет сайты, чинит сервисы, включает YouTube WS и VPN."
    )
