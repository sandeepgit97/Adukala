"""Fills the Ingredient and Recipe tables from the JSON files in kitchen/data."""

import json
from pathlib import Path

from django.conf import settings
from django.db import migrations

DATA = Path(__file__).resolve().parent.parent / "data"


def seed(apps, schema_editor):
    Ingredient = apps.get_model("kitchen", "Ingredient")
    Recipe = apps.get_model("kitchen", "Recipe")
    SiteSetting = apps.get_model("kitchen", "SiteSetting")
    d = json.loads((DATA / "ingredients.json").read_text(encoding="utf-8"))
    swaps = json.loads((DATA / "swaps.json").read_text(encoding="utf-8"))
    for key, ing in d["INGREDIENTS"].items():
        Ingredient.objects.update_or_create(key=key, defaults=dict(
            name=ing["name"], ml=ing["ml"], mg=ing["mg"], aliases=", ".join(ing["aliases"]),
            is_staple=bool(ing.get("staple")), is_nonveg=bool(ing.get("nonveg")),
            subs=", ".join(ing.get("subs", [])), swaps=swaps.get(key, [])))
    for r in json.loads((DATA / "recipes.json").read_text(encoding="utf-8")):
        Recipe.objects.update_or_create(slug=r["id"], defaults=dict(
            name=r["name"], ml=r.get("ml", ""), region=r.get("region", "Kerala"), meal=r.get("meal", ""),
            serves=r["serves"], level=r["level"], prep=r["prep"], cook=r["cook"],
            serve_with=r.get("serveWith", ""), tip=r.get("tip", ""), ingredients=r["ing"], steps=r["steps"]))
    SiteSetting.objects.update_or_create(pk=1, defaults=dict(
        plan_price=settings.PLAN_PRICE, trial_days=settings.TRIAL_DAYS, data_version=1))


class Migration(migrations.Migration):
    dependencies = [("kitchen", "0002_ingredient_recipe_sitesetting_ailog_feedback_and_more")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
