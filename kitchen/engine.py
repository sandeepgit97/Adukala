"""
ADUKALA AI: RECOMMENDATION ENGINE
=================================
1. Understand each item the user typed (English, Malayalam or Hindi names).
2. Check it: unknown? spelling mistake? not food? foreign? too little?
3. Split recipes into two groups:
     A. "Only with what you have"  -> needs nothing else except kitchen basics
     B. "Add one or two things"    -> 1 or 2 items missing
4. Inside each group, recipes that use more of YOUR items come first.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

# These are filled by _load(): first from the JSON files, then from the database
# (so the admin's Recipe and Ingredient Management changes show up straight away).
INGREDIENTS = {}       # key -> {name, mg, ml, aliases, staple?, nonveg?, subs?, swaps?}
ALIAS_INDEX = {}       # normalised name -> ingredient key
ALIAS_LIST = []        # all names, longest first
SPECIFIC_INDEX = {}
NONVEG_KEYS = set()
ALL_RECIPES = []
RECIPE_BY_ID = {}
_loaded_version = None

with open(DATA / "ingredients.json", encoding="utf-8") as f:
    _d = json.load(f)
FOREIGN = _d["FOREIGN"]                # foreign item -> Indian swap
NON_FOOD = _d["NON_FOOD"]              # things that are not food
SPECIFIC_NAMES = _d["SPECIFIC_NAMES"]  # exact Malayalam for some recipe ingredients


# ---------------------------------------------------------------------------
# 1. Text helpers
# ---------------------------------------------------------------------------

IRREGULAR = {"leaves": "leaf", "halves": "half", "loaves": "loaf", "pods": "pod"}


def singular(w):
    """potatoes -> potato, berries -> berry, eggs -> egg"""
    if w in IRREGULAR:
        return IRREGULAR[w]
    if len(w) <= 3:
        return w
    if w.endswith("ies"):
        return w[:-3] + "y"
    if w.endswith("oes"):
        return w[:-2]
    if re.search(r"(ches|shes|xes|sses)$", w):
        return w[:-2]
    if w.endswith("s") and not re.search(r"(ss|us|is|as)$", w):
        return w[:-1]
    return w


def normalize(text):
    """'3 Red Onions (big)' -> 'red onion'"""
    t = str(text or "").lower()
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"chillies|chilies|chilli|chili", "chilli", t)
    t = re.sub(r"[^a-z\s]", " ", t)
    return " ".join(singular(w) for w in t.split())


# Words that are never ingredients. Rude or adult words are rejected straight away.
BLOCKED_WORDS = {"sex", "porn", "nude", "naked", "boob", "penis", "vagina", "fuck", "shit",
                 "bitch", "dick", "pussy", "asshole", "bastard", "cock", "cum", "slut", "whore", "horny", "xxx",
                 "drug", "ganja", "weed", "cocaine", "alcohol", "arrack", "kallu", "toddy", "bomb", "gun"}


def is_blocked(text):
    words = re.sub(r"[^a-z\s]", " ", str(text).lower()).split()
    return any(w in BLOCKED_WORDS for w in words)


# ---------------------------------------------------------------------------
# 2. Dictionary lookup
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4096)
def resolve(text):
    """Find the ingredient key for any text, or None."""
    n = normalize(text)
    if not n:
        return None
    if n in ALIAS_INDEX:
        return ALIAS_INDEX[n]
    padded = f" {n} "
    for alias in ALIAS_LIST:
        if f" {alias} " in padded:
            return ALIAS_INDEX[alias]
    return None


def edit_distance(a, b):
    """Levenshtein distance: the fewest single-letter edits to turn a into b."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _is_subsequence(a, b):
    it = iter(b)
    return all(ch in it for ch in a)


def suggest(text):
    """'tomatoe' -> 'tomato', 'kapa' -> 'kappa'. None if nothing is close."""
    n = normalize(text)
    if len(n) < 3:
        return None
    best, best_d = None, float("inf")
    for alias in ALIAS_LIST:
        # a missing letter is the most common typo, so it wins ties
        d = edit_distance(n, alias) - (0.5 if _is_subsequence(n, alias) else 0)
        if d < best_d:
            best, best_d = alias, d
    limit = 1 if len(n) <= 5 else 2
    return best if best_d <= limit else None


