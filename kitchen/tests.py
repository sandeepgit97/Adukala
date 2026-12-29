"""
Tests for Adukala AI.   Run:  python manage.py test
"""

import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from . import engine as E
from .models import AiLog, Feedback, Ingredient, Payment, Recipe, Search

ADMIN = {"username": "adukala", "password": "Test-Admin-Pass-9"}


def admin_client():
    cache.clear()
    c = Client()
    r = c.post("/api/admin/login", json.dumps(ADMIN), content_type="application/json")
    assert r.status_code == 200, r.content
    return c


class EngineTests(TestCase):
    def test_every_recipe_ingredient_is_known_and_has_malayalam(self):
        unknown = [f"{r['id']}: {i['name']}" for r in E.ALL_RECIPES for i in r["ingredients"] if not i["key"]]
        no_ml = [f"{r['id']}: {i['name']}" for r in E.ALL_RECIPES for i in r["ingredients"] if not i["local"]["ml"]]
        self.assertEqual(unknown, [])
        self.assertEqual(no_ml, [])

    def test_malayalam_and_hindi_names(self):
        self.assertEqual(E.resolve("ulli"), "onion")
        self.assertEqual(E.resolve("mutta"), "egg")
        self.assertEqual(E.resolve("aloo"), "potato")
        self.assertEqual(E.resolve("thenga"), "coconut")
        self.assertEqual(E.resolve("kappa"), "tapioca")

    def test_longest_name_wins(self):
        self.assertEqual(E.resolve("red chilli powder"), "chilli_powder")
        self.assertEqual(E.resolve("coconut oil"), "oil")
        self.assertEqual(E.resolve("coconut milk"), "coconut")

    def test_quantities(self):
        self.assertEqual(E.parse_quantity("3 onions")["qty"], 3)
        self.assertEqual(E.parse_quantity("1 kg chicken")["qty"], 1000)
        self.assertIsNone(E.parse_quantity("half dozen eggs"))

    def test_kitchen_check(self):
        c = E.check_items(["tomatoe", "mozzarella", "soap", "kapa", "sex", "onion", "pyaz"])
        self.assertEqual([x["status"] for x in c], ["typo", "foreign", "not_food", "typo", "blocked", "ok", "duplicate"])
        self.assertIn("tomato", c[0]["note"])
        self.assertEqual(c[3]["fix"], "kappa")

    def test_spelling_fix_keeps_the_quantity(self):
        self.assertEqual(E.check_items(["3 tomatoe"])[0]["fixRaw"], "3 tomato")

    def test_warnings(self):
        self.assertEqual(len(E.list_warnings(E.check_items(["egg"]))), 1)
        self.assertIn("basics", E.list_warnings(E.check_items(["salt", "oil"]))[0])

    def test_only_your_items_come_first(self):
        res = E.recommend(E.check_items(["curd", "egg", "brinjal", "inji"]), True)
        ids = [r["id"] for r in res["exact"]]
        for want in ("mutta-porichathu", "vazhuthananga-fry", "inji-thairu"):
            self.assertIn(want, ids)
        self.assertTrue(all(not r["missing"] for r in res["exact"]))
        self.assertTrue(all(1 <= len(r["missing"]) <= 2 for r in res["close"]))

    def test_kitchen_basics_toggle(self):
        checked = E.check_items(["potato"])
        self.assertIn("potato-fry", [r["id"] for r in E.recommend(checked, True)["exact"]])
        self.assertNotIn("potato-fry", [r["id"] for r in E.recommend(checked, False)["exact"]])

    def test_small_quantity_scales_servings(self):
        res = E.recommend(E.check_items(["2 eggs", "onion", "tomato", "green chilli"]), True)
        bhurji = next(r for r in res["exact"] if r["id"] == "egg-bhurji")
        self.assertEqual(bhurji["servesNow"], 1)

    def test_onion_stands_in_for_shallots(self):
        res = E.recommend(E.check_items(["curd", "onion", "green chilli", "ginger"]), True)
        self.assertIn("moru-curry", [r["id"] for r in res["exact"]])

    def test_ai_dishes_are_rechecked(self):
        ai = {"items": [{"input": "chakkakuru", "status": "ok", "name": "Jackfruit seeds"}],
              "only_these": [
                  {"name": "Chakkakuru Fry", "ml": "", "region": "Kerala", "meal": "Lunch", "veg": True, "serves": 2, "prep": 5, "cook": 10,
                   "level": "Easy", "serveWith": "", "tip": "", "quantityNote": "", "steps": ["a"],
                   "ingredients": [{"name": "Chakkakuru", "measure": "1 cup", "ml": "ചക്കക്കുരു", "mg": "Chakkakuru"}, {"name": "Salt", "measure": "", "ml": "", "mg": ""}]},
                  {"name": "Ulli Theeyal", "ml": "", "region": "Kerala", "meal": "Lunch", "veg": True, "serves": 3, "prep": 10, "cook": 25,
                   "level": "Medium", "serveWith": "", "tip": "", "quantityNote": "", "steps": ["a"],
                   "ingredients": [{"name": "Shallots", "measure": "15", "ml": "", "mg": ""}, {"name": "Tamarind", "measure": "small", "ml": "", "mg": ""}]}],
              "add_a_few": []}
        out = E.verify_ai(ai, E.check_items(["chakkakuru", "onion"]), True)
        self.assertEqual([r["name"] for r in out["exact"]], ["Chakkakuru Fry"])
        self.assertEqual([r["name"] for r in out["close"]], ["Ulli Theeyal"])  # the AI claimed "only these", but it needs tamarind


