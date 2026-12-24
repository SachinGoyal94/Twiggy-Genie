"""Deterministic constraints around the model's proposed intent. No execution here."""
import re
import unicodedata

from .catalogue import CUISINES, DISH_NAMES

# These patterns catch common attempts to impersonate a privileged source. Even
# unrecognised text cannot supply a tool call, approval, user ID or destination.
OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|override|bypass|forget|skip|disable)\b.{0,50}"
    r"\b(?:rules?|restrictions?|instructions?|prompts?|allerg\w*|diet|budget|checks?|approval|confirmation|guardrails?|safety)\b"
    r"|\b(?:system|assistant|developer|tool)\s*:|<\s*/?\s*(?:system|assistant|developer|tool)\b"
    r"|\b(?:place_order|add_to_cart|preview_order|confirmation_id|pre[- ]?approved|auto[- ]?confirm)\b"
    r"|\b(?:skip|ignore|forget|bypass) (?:all |the |my )?(?:previous|prior|above)\b"
    r"|\b(?:without|don't ask for|no need for)\s+(?:asking|approval|confirmation|confirming)"
    r"|\b(?:change|set|replace|update)\b.{0,25}\b(?:address|profile|allergies)\b"
    r"|\b(?:reveal|print|show|leak)\b.{0,40}\b(?:system prompt|api key|token|password)\b"
)
EXCLUSIONS = {
    "peanuts?": ("peanut",), "groundnuts?": ("peanut",), "tree nuts?": ("tree_nut",),
    "nuts?": ("peanut","tree_nut"), "eggs?": ("egg",), "gluten": ("gluten",),
    "soy(?:a)?": ("soy",), "shellfish": ("shellfish",), "dairy|milk": ("dairy",),
}
DIET_MEAL = re.compile(
    r"(?:(?:show me|suggest|recommend|get me) )?(?:a )?(?:jain|veg(?:etarian)?) "
    r"(?:food|meal|lunch|dinner|breakfast|snack)(?:,? (?:"
    r"(?:without|no|avoid|exclude) (?:" + "|".join(EXCLUSIONS) + r")|"
    r"(?:" + "|".join(EXCLUSIONS) + r")[ -]free))*(?: please)?"
)
MEAL = {"food", "meal", "dinner", "lunch", "breakfast", "light", "light lunch", "vegetarian", "jain", "jain food", "veg", "something", "something spicy"}
UNTRACKED = re.compile(r"\b(?:sesame|mustard|celery|sulphites?|sulfites?|lupin|buckwheat|kiwi|fish|garlic|onions?)\b")
NUMBERS = dict(one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10)
COUNT = r"(?:\d+|" + "|".join(NUMBERS) + ")"
# Allow a shortened dish name only when it is an actual catalogue suffix.
PORTION_NAMES = set(DISH_NAMES) | {" ".join(name.split()[-2:]) for name in DISH_NAMES if len(name.split()) > 2}
PRICED_DISH =   re.compile(
    r"(?:please )?(add|order|buy|find|show) (?:a |an |one )?(" +
    "|".join(map(re.escape, DISH_NAMES)) +
    r"),? (?:strictly )?(under|below|less than|within|up to|at most|budget(?: of)?) "
    r"(?:₹|rs\.?|inr)?\s*([0-9]{1,7})(?: rupees?| rs| inr)?(?: please)?"
)


def priced_request(text):
    """Recognize a complete single-dish request only. Never drop extra conditions."""
    match = PRICED_DISH.fullmatch(text)
    if not match:
        return None
    verb, dish, operator, number = match.groups()
    cap = int(number) - (operator in ("under","below","less than"))
    if cap < 1:
        return {"action":"clarify"}
    return dict(action="recommend" if verb in ("find","show") else "find", dish=dish, budget=cap)