# ---------------------------------------------------------------------------
# 3. Quantities
# ---------------------------------------------------------------------------

FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75}
QTY_RE = re.compile(r"^(\d+(?:\.\d+)?|\d*[½¼¾])\s*(kgs?|g|gms?|grams?|ml|l|ltr|litres?|liters?|cups?|dozen|nos|no|pcs|pieces?)?\b", re.I)


def parse_quantity(text):
    """'3 onions' -> {qty: 3, unit: 'count', rest: 'onions'}; '1 kg chicken' -> 1000 g"""
    text = str(text).strip()
    m = QTY_RE.match(text)
    if not m:
        return None
    raw = m.group(1)
    qty = 0.0
    for ch, val in FRACTIONS.items():
        if ch in raw:
            qty += val
            raw = raw.replace(ch, "")
    qty += float(raw) if raw else 0
    unit = (m.group(2) or "").lower()
    if unit in ("kg", "kgs"):
        qty, unit = qty * 1000, "g"
    elif re.fullmatch(r"g|gms?|grams?", unit):
        unit = "g"
    elif re.fullmatch(r"l|ltr|litres?|liters?", unit):
        qty, unit = qty * 1000, "ml"
    elif unit == "ml":
        pass
    elif re.fullmatch(r"cups?", unit):
        qty, unit = qty * 240, "ml"
    elif unit == "dozen":
        qty, unit = qty * 12, "count"
    else:
        unit = "count"
    if qty == int(qty):
        qty = int(qty)
    return {"qty": qty, "unit": unit, "rest": text[m.end():].strip(), "prefix": text[:m.end()].strip()}


# ---------------------------------------------------------------------------
# 4. Checking what the user typed
# ---------------------------------------------------------------------------

def check_items(raw_list):
    """One result per typed item.
    status: ok | staple | typo | unknown | foreign | not_food | blocked | duplicate"""
    seen = set()
    out = []
    for raw in raw_list:
        q = parse_quantity(raw)
        text = q["rest"] if q else raw
        n = normalize(text)
        item = {"raw": raw, "qty": q, "status": "ok", "note": "", "fix": None, "key": None, "name": None, "ml": None}
        prefix = (q["prefix"] + " ") if q else ""

        if is_blocked(raw):
            out.append({**item, "status": "blocked", "note": "That's not something we cook with. Removed."})
            continue
        if any(n == normalize(w) for w in NON_FOOD):
            out.append({**item, "status": "not_food", "note": f'"{text}" isn\'t food. Left out of the search.'})
            continue

        exact_foreign = next((f for f in FOREIGN if n == normalize(f)), None)
        part_foreign = next((f for f in FOREIGN if f" {normalize(f)} " in f" {n} "), None)
        foreign = exact_foreign or (part_foreign if not resolve(text) else None)
        if foreign:
            swap = FOREIGN[foreign]
            fix = swap.split(" ")[0] if swap else None
            note = f"{text} isn't used in Kerala cooking." + (f" Use {swap} instead?" if swap else " Left out of the search.")
            out.append({**item, "status": "foreign", "fix": fix, "fixRaw": prefix + fix if fix else None, "note": note})
            continue

        key = resolve(text)
        if not key:
            guess = suggest(text)
            if guess:
                g = INGREDIENTS[ALIAS_INDEX[guess]]
                out.append({**item, "status": "typo", "fix": guess, "fixRaw": prefix + guess,
                            "note": f"Did you mean {guess} ({g['ml']})?"})
            else:
                out.append({**item, "status": "unknown", "note": f'We don\'t know "{text}" yet. The AI Chef will check it.'})
            continue

        ing = INGREDIENTS[key]
        if key in seen:
            out.append({**item, "key": key, "name": ing["name"], "status": "duplicate", "note": f"{ing['name']} is already in your list."})
            continue
        seen.add(key)
        res = {**item, "key": key, "name": ing["name"], "ml": ing["ml"]}
        if ing.get("staple"):
            res["status"] = "staple"
        if q and q["unit"] == "count" and q["qty"] == 0:
            res["status"], res["note"] = "unknown", "Quantity is 0."
        out.append(res)
    return out