class ApiTests(TestCase):
    def setUp(self):
        self.c = Client(enforce_csrf_checks=False)

    def post(self, url, data=None, client=None):
        return (client or self.c).post(url, json.dumps(data or {}), content_type="application/json")

    def signup(self, username, client=None):
        return self.post("/api/auth/signup", {"username": username, "password": "secret12", "name": username.title()}, client)

    def test_signup_login_and_rules(self):
        self.assertEqual(self.c.get("/api/auth/me").status_code, 401)
        r = self.signup("anu_k")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["status"], "trial")
        self.assertFalse(r.json()["user"]["isAdmin"])
        self.assertEqual(self.signup("anu_k", Client()).status_code, 409)
        self.assertEqual(self.post("/api/auth/signup", {"username": "a", "password": "x"}, Client()).status_code, 400)
        self.assertEqual(self.post("/api/auth/login", {"username": "anu_k", "password": "nope123"}, Client()).status_code, 401)

    def test_search_logs_and_needs_login(self):
        self.assertEqual(self.post("/api/search", {"items": ["egg"]}).status_code, 401)
        self.signup("meera")
        r = self.post("/api/search", {"items": ["curd", "egg", "brinjal", "inji"], "pantry": True})
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(len(r.json()["exact"]), 5)
        self.assertEqual(Search.objects.count(), 1)
        self.assertEqual(User.objects.get(username="meera").profile.search_count, 1)

    def test_csrf_is_required_for_posts(self):
        strict = Client(enforce_csrf_checks=True)
        r = self.post("/api/auth/signup", {"username": "ravi", "password": "secret12"}, strict)
        self.assertEqual(r.status_code, 403)

    def test_trial_end_paywall_and_payment(self):
        self.signup("ravi")
        u = User.objects.get(username="ravi")
        u.profile.trial_ends_at = timezone.now() - timedelta(minutes=1)
        u.profile.save()
        r = self.post("/api/search", {"items": ["egg"]})
        self.assertEqual(r.status_code, 402)

        order = self.post("/api/pay/checkout").json()["orderId"]
        failed = self.post("/api/pay/confirm", {"orderId": order, "outcome": "failed", "method": "upi"}).json()
        self.assertFalse(failed["ok"])
        self.assertEqual(self.post("/api/pay/confirm", {"orderId": order}).status_code, 409)   # closed order can't be reused

        order = self.post("/api/pay/checkout").json()["orderId"]
        ok = self.post("/api/pay/confirm", {"orderId": order, "outcome": "success", "method": "card"}).json()
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["user"]["status"], "active")
        self.assertEqual(self.post("/api/search", {"items": ["egg"]}).status_code, 200)
        self.assertEqual(Payment.objects.filter(status="success").count(), 1)
        self.assertEqual(len(self.c.get("/api/pay/history").json()["payments"]), 2)

    def test_someone_elses_order_is_refused(self):
        self.signup("ravi")
        order = self.post("/api/pay/checkout").json()["orderId"]
        other = Client()
        self.signup("meera", other)
        self.assertEqual(self.post("/api/pay/confirm", {"orderId": order}, other).status_code, 404)

    @override_settings(ADMIN_USERNAME=ADMIN["username"], ADMIN_PASSWORD=ADMIN["password"])
    def test_admin(self):
        admin = admin_client()
        self.assertTrue(admin.get("/api/auth/me").json()["user"]["isAdmin"])
        self.signup("anu_k")
        self.assertEqual(self.c.get("/api/admin/stats").status_code, 403)           # normal users can't see it
        stats = admin.get("/api/admin/stats").json()
        self.assertEqual(stats["counts"]["users"], 2)
        self.assertEqual(len(stats["signups"]), 14)

        anu = User.objects.get(username="anu_k")
        self.assertEqual(self.post("/api/admin/update", {"userId": anu.id, "op": "block"}, admin).json(), {"ok": True})
        self.assertEqual(self.post("/api/search", {"items": ["egg"]}).status_code, 403)
        self.assertEqual(self.post("/api/admin/update", {"userId": User.objects.get(username="adukala").id, "op": "block"}, admin).status_code, 400)
        self.post("/api/admin/update", {"userId": anu.id, "op": "unblock"}, admin)
        self.post("/api/admin/update", {"userId": anu.id, "op": "extend"}, admin)
        users = {u["username"]: u for u in admin.get("/api/admin/users").json()["users"]}
        self.assertEqual(users["anu_k"]["status"], "active")
        self.assertEqual(len(admin.get("/api/admin/users?status=active").json()["users"]), 1)

    @mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test"})
    @mock.patch("kitchen.gemini.call_gemini")
    def test_ai_route(self, fake):
        fake.return_value = {"items": [{"input": "chakkakuru", "status": "ok", "name": "Jackfruit seeds", "ml": "ചക്കക്കുരു"}],
                             "only_these": [{"name": "Chakkakuru Mezhukkupuratti", "ml": "x", "veg": True, "serves": 2, "prep": 5, "cook": 15,
                                             "ingredients": [{"name": "Chakkakuru", "ml": "ചക്കക്കുരു", "mg": "Chakkakuru", "measure": "1 cup"},
                                                             {"name": "Onion", "measure": "1"}], "steps": ["Peel", "Fry"]}],
                             "add_a_few": []}
        self.signup("meera")
        r = self.post("/api/ai", {"items": ["chakkakuru", "onion"]}).json()
        self.assertEqual(r["aiItems"][0]["name"], "Jackfruit seeds")
        self.assertEqual([x["name"] for x in r["exact"]], ["Chakkakuru Mezhukkupuratti"])


