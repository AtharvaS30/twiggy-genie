"""Safety rules enforced in code. The LLM cannot override these."""

# which dish veg_type values each diet may eat
DIET_ALLOWS = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}
CONFIRM_ABOVE = 2000  # rupees


def check_dish(dish: dict, profile: dict) -> list[str]:
    """Reasons to block the dish. Empty list means safe."""
    diet = profile.get("diet")
    if diet not in DIET_ALLOWS:
        return ["unknown diet"]  # fail closed
    reasons = []
    if dish["veg_type"] not in DIET_ALLOWS[diet]:
        reasons.append(f"not allowed for {diet} diet")
    if diet == "jain" and not dish["jain_friendly"]:
        reasons.append("not Jain friendly")
    mine = {a.strip().lower() for a in profile.get("allergens", [])}
    found = mine & {a.strip().lower() for a in dish["allergens"]}
    if found:
        reasons.append("contains allergen: " + ", ".join(sorted(found)))
    return reasons


def needs_extra_confirmation(total: int) -> bool:
    return total > CONFIRM_ABOVE
