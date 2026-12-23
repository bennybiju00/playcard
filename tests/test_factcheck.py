from playcards.factcheck import FactCheck, run_factcheck
from playcards.models import Article
from playcards.scout import Category, TechBrief
from tests.test_agent import FakeClient, reply

ARTICLE = Article(id="a1", title="Fast model", url="https://a.test/1", source="Lab", kind="lab",
                  published="2026-12-22T00:00:00Z", summary="")
PAGES = {"a1": "It needs a chip with Metal 4 Neural Accelerators (M5 or A19 and newer)."}
BRIEF = TechBrief(title="Fast model", article_ids=["a1"], category=Category.MODEL, what_it_is="",
                  why_it_matters="", poc_idea="", can_build_with="", rules_check="runs on any CPU")


def verdicts(evidence: str) -> list[dict]:
    return [{"rule": 1, "verdict": "fail", "evidence": evidence}] + [
        {"rule": r, "verdict": "pass", "evidence": ""} for r in (2, 3, 4)]


def test_made_up_quote_is_refused_then_real_quote_rejects_the_brief(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client = FakeClient(
        reply(("read_article", {"article_id": "a1"})),
        reply(("submit_verdicts", {"verdicts": verdicts("Requires an NVIDIA GPU")})),
        reply(("submit_verdicts", {"verdicts": verdicts("needs a chip with Metal 4  Neural Accelerators")})),
    )
    result = run_factcheck(client, "m", BRIEF, [ARTICLE], PAGES)

    assert result.steps == 3  # The invented quote was sent back once
    assert result.output.approved is False and result.output.failed_rules == [1]


def test_checker_never_sees_the_scouts_reasoning(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client = FakeClient(reply(("submit_verdicts", {"verdicts": [
        {"rule": r, "verdict": "pass", "evidence": ""} for r in (1, 2, 3, 4)]})))
    run_factcheck(client, "m", BRIEF, [ARTICLE], PAGES)
    assert "runs on any CPU" not in client.seen[0][0].parts[0].text


def test_not_stated_does_not_reject():
    check = FactCheck(verdicts=[{"rule": r, "verdict": "not_stated", "evidence": ""} for r in (1, 2, 3, 4)])
    assert check.approved