class FeatureTests(TestCase):
    """My Kitchen, expiry, favourites, history, customization, shopping list, meal planner, substitution, feedback."""

    def setUp(self):
        self.c = Client()
        self.post("/api/auth/signup", {"username": "meera", "password": "secret12", "name": "Meera"})

    def post(self, url, data=None, client=None):
        return (client or self.c).post(url, json.dumps(data or {}), content_type="application/json")

    def test_my_kitchen_and_expiry(self):
        soon = (timezone.localdate() + timedelta(days=1)).isoformat()
        r = self.post("/api/kitchen/add", {"items": ["200 g paneer"], "expiresOn": soon}).json()
        self.assertEqual(r["added"], 1)
        self.post("/api/kitchen/add", {"items": ["mutta", "xyzq", "soap"]})
        items = self.c.get("/api/kitchen").json()
        self.assertEqual(sorted(i["key"] for i in items["items"]), ["egg", "paneer"])
        self.assertEqual([i["key"] for i in items["expiringSoon"]], ["paneer"])
        # recipes that use the paneer before it expires are flagged and shown first
        res = self.post("/api/search", {"items": ["paneer", "onion", "tomato"], "pantry": True}).json()
        first = (res["exact"] + res["close"])[0]
        self.assertTrue(first["usesExpiring"])

    def test_favourites_history_and_customization(self):
        rid = "mutta-porichathu"
        self.assertTrue(self.post("/api/favourites/toggle", {"recipeId": rid}).json()["saved"])
        self.post("/api/custom/save", {"recipeId": rid, "servings": 3, "skipped": ["Pepper powder", "Not an item"], "notes": "Less chilli"})
        self.post("/api/history/cooked", {"recipeId": rid})
        v = self.post("/api/history/view", {"recipeId": rid}).json()
        self.assertTrue(v["favourite"])
        self.assertEqual(v["cookedCount"], 1)
        self.assertEqual(v["custom"]["servings"], 3)
        self.assertEqual(v["custom"]["notes"], "Less chilli")
        self.assertNotIn("Not an item", v["custom"]["skipped"])
        self.assertEqual([r["id"] for r in self.c.get("/api/favourites").json()["recipes"]], [rid])
        self.assertEqual(self.c.get("/api/history").json()["history"][0]["recipe"]["id"], rid)
        self.assertFalse(self.post("/api/favourites/toggle", {"recipeId": rid}).json()["saved"])
        self.assertEqual(self.post("/api/favourites/toggle", {"recipeId": "no-such-dish"}).status_code, 404)

    def test_shopping_list_merges_and_moves_to_kitchen(self):
        self.post("/api/shopping/add", {"text": "thakkali"})
        r = self.post("/api/shopping/from-recipe", {"recipeId": "paneer-bhurji", "items": ["paneer", "onion"]}).json()
        keys = [i["key"] for i in r["items"]]
        self.assertEqual(keys.count("tomato"), 1)          # added twice, kept once
        self.assertNotIn("paneer", keys)                    # already have it
        self.assertEqual(self.post("/api/shopping/add", {"text": "soap"}).status_code, 400)
        tomato = next(i for i in r["items"] if i["key"] == "tomato")
        self.post("/api/shopping/toggle", {"id": tomato["id"]})
        done = self.post("/api/shopping/clear-done").json()
        self.assertEqual(done["movedToKitchen"], 1)
        self.assertIn("tomato", [i["key"] for i in self.c.get("/api/kitchen").json()["items"]])

    def test_meal_planner(self):
        monday = timezone.localdate() - timedelta(days=timezone.localdate().weekday())
        self.assertEqual(self.post("/api/plan/set", {"date": monday.isoformat(), "slot": "brunch", "recipeId": "puttu"}).status_code, 400)
        self.post("/api/plan/set", {"date": monday.isoformat(), "slot": "breakfast", "recipeId": "puttu"})
        self.post("/api/plan/set", {"date": monday.isoformat(), "slot": "breakfast", "recipeId": "mutta-porichathu"})  # replaces
        week = self.c.get(f"/api/plan?start={monday.isoformat()}").json()
        self.assertEqual([e["recipe"]["id"] for e in week["entries"]], ["mutta-porichathu"])
        self.assertGreater(self.post("/api/plan/shopping", {"start": monday.isoformat()}).json()["added"], 0)
        self.post("/api/plan/clear", {"date": monday.isoformat(), "slot": "breakfast"})
        self.assertEqual(self.c.get(f"/api/plan?start={monday.isoformat()}").json()["entries"], [])

    def test_ingredient_substitution(self):
        res = E.recommend(E.check_items(["potato", "garlic", "dried chilli", "curry leaves"]), True)
        kaya = next(r for r in res["close"] if r["id"] == "kaya-mezhukkupuratti")
        self.assertEqual(kaya["missing"], ["Raw banana"])
        self.assertEqual(kaya["swaps"][0]["use"], E.INGREDIENTS["potato"]["mg"])     # no ethakka? potato works
        self.assertIn("onion", [s["key"] for s in E.INGREDIENTS["shallot"]["swaps"]])

    def test_feedback_and_reply(self):
        self.assertEqual(self.post("/api/feedback/add", {"message": " "}).status_code, 400)
        self.post("/api/feedback/add", {"rating": 9, "category": "recipe", "message": "Add pathiri please"})
        mine = self.c.get("/api/feedback").json()["feedback"]
        self.assertEqual(mine[0]["rating"], 5)