SMALL_ITEMS = {"egg", "potato", "onion", "tomato", "banana", "raw_banana", "carrot"}


def list_warnings(checked):
    """Warnings about the list as a whole: too few items, small quantities."""
    usable = [c for c in checked if c["status"] == "ok"]
    staples = [c for c in checked if c["status"] == "staple"]
    warnings = []
    if not usable and staples:
        warnings.append("Those are kitchen basics. Add a main item like a vegetable, egg, rice, dal, fish or chicken.")
    elif len(usable) == 1:
        warnings.append("Only one main item. There are a few dishes, but add 2 or 3 more for better choices.")
    small = [c for c in usable if c["qty"] and (
        (c["qty"]["unit"] == "count" and c["qty"]["qty"] <= 1 and c["key"] in SMALL_ITEMS)
        or (c["qty"]["unit"] == "g" and c["qty"]["qty"] < 150))]
    if small:
        warnings.append(f"Small quantity: {', '.join(c['raw'] for c in small)}. Dishes will be for 1 person, or you may need a little more.")
    return warnings


# ---------------------------------------------------------------------------
# 5. Malayalam names
# ---------------------------------------------------------------------------

def local_name(ing):
    """{ml, mg, en}: Malayalam script, everyday Manglish, plain English."""
    spec = SPECIFIC_INDEX.get(normalize(ing["name"]))
    if spec:
        return spec
    if ing.get("key") and ing["key"] in INGREDIENTS:
        d = INGREDIENTS[ing["key"]]
        return {"ml": d["ml"], "mg": d["mg"], "en": ing["name"]}
    return {"ml": ing.get("aiMl") or "", "mg": ing.get("aiMg") or "", "en": ing["name"]}


# ---------------------------------------------------------------------------
# 6. Matching recipes
# ---------------------------------------------------------------------------

def prepare_recipe(r):
    """Attach ingredient keys, Malayalam names, veg flag and total time to a recipe."""
    ingredients = []
    for row in r["ing"]:
        name, measure = row[0], row[1]
        flag = row[2] if len(row) > 2 else None
        key = resolve(name)
        ing = {
            "name": name, "measure": measure, "key": key,
            # coriander leaves are a garnish, and recipes can mark other things "optional"
            "optional": flag == "optional" or key == "coriander",
            "staple": bool(key and INGREDIENTS[key].get("staple")),
        }
        if len(row) > 3:  # AI recipes carry their own Malayalam names
            ing["aiMl"], ing["aiMg"] = row[3], row[4]
        ing["local"] = local_name(ing)
        ing["swapIdeas"] = [{"key": sw["key"], "use": INGREDIENTS[sw["key"]]["mg"], "useMl": INGREDIENTS[sw["key"]]["ml"], "note": sw["note"]}
                            for sw in (INGREDIENTS.get(key, {}).get("swaps") or []) if sw["key"] in INGREDIENTS] if key else []
        ingredients.append(ing)
    out = {k: v for k, v in r.items() if k != "ing"}
    out.update(ingredients=ingredients,
               veg=not any(i["key"] in NONVEG_KEYS for i in ingredients),
               time={"prep": r["prep"], "cook": r["cook"], "total": r["prep"] + r["cook"]})
    return out


def have_ingredient(ing, user_keys):
    """The user's item that covers this ingredient (itself or a substitute), or None."""
    if not ing["key"]:
        return None
    if ing["key"] in user_keys:
        return ing["key"]
    return next((s for s in INGREDIENTS.get(ing["key"], {}).get("subs", []) if s in user_keys and s in INGREDIENTS), None)


def shortage(ing, user_item):
    """2 eggs vs a recipe's 4 eggs -> {have: 2, need: 4, ratio: 0.5}"""
    if not user_item or not user_item["qty"]:
        return None
    need = parse_quantity(ing["measure"])
    if not need or need["unit"] != user_item["qty"]["unit"]:
        return None
    have = user_item["qty"]["qty"]
    if have >= need["qty"] * 0.9:
        return None
    return {"have": have, "need": need["qty"], "unit": need["unit"], "ratio": have / need["qty"]}


