"""Optional rewrite of captured titles into the rulebook format: two emojis, then a Hebrew imperative."""

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from tests.fakes.fake_title_service import FakeTitleService
from tests.fakes.memory_vault import MemoryVault
from tests.fakes.sync_world import SyncWorld
from things_sync.inbound.title_translator import KEY_ENV_VAR, KEY_NAME, TitleTranslator, isRulebookTitle

GOOD_TITLE: str = "🛒📍 קנה בולים בדואר"
TEST_KEY: str = "sk-test-not-a-real-key"


def makeTranslator(service: FakeTitleService, with_key: bool = True) -> TitleTranslator:
    vault: MemoryVault = MemoryVault()
    if with_key:
        vault.write(KEY_NAME, TEST_KEY)
    return TitleTranslator(vault, poster=service.post)


@pytest.fixture(autouse=True)
def noKeyInEnvironment(monkeypatch: Any) -> None:
    monkeypatch.delenv(KEY_ENV_VAR, raising=False)


@pytest.mark.parametrize(
    "title",
    [
        "📦📍 השלם את הכתובת להזמנת הוויטמינים",
        "📞🩺 קבע תור מחדש למרפאת כאב",
        "⚖️📞 התקשר לעורכת הדין",
        "🛠️💻 החלף את הסוללה ב-MacBook",
        "👩‍👧🎁 קנה מתנה לאמא",
        "🇮🇱📄 חדש את הדרכון",
    ],
)
def testTitlesInTheRulebookFormatAreRecognised(title: str) -> None:
    assert isRulebookTitle(title) is True


@pytest.mark.parametrize(
    "title",
    [
        "Buy stamps",
        "קנה בולים",
        "🛒 קנה בולים",
        "🛒📍📦 קנה בולים",
        "🛒📍קנה בולים",
        "🛒📍 Buy stamps",
        "🛒📍 קנה בולים ",
        "🛒📍  קנה בולים",
        "קנה בולים 🛒📍",
        "🛒📍 קנה בולים\nועוד משהו",
        "",
    ],
)
def testOtherTitlesAreNot(title: str) -> None:
    assert isRulebookTitle(title) is False


def testGoodAnswerIsUsed() -> None:
    service: FakeTitleService = FakeTitleService(GOOD_TITLE)
    translator: TitleTranslator = makeTranslator(service)
    assert translator.translateOrKeep("Buy stamps at the post office") == GOOD_TITLE
    assert translator.last_error == ""


def testOnlyTheTitleIsSent() -> None:
    service: FakeTitleService = FakeTitleService(GOOD_TITLE)
    makeTranslator(service).translateOrKeep("Buy stamps")
    request: Dict[str, Any] = service.requests[0]
    assert request["url"].startswith("https://api.openai.com/")
    assert request["headers"] == {"Authorization": "Bearer " + TEST_KEY}
    messages: List[Dict[str, str]] = request["body"]["messages"]
    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[1]["content"] == "Buy stamps"
    assert TEST_KEY not in json.dumps(request["body"])


def testAlreadyFormattedTitleIsNotSentAnywhere() -> None:
    service: FakeTitleService = FakeTitleService("🧹📍 משהו אחר")
    assert makeTranslator(service).translateOrKeep(GOOD_TITLE) == GOOD_TITLE
    assert service.requests == []


def testWithoutAKeyTheTitleIsKeptAndNothingIsSent() -> None:
    service: FakeTitleService = FakeTitleService(GOOD_TITLE)
    translator: TitleTranslator = makeTranslator(service, with_key=False)
    assert translator.isConfigured() is False
    assert translator.translateOrKeep("Buy stamps") == "Buy stamps"
    assert service.requests == [] and "key" in translator.last_error


@pytest.mark.parametrize(
    "answer",
    [
        "Buy stamps",
        "קנה בולים בדואר",
        "🛒 קנה בולים בדואר",
        "Here is the title: 🛒📍 קנה בולים",
        "🛒📍 " + "קנה " * 100,
        "",
    ],
)
def testAnswerInTheWrongFormatIsRejected(answer: str) -> None:
    translator: TitleTranslator = makeTranslator(FakeTitleService(answer))
    assert translator.translateOrKeep("Buy stamps") == "Buy stamps"
    assert translator.last_error != ""


def testOnlyTheFirstLineOfAnAnswerCounts() -> None:
    translator: TitleTranslator = makeTranslator(FakeTitleService(GOOD_TITLE + "\n\nI chose the shopping emoji."))
    assert translator.translateOrKeep("Buy stamps") == GOOD_TITLE


def testFailureKeepsTheTitleAndDoesNotLeakTheKey() -> None:
    failure: Exception = RuntimeError("401 for key " + TEST_KEY)
    translator: TitleTranslator = makeTranslator(FakeTitleService(failure=failure))
    assert translator.translateOrKeep("Buy stamps") == "Buy stamps"
    assert translator.last_error == "Title rewrite failed (RuntimeError)."


def testKeyCanBeSavedAndRemoved() -> None:
    translator: TitleTranslator = makeTranslator(FakeTitleService(), with_key=False)
    translator.saveKey(TEST_KEY)
    assert translator.isConfigured() is True
    translator.saveKey("")
    assert translator.isConfigured() is False


# ---- in a sync ------------------------------------------------------------------


def captureWith(world: SyncWorld, service: FakeTitleService, switched_on: bool) -> Dict[str, Any]:
    world.translator = makeTranslator(service)
    world.configure(translate_captured_titles=switched_on)
    world.things.addToDo("Existing")
    world.apply()
    world.google.addOnPhone(world.lists["today"], "Buy stamps")
    return world.apply()


def testCaptureIsRewrittenAndGoogleFollowsThings(world: SyncWorld) -> None:
    run: Dict[str, Any] = captureWith(world, FakeTitleService(GOOD_TITLE), switched_on=True)
    assert run["status"] == "ok" and run["summary"]["converged"] is True
    assert world.writer.calls[0][:2] == ["create", GOOD_TITLE]
    assert world.google.allOpenTitles() == ["Existing", GOOD_TITLE]
    assert world.openReviews() == [] and world.plan().actions == []


def testRewriteIsOffByDefault(world: SyncWorld) -> None:
    service: FakeTitleService = FakeTitleService(GOOD_TITLE)
    assert world.config_store.load().translate_captured_titles is False
    captureWith(world, service, switched_on=False)
    assert service.requests == []
    assert world.writer.calls[0][:2] == ["create", "Buy stamps"]


def testFailedRewriteStillCapturesTheTask(world: SyncWorld) -> None:
    run: Dict[str, Any] = captureWith(world, FakeTitleService(failure=TimeoutError("slow")), switched_on=True)
    assert run["status"] == "ok"
    assert world.writer.calls[0][:2] == ["create", "Buy stamps"]
    assert world.google.allOpenTitles() == ["Buy stamps", "Existing"]
    warnings: List[str] = [event["message"] for event in world.store.listEvents(limit=50) if event["level"] == "warning"]
    assert warnings == ["Title kept as typed on Google. Title rewrite failed (TimeoutError)."]