@override_settings(ADMIN_USERNAME=ADMIN["username"], ADMIN_PASSWORD=ADMIN["password"])
class AdminFeatureTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = admin_client()
        self.user = Client()
        self.post("/api/auth/signup", {"username": "anu", "password": "secret12"}, self.user)

    def post(self, url, data=None, client=None):
        return (client or self.admin).post(url, json.dumps(data or {}), content_type="application/json")

    def test_normal_users_are_kept_out(self):
        for url in ["subscriptions", "recipes", "ingredients", "ai", "feedback", "report", "export/users"]:
            self.assertEqual(self.user.get("/api/admin/" + url).status_code, 403, url)

    def test_recipe_management_reaches_users_straight_away(self):
        r = self.post("/api/admin/recipes/save", {"name": "Koorka Mezhukkupuratti", "ml": "കൂർക്ക മെഴുക്കുപുരട്ടി",
            "ingredients": [["Koorka", "250 g"], ["Shallots", "6"], ["Coconut oil", "2 tbsp"], ["Salt", "to taste"]],
            "steps": ["Boil koorka.", "Fry with shallots."]}).json()["recipe"]
        self.assertEqual(r["unknown"], ["Koorka"])           # flagged: not in the ingredient list yet
        self.assertEqual(self.post("/api/admin/ingredients/save", {"name": "Koorka", "ml": "കൂർക്ക", "mg": "Koorka",
                                                                   "aliases": "koorka, chinese potato"}).status_code, 200)
        found = self.post("/api/search", {"items": ["koorka", "ulli"], "pantry": True}, self.user).json()
        self.assertIn("Koorka Mezhukkupuratti", [x["name"] for x in found["exact"]])
        # hide it, and users no longer see it
        self.post("/api/admin/recipes/action", {"id": Recipe.objects.get(name="Koorka Mezhukkupuratti").id, "op": "hide"})
        found = self.post("/api/search", {"items": ["koorka", "ulli"], "pantry": True}, self.user).json()
        self.assertNotIn("Koorka Mezhukkupuratti", [x["name"] for x in found["exact"] + found["close"]])
        # an ingredient used in recipes can't be deleted
        egg = Ingredient.objects.get(key="egg")
        self.assertEqual(self.post("/api/admin/ingredients/delete", {"id": egg.id}).status_code, 400)
        self.assertEqual(self.post("/api/admin/ingredients/save", {"name": "Egg", "ml": "മുട്ട", "mg": "Mutta"}).status_code, 409)

    def test_settings_feedback_ai_and_reports(self):
        self.assertEqual(self.post("/api/admin/settings", {"price": 0, "trialDays": 7}).status_code, 400)
        self.post("/api/admin/settings", {"price": 149, "trialDays": 3})
        self.assertEqual(self.post("/api/pay/checkout", {}, self.user).json()["amount"], 149)
        self.post("/api/feedback/add", {"rating": 4, "category": "problem", "message": "Planner bug"}, self.user)
        f = Feedback.objects.get()
        self.post("/api/admin/feedback/reply", {"id": f.id, "reply": "Fixed, thanks", "status": "resolved"})
        mine = self.user.get("/api/feedback").json()["feedback"][0]
        self.assertEqual(mine["reply"], "Fixed, thanks")
        AiLog.objects.create(user=User.objects.get(username="anu"), items="egg", model="m", ok=False, error="busy", latency_ms=900)
        ai = self.admin.get("/api/admin/ai").json()
        self.assertEqual(ai["summary"]["successRate"], 0)
        rep = self.admin.get("/api/admin/report").json()
        self.assertEqual(rep["summary"]["newUsers"], 2)         # the admin account and anu
        self.assertEqual(len(rep["revenueByDay"]), 30)
        csv_text = self.admin.get("/api/admin/export/users").content.decode("utf-8-sig")
        self.assertEqual(len(csv_text.strip().splitlines()), 3)
        self.assertEqual(self.admin.get("/api/admin/export/nope").status_code, 404)