def score_recipe(recipe, checked, pantry):
    user_keys = {c["key"] for c in checked if c["key"] and c["status"] != "duplicate"}
    by_key = {c["key"]: c for c in checked if c["key"]}
    used, shortages, ingredients = set(), [], []
    for ing in recipe["ingredients"]:
        got = have_ingredient(ing, user_keys)
        if got and not (ing["staple"] and pantry):
            used.add(got)
            # only compare amounts for the same item (3 onions can't be compared with 15 shallots)
            s = shortage(ing, by_key.get(got)) if got == ing["key"] else None
            if s:
                shortages.append({"name": ing["name"], **s})
        sub = INGREDIENTS[got]["mg"] if got and got != ing["key"] and got in INGREDIENTS else None
        have = bool(got) or (ing["staple"] and pantry) or ing.get("userExtra", False)
        ingredients.append({**ing, "have": have, "sub": sub})

    required = [i for i in ingredients if not (i["staple"] and pantry) and not i["optional"]]
    missing = [i for i in required if not i["have"]]
    # Ingredient Substitution: a missing item the user can swap with something they have
    swaps = []
    for i in missing:
        for sw in (INGREDIENTS.get(i["key"], {}).get("swaps") or []) if i["key"] else []:
            if sw["key"] in user_keys:
                swaps.append({"for": i["name"], "forMg": i["local"]["mg"], "use": INGREDIENTS[sw["key"]]["mg"], "note": sw["note"]})
                break
    main_count = sum(1 for c in checked if c["status"] == "ok")
    ratio = min((s["ratio"] for s in shortages), default=1)
    return {
        **recipe, "ingredients": ingredients, "shortages": shortages,
        "missing": [i["name"] for i in missing],
        "missingLocal": [i["local"]["mg"] or i["name"] for i in missing],
        "missingMl": [f"{i['local']['ml']} ({i['local']['mg'] or i['name']})" if i["local"]["ml"] else i["name"] for i in missing],
        "used": sorted(used),
        "swaps": swaps,
        "usesAll": main_count > 0 and len(used) >= main_count,
        "needCount": len(required),
        "haveCount": len(required) - len(missing),
        "servesNow": max(1, int(recipe["serves"] * ratio)) if shortages else recipe["serves"],
    }


def recommend(checked, pantry, recipes=None, expiring=None):
    """The main function. Returns {'exact': [...], 'close': [...]}
    expiring: {ingredient key: days left} from My Kitchen. Dishes that use
    those items come first, so food doesn't go to waste (Expiry Management)."""
    expiring = expiring or {}
    scored = []
    for r in (recipes or ALL_RECIPES):
        x = score_recipe(r, checked, pantry)
        if not x["used"]:
            continue
        x["usesExpiring"] = [INGREDIENTS[k]["mg"] for k in x["used"] if k in expiring]
        scored.append(x)
    exact = sorted((r for r in scored if not r["missing"]),
                   key=lambda r: (-len(r["usesExpiring"]), -len(r["used"]), r["time"]["total"]))
    close = sorted((r for r in scored if 1 <= len(r["missing"]) <= 2),
                   key=lambda r: (len(r["missing"]), -len(r["usesExpiring"]), -len(r["used"]), -len(r["swaps"]), r["time"]["total"]))[:12]
    return {"exact": exact, "close": close}


def missing_for(recipe, keys, pantry=True):
    """What to buy for a recipe, given the ingredient keys the user has (used by the shopping list)."""
    checked = [{"key": k, "status": "ok", "qty": None} for k in keys]
    return [i for i in score_recipe(recipe, checked, pantry)["ingredients"]
            if not i["have"] and not i["optional"] and not (i["staple"] and pantry)]