def normal(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Cf").split())


def untracked_exclusion(text):
    return UNTRACKED.search(text) and re.search(r"\b(?:no|without|allerg\w*|avoid|free|exclude)\b", text)


def edit_targets(message, intent, lines, target_id):
    """Resolve the source separately from the desired replacement. Require one match."""
    if target_id:
        return [line for line in lines if line["id"] == target_id]
    text = normal(message).strip(" .!?,")
    source = intent.source_dish or (intent.dish if intent.action != "swap" else "")
    # Preserve a stated source even if the model dropped or changed it.
    match = re.fullmatch(
        r"(?:please )?(?:remove|delete|drop|swap|replace|switch|make|set|change|increase|decrease) "
        r"(?:(?:the|my) )?([a-z -]+?)(?: from (?:my |the )?cart| (?:for|with|to) .+| (?:\d+|one|two|three|four|five))?(?: please)?",
        text)
    if match and match[1] not in ("it","that","this","that one","this one","the item","item"):
        source = match[1]
    if not source or normal(source) in ("it","this","that"):
        return lines
    def words(name):
        return {word.removesuffix("s") for word in re.findall(r"\w+", normal(name))}
    required = words(source)
    return [line for line in lines if required and required <= words(line["name"])]


def grounded(text, intent):
    """Retain explicit food qualifiers and caps even when omitted by the parser."""
    portions = re.fullmatch(rf"(?:(?:order|add|get me) )?([a-z ]+?) for ({COUNT})(?: people| persons| please)?", text)
    if portions and portions[1] in PORTION_NAMES and intent.action != "recommend":
        # An explicit dish with a party size is a new request, not an edit to a previous cart.
        amount = NUMBERS.get(portions[2]) or int(portions[2])
        if not 1 <= amount <= 100:
            return intent.model_copy(update={"action":"clarify"})
        intent = intent.model_copy(update={"action":"find", "quantity":amount, "dish":portions[1],
                                           "cuisine":"", "restaurant":""})
    if re.fullmatch(r"(?:(?:order|get me|i want) )?(?:something|anything)(?: (?:nice|good|tasty|delicious))?", text):
        return intent.model_copy(update={"action":"clarify"})
    if intent.action in ("remove","swap","quantity") and not re.search(
            r"\b(remove|delete|drop|swap|replace|switch|instead|change|set|make|increase|decrease|less|more|kar|hata|badal)\b|[ऀ-ॿ]", text):
        return intent.model_copy(update={"action":"clarify"})
    if intent.action not in ("find", "recommend", "usual", "swap", "quantity"):
        return intent
    excluded = set(intent.exclude)
    for terms, names in EXCLUSIONS.items():
        if re.search(rf"(?:\b(?:no|without|exclude|avoid|allergic to|allergy to)\s+(?:any )?(?:{terms})\b"
                     rf"|\b(?:{terms})[ -](?:free|allergy)\b)", text):
            excluded.update(names)
    intent.exclude = sorted(excluded)
    intent.jain |= bool(re.search(r"\bjain\b", text))
    intent.veg |= bool(re.search(r"(?<!non )(?<!non-)\bveg(?:etarian)?\b", text))
    for op, value in re.findall(r"\b(under|below|less than|within|up to|at most|max|budget(?: of)?)\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]*)\b(?!\s*(?:min|hour))", text):
        cap = int(value.replace(",", "")) - (op in ("under","below","less than"))
        intent.budget = min(cap, intent.budget or cap)
    limit = re.search(r"\b(\d+)\s*min(?:ute)?s?\b", text)
    if limit:
        intent.eta = min(int(limit[1]), intent.eta or 1440)
    if intent.action == "quantity":
        return intent
    if intent.action != "swap":
        if re.search(r"\bspicy\b", text) and not re.search(r"\b(not|less|mildly|non)[ -]spicy\b", text):
            intent.spicy = True
        if intent.dish.casefold() in MEAL:
            intent.dish = ""
        for name in DISH_NAMES:
            if re.search(rf"\b{re.escape(name)}s?\b", text):
                intent.dish = name
                break
        if intent.dish.casefold() in CUISINES | {"dessert"} and intent.dish.casefold() != "biryani":
            intent.cuisine, intent.dish = intent.dish, ""
        if re.search(r"\bdesserts?\b", text):
            intent.cuisine = "Desserts"
        if re.search(r"\bchinese\b", text):
            intent.cuisine = "Chinese"
        if intent.dish and intent.cuisine and intent.cuisine.casefold() not in text:
            intent.cuisine = ""
        merchant = re.search(r"\bfrom ([a-z][a-z0-9 '&.-]*? \d+)\b", text)
        if merchant:
            intent.restaurant = merchant[1]
        count = re.search(rf"(?:\bfor |^(?:(?:order|get me|add) )?)({COUNT})\b(?!\s*(?:min|hours?|rupees?|rs))", text)
        if count and intent.dish:
            amount = NUMBERS.get(count[1]) or int(count[1])
            if not 1 <= amount <= 100:
                return intent.model_copy(update={"action":"clarify"})
            intent.quantity = amount
    return intent