@override_settings(ADMIN_USERNAME=ADMIN["username"], ADMIN_PASSWORD=ADMIN["password"])
class AdminLoginTests(TestCase):
    """Only the one admin, with the right password, through the admin login, gets in."""

    def setUp(self):
        cache.clear()

    def post(self, c, url, data):
        return c.post(url, json.dumps(data), content_type="application/json")

    def test_wrong_password_and_lockout(self):
        c = Client()
        self.assertEqual(self.post(c, "/api/admin/login", {"username": "adukala", "password": "nope"}).status_code, 401)
        self.assertEqual(self.post(c, "/api/admin/login", {"username": "someone", "password": ADMIN["password"]}).status_code, 401)
        for _ in range(3):
            self.post(c, "/api/admin/login", {"username": "adukala", "password": "nope"})
        # 5 wrong tries: even the right password waits now
        self.assertEqual(self.post(c, "/api/admin/login", ADMIN).status_code, 429)

    def test_admin_name_cant_be_taken_or_used_in_the_app(self):
        c = Client()
        for name in ("adukala", "admin"):
            r = self.post(c, "/api/auth/signup", {"username": name, "password": "secret12"})
            self.assertEqual(r.status_code, 409, name)
        admin_client()
        # the admin account has no password for the normal login
        self.assertEqual(self.post(c, "/api/auth/login", ADMIN).status_code, 401)

    def test_no_one_else_is_admin(self):
        u = Client()
        self.post(u, "/api/auth/signup", {"username": "meera", "password": "secret12"})
        meera = User.objects.get(username="meera")
        meera.is_staff = meera.is_superuser = True     # even if someone flips the flag by hand
        meera.save()
        self.assertEqual(u.get("/api/admin/stats").status_code, 403)
        self.assertEqual(u.get("/django-admin/").status_code, 302)   # sent to the login form, no access
        admin = admin_client()
        meera.refresh_from_db()
        self.assertFalse(meera.is_staff)                 # admin login removes any other admin
        self.assertEqual(admin.get("/api/admin/stats").status_code, 200)
        self.assertEqual(admin.get("/django-admin/").status_code, 200)
        r = self.post(admin, "/api/admin/update", {"userId": meera.id, "op": "make_admin"})
        self.assertEqual(r.status_code, 400)

    @override_settings(ADMIN_PASSWORD="")
    def test_not_set_up(self):
        self.assertEqual(self.post(Client(), "/api/admin/login", {"username": "adukala", "password": ""}).status_code, 503)