def verify_ai(data, checked, pantry):
    """Don't just trust the AI: re-check every AI dish against what the user really has."""
    known = {normalize(r["name"]) for r in ALL_RECIPES}
    usable = [c for c in checked if c["status"] in ("ok", "staple")]
    # items only the AI recognised (e.g. "chakkakuru") count as things the user has
    extra = [normalize(x) for a in data["items"] if a["status"] == "ok" for x in (a["name"], a["input"]) if normalize(x)]
    out = {"exact": [], "close": []}
    for n, r in enumerate(data["only_these"] + data["add_a_few"]):
        if normalize(r["name"]) in known:
            continue
        known.add(normalize(r["name"]))
        recipe = prepare_recipe({
            "id": "ai-" + "-".join(normalize(r["name"]).split())[:60], "name": r["name"], "ml": r["ml"], "region": r["region"], "meal": r["meal"],
            "serves": r["serves"], "level": r["level"], "prep": r["prep"], "cook": r["cook"],
            "serveWith": r["serveWith"], "tip": r["tip"], "steps": r["steps"],
            "ing": [[i["name"], i["measure"], None, i["ml"], i["mg"]] for i in r["ingredients"]],
        })
        recipe.update(ai=True, quantityNote=r["quantityNote"])
        if r["veg"] is False:
            recipe["veg"] = False
        for i in recipe["ingredients"]:
            nm = f" {normalize(i['name'])} "
            if not i["key"] and any(f" {e} " in nm for e in extra):
                i["userExtra"] = True
            if not i["key"] and re.search(r"\b(to serve|garnish|optional)\b", f"{i['name']} {i['measure']}", re.I):
                i["optional"] = True
        scored = score_recipe(recipe, usable, pantry)
        if not scored["used"] and not any(i.get("userExtra") for i in scored["ingredients"]):
            continue
        if not scored["missing"]:
            out["exact"].append(scored)
        elif len(scored["missing"]) <= 2:
            out["close"].append(scored)
    return out


# ---------------------------------------------------------------------------
# 7. Loading the data
# ---------------------------------------------------------------------------

def _load(ingredients, recipes):
    global INGREDIENTS, ALIAS_INDEX, ALIAS_LIST, SPECIFIC_INDEX, NONVEG_KEYS, ALL_RECIPES, RECIPE_BY_ID
    INGREDIENTS = ingredients
    ALIAS_INDEX = {}
    for key, ing in INGREDIENTS.items():
        for a in [ing["name"], *ing["aliases"]]:
            if normalize(a):
                ALIAS_INDEX[normalize(a)] = key
    # longest names first, so "red chilli powder" is found before "red chilli"
    ALIAS_LIST = sorted(ALIAS_INDEX, key=lambda a: -len(a.split(" ")))
    SPECIFIC_INDEX = {normalize(k): v for k, v in SPECIFIC_NAMES.items()}
    NONVEG_KEYS = {k for k, v in INGREDIENTS.items() if v.get("nonveg")}
    resolve.cache_clear()
    ALL_RECIPES = [prepare_recipe(r) for r in recipes]
    RECIPE_BY_ID = {r["id"]: r for r in ALL_RECIPES}


def _load_json():
    swaps = json.loads((DATA / "swaps.json").read_text(encoding="utf-8"))
    ings = {k: {**v, "swaps": swaps.get(k, [])} for k, v in _d["INGREDIENTS"].items()}
    _load(ings, json.loads((DATA / "recipes.json").read_text(encoding="utf-8")))


def ensure_fresh():
    """Called at the start of each request. Reloads from the database when the
    admin has changed a recipe or an ingredient since the last load."""
    global _loaded_version
    from .models import Ingredient, Recipe, SiteSetting
    version = SiteSetting.load().data_version
    if version == _loaded_version:
        return
    ings = {}
    for i in Ingredient.objects.all():
        ings[i.key] = {"name": i.name, "ml": i.ml, "mg": i.mg, "aliases": i.alias_list(),
                       "staple": i.is_staple, "nonveg": i.is_nonveg,
                       "subs": [x.strip() for x in i.subs.split(",") if x.strip()], "swaps": i.swaps or []}
    if ings:
        _load(ings, [r.as_engine_dict() for r in Recipe.objects.filter(is_active=True)])
    _loaded_version = version


_load_json()
