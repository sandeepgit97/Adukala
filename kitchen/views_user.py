"""
User features beyond search:
My Kitchen (with expiry dates), Favourites, Recipe History, Recipe Customization,
Smart Shopping List, Meal Planner and Feedback.
"""

from datetime import date, timedelta

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import engine
from .models import Favourite, Feedback, KitchenItem, MealPlan, RecipeCustomization, RecipeHistory, ShoppingItem
from .views import api_user, body, err

SLOTS = ("breakfast", "lunch", "dinner")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def clean_snapshot(snap):
    """An AI dish sent back by the page. Rebuilt from its plain fields so nothing odd is stored."""
    if not isinstance(snap, dict) or not str(snap.get("name", "")).strip():
        return None
    s = lambda v, n=200: str(v or "")[:n]
    rows = []
    for i in (snap.get("ingredients") or [])[:25]:
        if isinstance(i, dict) and i.get("name"):
            loc = i.get("local") or {}
            rows.append([s(i["name"], 60), s(i.get("measure"), 60), "optional" if i.get("optional") else None, s(loc.get("ml"), 60), s(loc.get("mg"), 60)])
    if not rows:
        return None
    def num(v, d):
        try:
            return max(0, min(300, int(v)))
        except (TypeError, ValueError):
            return d
    recipe = engine.prepare_recipe({
        "id": "ai-" + "-".join(engine.normalize(snap["name"]).split())[:60], "name": s(snap["name"], 100), "ml": s(snap.get("ml"), 100),
        "region": s(snap.get("region"), 40), "meal": s(snap.get("meal"), 40), "serves": num(snap.get("serves"), 2) or 2,
        "level": s(snap.get("level"), 10) or "Easy", "prep": num(snap.get("prep"), 10), "cook": num(snap.get("cook"), 15),
        "serveWith": s(snap.get("serveWith"), 160), "tip": s(snap.get("tip"), 300),
        "steps": [s(x, 400) for x in (snap.get("steps") or [])[:12]], "ing": rows,
    })
    recipe["ai"] = True
    return recipe


def find_recipe(recipe_id, snapshot=None):
    """A built-in recipe by its id, or an AI dish from its saved copy."""
    recipe_id = str(recipe_id or "")[:80]
    if recipe_id in engine.RECIPE_BY_ID:
        return engine.RECIPE_BY_ID[recipe_id]
    if recipe_id.startswith("ai-") and snapshot:
        return clean_snapshot(snapshot)
    return None


def stored(recipe_id, snapshot):
    """What to show for a saved recipe: the current version, or a note that it was removed."""
    return find_recipe(recipe_id, snapshot) or {"id": recipe_id, "removed": True}


def kitchen_keys(user):
    return set(user.kitchen.exclude(key="").values_list("key", flat=True))


def item_json(k, today):
    ing = engine.INGREDIENTS.get(k.key, {})
    days = (k.expires_on - today).days if k.expires_on else None
    return {"id": k.id, "text": k.text, "key": k.key, "ml": ing.get("ml", ""), "mg": ing.get("mg", ""),
            "expiresOn": k.expires_on, "daysLeft": days}


