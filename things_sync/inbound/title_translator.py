"""Optional rewrite of captured titles into the user's Things title format."""

from __future__ import annotations

import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

API_URL: str = "https://api.openai.com/v1/chat/completions"
MODEL_NAME: str = "gpt-4o-mini"
KEY_NAME: str = "openai_api_key"
KEY_ENV_VAR: str = "OPENAI_API_KEY"
EMOJI_COUNT: int = 2
MAX_TITLE_LENGTH: int = 300
HEBREW_PATTERN: "re.Pattern[str]" = re.compile("[\u0590-\u05FF]")
EMOJI_RANGES: List[Tuple[int, int]] = [
    (0x1F000, 0x1FAFF),
    (0x2600, 0x27BF),
    (0x2300, 0x23FF),
    (0x2B00, 0x2BFF),
]
SKIN_TONES: Tuple[int, int] = (0x1F3FB, 0x1F3FF)
FLAG_LETTERS: Tuple[int, int] = (0x1F1E6, 0x1F1FF)
VARIATION_SELECTOR: str = "\ufe0f"
JOINER: str = "\u200d"
INSTRUCTIONS: str = (
    "Rewrite a to-do title for the Things app. Output only the new title on one line.\n"
    "Format: <emoji><emoji> <Hebrew imperative sentence>\n"
    "- Start with exactly two emojis and then one space. The first emoji shows the subject "
    "(for example 📦 order, 🛒 shopping, 💳 money, 🩺 health, 📄 paperwork, 🛠️ repair, 💻 digital), "
    "the second shows the kind of action (for example 📞 call or message, 📍 go somewhere or fill in, 📋 form, 💰 payment).\n"
    "- Hebrew. Latin letters only for brand, product and personal names or URLs.\n"
    "- One clear next physical action: open with a Hebrew imperative verb "
    "(קנה, התקשר, שלח, קבע, בדוק, אשר, החלף, הזמן, השלם, מחק) and name its object. "
    "No questions and no topic-only nouns.\n"
    "- No other emoji, no trailing spaces, no quotes, and add no facts that are not in the input."
)


def isBetween(character: str, bounds: Tuple[int, int]) -> bool:
    return bounds[0] <= ord(character) <= bounds[1]


def isEmojiBase(character: str) -> bool:
    return any(isBetween(character, bounds) for bounds in EMOJI_RANGES) and not isBetween(character, SKIN_TONES)


def emojiEnd(text: str, start: int) -> int:
    """Return the index just after the emoji that starts at ``start``, or ``start`` if none does.

    One emoji may span several code points: a flag pair, a variation selector,
    a skin tone, or a joined sequence such as a family.
    """
    if start >= len(text) or not isEmojiBase(text[start]):
        return start
    index: int = start + 1
    if isBetween(text[start], FLAG_LETTERS) and index < len(text) and isBetween(text[index], FLAG_LETTERS):
        return index + 1
    while index < len(text):
        if text[index] == VARIATION_SELECTOR or isBetween(text[index], SKIN_TONES):
            index += 1
        elif text[index] == JOINER and index + 1 < len(text) and isEmojiBase(text[index + 1]):
            index += 2
        else:
            break
    return index


def splitLeadingEmojis(title: str) -> Tuple[int, str]:
    """Return how many emojis open the title and the text that follows them."""
    count: int = 0
    index: int = 0
    while emojiEnd(title, index) > index:
        index = emojiEnd(title, index)
        count += 1
    return count, title[index:]


def isRulebookTitle(title: str) -> bool:
    """The rulebook's mechanical check: two emojis, one space, then a one-line Hebrew sentence."""
    count, rest = splitLeadingEmojis(title)
    sentence: str = rest[1:]
    return (
        count == EMOJI_COUNT
        and rest.startswith(" ")
        and sentence == sentence.strip()
        and "\n" not in sentence
        and bool(HEBREW_PATTERN.match(sentence))
    )


def postJson(url: str, headers: Dict[str, str], body: Dict[str, Any]) -> Dict[str, Any]:
    response: requests.Response = requests.post(url, headers=headers, json=body, timeout=30)
    response.raise_for_status()
    return response.json()


class TitleTranslator:
    """Off by default. A failure never blocks a capture: the original title is kept."""

    def __init__(self, vault: Any, poster: Callable[[str, Dict[str, str], Dict[str, Any]], Dict[str, Any]] = postJson) -> None:
        self.vault: Any = vault
        self.poster: Callable[[str, Dict[str, str], Dict[str, Any]], Dict[str, Any]] = poster
        self.last_error: str = ""

    def apiKey(self) -> Optional[str]:
        stored: Optional[str] = self.vault.read(KEY_NAME)
        return stored or os.environ.get(KEY_ENV_VAR)

    def isConfigured(self) -> bool:
        return bool(self.apiKey())

    def saveKey(self, api_key: str) -> None:
        if api_key:
            self.vault.write(KEY_NAME, api_key)
        else:
            self.vault.delete(KEY_NAME)

    def requestTitle(self, title: str, api_key: str) -> str:
        body: Dict[str, Any] = {
            "model": MODEL_NAME,
            "temperature": 0,
            "messages": [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": title}],
        }
        headers: Dict[str, str] = {"Authorization": "Bearer " + api_key}
        answer: Dict[str, Any] = self.poster(API_URL, headers, body)
        return str(answer["choices"][0]["message"]["content"]).strip().split("\n")[0].strip()

    def translateOrKeep(self, title: str) -> str:
        """Return a rulebook-format title, or the original when that is not possible."""
        self.last_error = ""
        if isRulebookTitle(title):
            return title
        api_key: Optional[str] = self.apiKey()
        if not api_key:
            self.last_error = "No OpenAI key is stored."
            return title
        try:
            candidate: str = self.requestTitle(title, api_key)
        except Exception as error:
            self.last_error = "Title rewrite failed (" + type(error).__name__ + ")."
            return title
        if not isRulebookTitle(candidate) or len(candidate) > MAX_TITLE_LENGTH:
            self.last_error = "The rewritten title did not match the required format."
            return title
        return candidate
