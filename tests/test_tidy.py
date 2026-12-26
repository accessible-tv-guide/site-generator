import pytest

from generator import tidy
from generator.tidy import find_unknown, tidy_description, tidy_title


@pytest.mark.parametrize(
    "before, after",
    [
        ("A force. S1, Ep3", "A force. Series 1, episode 3"),
        ("Climb. (S2, ep 5)", "Climb. (Series 2, episode 5)"),
        ("Sid. S6 E5: Remember Me?", "Sid. Series 6, episode 5: Remember Me?"),
        ("Special. S12EP13", "Special. Series 12, episode 13"),
        ("On the floor. (S1, E07)", "On the floor. (Series 1, episode 7)"),
        ("Miners? S1, Ep26/30", "Miners? Series 1, episode 26 of 30"),
        ("Chances? (Ep1/5)", "Chances? (Episode 1 of 5)"),
        ("A cave. (Part 2 of 2) (Ep2) (S)", "A cave. (Part 2 of 2) (Episode 2)"),
        ("Who? (Part 1/2): Mr Burns", "Who? (Part 1 of 2): Mr Burns"),
        ("3/6. Tha Cathy", "Episode 3 of 6. Tha Cathy"),
        ("...Beethoven. 3/5. Donald", "...Beethoven. Episode 3 of 5. Donald"),
        ("His past. (HD)", "His past."),
        ("News (ISL). (SL,HD)", "News (ISL)."),
        ("Asleep. (SL)", "Asleep."),
        ("Fun? (VS) (Ep16)", "Fun? (Episode 16)"),
        (": In 1997, he", "In 1997, he"),
        ("Old and New , US  and more .", "Old and New, US and more."),
        ("unused. . . until", "unused... until"),
        ("&quot;Patient Zero&quot;", '"Patient Zero"'),
        (None, ""),
    ],
)
def test_description(before, after):
    assert tidy_description(before) == after
    assert tidy_description(after) == after


@pytest.mark.parametrize(
    "text",
    [
        "9/11. A documentary",
        "7/7. The London bombings",
        "Open 24/7. Guy visits",
        "24/7. Non-stop hits",
        "On Thu 24/12/2026 - 4/4",
        "Comedy: 1980 (PG)",
        "Desert (sic) Island Discs",
        "The M*A*S*H unit",
        "Watch in (HD) today",
        "Made in 2025. [2025]",
        "The (S) and (SL) trains",
        "...Christmas Special: laughs",
        "Is it .NET or S4C?",
    ],
)
def test_description_left_alone(text):
    assert tidy_description(text) == text


@pytest.mark.parametrize(
    "before, after",
    [
        ("**Visually Signed** Mixmups", "Visually signed: Mixmups"),
        ("** Visually Signed** Cruising", "Visually signed: Cruising"),
        ("**Visually Signed**The Wonderful..", "Visually signed: The Wonderful.."),
        ("Silver Clearance with Derek ,", "Silver Clearance with Derek"),
        ("M*A*S*H", "M*A*S*H"),
        ("New: The Vicar of Dibley's...", "New: The Vicar of Dibley's..."),
    ],
)
def test_title(before, after):
    assert tidy_title(before) == after


@pytest.mark.parametrize("rule", [(r"Bond", ""), (r"7", "8"), (r"Bond", "Smith"), (r".+", "")])
def test_a_bad_rule_falls_back_to_the_original(monkeypatch, rule):
    monkeypatch.setattr(tidy, "DESCRIPTION_RULES", [rule])
    assert tidy_description("James Bond 007  returns") == "James Bond 007  returns"


def test_find_unknown():
    assert find_unknown("Fun. (AD,XY) [S] **New** (SL) [2024]") == ["(AD,XY)", "[S]", "**New**", "(SL)"]
    assert find_unknown("Plain (just visiting) text, M*A*S*H, 24/7.") == []