def parse_date(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# My Kitchen and Expiry Management
# ---------------------------------------------------------------------------

@require_GET
@api_user(paid=True)
def kitchen(request):
    today = timezone.localdate()
    items = [item_json(k, today) for k in request.user.kitchen.all()]
    soon = [i for i in items if i["daysLeft"] is not None and i["daysLeft"] <= 3]
    return JsonResponse({"items": items, "expiringSoon": soon})


@require_POST
@api_user(paid=True)
def kitchen_add(request):
    data = body(request)
    texts = data.get("items") if isinstance(data.get("items"), list) else [data.get("text", "")]
    expires = parse_date(data.get("expiresOn"))
    checked = engine.check_items([str(t).strip()[:40] for t in texts if str(t).strip()][:30])
    added, skipped = 0, []
    have = {k.key: k for k in request.user.kitchen.exclude(key="")}
    for c in checked:
        if c["status"] not in ("ok", "staple"):
            skipped.append(c["raw"])
            continue
        if c["key"] in have:              # already in My Kitchen: just update the amount / date
            k = have[c["key"]]
            k.text = c["raw"]
            if expires:
                k.expires_on = expires
            k.save()
        else:
            have[c["key"]] = KitchenItem.objects.create(user=request.user, text=c["raw"], key=c["key"], expires_on=expires)
            added += 1
    return JsonResponse({"added": added, "skipped": skipped})


@require_POST
@api_user(paid=True)
def kitchen_update(request):
    data = body(request)
    k = request.user.kitchen.filter(id=data.get("id")).first()
    if not k:
        return err("Item not found.", 404)
    k.expires_on = parse_date(data.get("expiresOn"))
    k.save()
    return JsonResponse({"ok": True})


@require_POST
@api_user(paid=True)
def kitchen_delete(request):
    request.user.kitchen.filter(id=body(request).get("id")).delete()
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Favourites, history and customization
# ---------------------------------------------------------------------------

@require_GET
@api_user(paid=True)
def favourites(request):
    return JsonResponse({"recipes": [stored(f.recipe_id, f.snapshot) for f in request.user.favourites.all()]})


@require_POST
@api_user(paid=True)
def favourite_toggle(request):
    data = body(request)
    recipe = find_recipe(data.get("recipeId"), data.get("snapshot"))
    if not recipe:
        return err("Recipe not found.", 404)
    fav = request.user.favourites.filter(recipe_id=recipe["id"]).first()
    if fav:
        fav.delete()
        return JsonResponse({"saved": False})
    Favourite.objects.create(user=request.user, recipe_id=recipe["id"], name=recipe["name"],
                             snapshot=recipe if recipe.get("ai") else None)
    return JsonResponse({"saved": True})


@require_GET
@api_user(paid=True)
def history(request):
    rows = request.user.history.all()[:50]
    return JsonResponse({"history": [{"recipe": stored(h.recipe_id, h.snapshot), "viewedAt": h.viewed_at,
                                      "cookedCount": h.cooked_count, "lastCookedAt": h.last_cooked_at} for h in rows]})


def _touch_history(request, cooked):
    data = body(request)
    recipe = find_recipe(data.get("recipeId"), data.get("snapshot"))
    if not recipe:
        return None
    h, _ = RecipeHistory.objects.get_or_create(user=request.user, recipe_id=recipe["id"], defaults={"name": recipe["name"]})
    h.name = recipe["name"]
    h.snapshot = recipe if recipe.get("ai") else None
    h.viewed_at = timezone.now()
    if cooked:
        h.cooked_count += 1
        h.last_cooked_at = timezone.now()
    h.save()
    # keep the last 50
    old = request.user.history.all()[50:]
    RecipeHistory.objects.filter(id__in=[x.id for x in old]).delete()
    return h


@require_POST
@api_user(paid=True)
def history_view(request):
    """Called when a recipe is opened. Also returns whether it is a favourite and the user's saved version."""
    h = _touch_history(request, cooked=False)
    if not h:
        return err("Recipe not found.", 404)
    c = request.user.customizations.filter(recipe_id=h.recipe_id).first()
    return JsonResponse({
        "favourite": request.user.favourites.filter(recipe_id=h.recipe_id).exists(),
        "cookedCount": h.cooked_count,
        "custom": {"servings": c.servings, "skipped": c.skipped, "notes": c.notes} if c else None,
    })


@require_POST
@api_user(paid=True)
def history_cooked(request):
    h = _touch_history(request, cooked=True)
    if not h:
        return err("Recipe not found.", 404)
    return JsonResponse({"cookedCount": h.cooked_count})


@require_POST
@api_user(paid=True)
def custom_save(request):
    data = body(request)
    recipe = find_recipe(data.get("recipeId"), data.get("snapshot"))
    if not recipe:
        return err("Recipe not found.", 404)
    names = {i["name"] for i in recipe["ingredients"]}
    try:
        servings = max(1, min(50, int(data.get("servings") or recipe["serves"])))
    except (TypeError, ValueError):
        servings = recipe["serves"]
    RecipeCustomization.objects.update_or_create(user=request.user, recipe_id=recipe["id"], defaults={
        "servings": servings,
        "skipped": [n for n in (data.get("skipped") or []) if n in names],
        "notes": str(data.get("notes", ""))[:2000],
    })
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Smart Shopping List
# ---------------------------------------------------------------------------

def add_to_shopping(user, ingredients, recipe_name):
    """Adds items, combining with ones already on the list. Returns how many lines changed."""
    current = {(s.key or s.name.lower()): s for s in user.shopping.filter(done=False)}
    changed = 0
    for i in ingredients:
        local = i.get("local") or engine.local_name(i)
        ident = i.get("key") or i["name"].lower()
        row = current.get(ident)
        if row:
            if recipe_name and recipe_name not in row.for_recipes:
                row.for_recipes = ", ".join(x for x in [row.for_recipes, recipe_name] if x)[:300]
                if i.get("measure"):
                    row.qty = " + ".join(x for x in [row.qty, i["measure"]] if x)[:120]
                row.save()
                changed += 1
        else:
            current[ident] = ShoppingItem.objects.create(
                user=user, key=i.get("key") or "", name=(local.get("mg") or i["name"])[:80], ml=(local.get("ml") or "")[:80],
                qty=(i.get("measure") or "")[:120], for_recipes=(recipe_name or "")[:300])
            changed += 1
    return changed


def shopping_json(user):
    return [{"id": s.id, "key": s.key, "name": s.name, "ml": s.ml, "qty": s.qty, "forRecipes": s.for_recipes, "done": s.done}
            for s in user.shopping.all()]


@require_GET
@api_user(paid=True)
def shopping(request):
    return JsonResponse({"items": shopping_json(request.user)})


@require_POST
@api_user(paid=True)
def shopping_add(request):
    name = str(body(request).get("name", "")).strip()[:80]
    if not name:
        return err("Type an item.", 400)
    c = engine.check_items([name])[0]
    if c["status"] in ("blocked", "not_food"):
        return err(c["note"] or "That isn't a kitchen item.", 400)
    key = c["key"] or ""
    q = engine.parse_quantity(name)
    ing = {"key": key, "name": engine.INGREDIENTS[key]["name"] if key else name, "measure": q["prefix"] if q else ""}
    add_to_shopping(request.user, [ing], "")
    return JsonResponse({"items": shopping_json(request.user)})


@require_POST
@api_user(paid=True)
def shopping_from_recipe(request):
    """Adds what's missing for a recipe, checked against the typed items and My Kitchen."""
    data = body(request)
    recipe = find_recipe(data.get("recipeId"), data.get("snapshot"))
    if not recipe:
        return err("Recipe not found.", 404)
    typed = [c["key"] for c in engine.check_items([str(x)[:40] for x in (data.get("items") or [])[:20]]) if c["key"]]
    keys = kitchen_keys(request.user) | set(typed)
    skipped = set(data.get("skipped") or [])
    missing = [i for i in engine.missing_for(recipe, keys, data.get("pantry") is not False) if i["name"] not in skipped]
    changed = add_to_shopping(request.user, missing, recipe["name"])
    return JsonResponse({"added": changed, "items": shopping_json(request.user)})


@require_POST
@api_user(paid=True)
def shopping_toggle(request):
    s = request.user.shopping.filter(id=body(request).get("id")).first()
    if s:
        s.done = not s.done
        s.save()
    return JsonResponse({"items": shopping_json(request.user)})


@require_POST
@api_user(paid=True)
def shopping_delete(request):
    request.user.shopping.filter(id=body(request).get("id")).delete()
    return JsonResponse({"items": shopping_json(request.user)})


@require_POST
@api_user(paid=True)
def shopping_clear_done(request):
    """Ticked items are cleared. They also go into My Kitchen, because they've been bought."""
    bought = list(request.user.shopping.filter(done=True))
    have = kitchen_keys(request.user)
    for s in bought:
        if s.key and s.key not in have:
            KitchenItem.objects.create(user=request.user, text=engine.INGREDIENTS.get(s.key, {}).get("name", s.name)[:40], key=s.key)
            have.add(s.key)
    request.user.shopping.filter(done=True).delete()
    return JsonResponse({"items": shopping_json(request.user), "movedToKitchen": len(bought)})


# ---------------------------------------------------------------------------
# Meal Planner
# ---------------------------------------------------------------------------

def week_start(v):
    d = parse_date(v) or timezone.localdate()
    return d - timedelta(days=d.weekday())   # Monday


@require_GET
@api_user(paid=True)
def plan(request):
    start = week_start(request.GET.get("start"))
    rows = request.user.meal_plan.filter(date__gte=start, date__lt=start + timedelta(days=7))
    return JsonResponse({"start": start, "entries": [
        {"date": m.date, "slot": m.slot, "recipe": stored(m.recipe_id, m.snapshot)} for m in rows]})


@require_POST
@api_user(paid=True)
def plan_set(request):
    data = body(request)
    day, slot = parse_date(data.get("date")), data.get("slot")
    if not day or slot not in SLOTS:
        return err("Pick a day and a meal.", 400)
    recipe = find_recipe(data.get("recipeId"), data.get("snapshot"))
    if not recipe:
        return err("Recipe not found.", 404)
    MealPlan.objects.update_or_create(user=request.user, date=day, slot=slot, defaults={
        "recipe_id": recipe["id"], "name": recipe["name"], "snapshot": recipe if recipe.get("ai") else None})
    return JsonResponse({"ok": True})


@require_POST
@api_user(paid=True)
def plan_clear(request):
    data = body(request)
    request.user.meal_plan.filter(date=parse_date(data.get("date")), slot=data.get("slot")).delete()
    return JsonResponse({"ok": True})


@require_POST
@api_user(paid=True)
def plan_shopping(request):
    """Everything missing for the week's meals goes on the shopping list."""
    start = week_start(body(request).get("start"))
    keys = kitchen_keys(request.user)
    changed = 0
    for m in request.user.meal_plan.filter(date__gte=start, date__lt=start + timedelta(days=7)):
        recipe = find_recipe(m.recipe_id, m.snapshot)
        if recipe:
            changed += add_to_shopping(request.user, engine.missing_for(recipe, keys), recipe["name"])
    return JsonResponse({"added": changed})


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------

@require_GET
@api_user()
def feedback(request):
    return JsonResponse({"feedback": [{"id": f.id, "rating": f.rating, "category": f.get_category_display(), "message": f.message,
                                       "status": f.status, "reply": f.admin_reply, "createdAt": f.created_at}
                                      for f in request.user.feedback.all()[:20]]})


@require_POST
@api_user()
def feedback_add(request):
    data = body(request)
    message = str(data.get("message", "")).strip()
    if len(message) < 5:
        return err("Please write a few words.", 400)
    try:
        rating = max(1, min(5, int(data.get("rating", 5))))
    except (TypeError, ValueError):
        rating = 5
    category = data.get("category") if data.get("category") in dict(Feedback.CATEGORIES) else "other"
    Feedback.objects.create(user=request.user, rating=rating, category=category, message=message[:2000])
    return JsonResponse({"ok": True})
