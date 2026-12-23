from playcards.evals import score_run
from playcards.scout import Category, ScoutReport, TechBrief


def brief(*ids: str) -> TechBrief:
    return TechBrief(title="t", article_ids=list(ids), category=Category.TOOL, what_it_is="",
                     why_it_matters="", poc_idea="", can_build_with="", rules_check="")


LABELS = {"a": "y", "b": "y", "c": "n"}


def test_precision_counts_only_judged_picks():
    score = score_run(ScoutReport(briefs=[brief("a"), brief("c"), brief("unknown")]), LABELS)
    assert (score["correct"], score["wrong"], score["unlabelled"]) == (1, 1, 1)
    assert score["precision"] == 0.5


def test_recall_is_out_of_what_was_possible():
    score = score_run(ScoutReport(briefs=[brief("a")]), LABELS)
    assert score["recall_at_3"] == 0.5  # 2 buildable articles existed; it found 1


def test_a_brief_citing_one_good_article_counts_as_correct():
    assert score_run(ScoutReport(briefs=[brief("c", "a")]), LABELS)["correct"] == 1


def test_no_picks_is_right_when_nothing_is_buildable():
    score = score_run(ScoutReport(briefs=[]), {"c": "n"})
    assert score["correct_empty"] is True and score["precision"] is None
