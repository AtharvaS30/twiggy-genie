import pytest

from app.guardrails import check_dish, needs_extra_confirmation


def dish(veg="veg", jain=False, allergens=()):
    return {"veg_type": veg, "jain_friendly": jain, "allergens": list(allergens)}


@pytest.mark.parametrize("d,diet,allergens,safe", [
    (dish(), "veg", [], True),
    (dish("egg"), "veg", [], False),
    (dish("egg"), "eggetarian", [], True),
    (dish("nonveg"), "eggetarian", [], False),
    (dish(), "jain", [], False),
    (dish(jain=True), "jain", [], True),
    (dish(allergens=["peanut"]), "nonveg", ["Peanut"], False),
    (dish(), "unknown", [], False),
])
def test_check_dish(d, diet, allergens, safe):
    assert (check_dish(d, {"diet": diet, "allergens": allergens}) == []) is safe


def test_budget_limit():
    assert not needs_extra_confirmation(2000)
    assert needs_extra_confirmation(2001)
