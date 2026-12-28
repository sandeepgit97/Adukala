"""
Admin panel API (admins only):
Dashboard, User Management, Subscription Management, Recipe Management,
Ingredient Management, AI Monitoring, Feedback Management and Reports.
"""

import csv
import re
from collections import Counter
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from . import engine
from .models import AiLog, Feedback, Ingredient, Payment, Recipe, Search, SiteSetting
from .views import api_user, body, err

admin_only = api_user(admin=True)


def day_start(d):
    return timezone.make_aware(datetime.combine(d, time.min))


def date_range(request):
    """?from=YYYY-MM-DD&to=YYYY-MM-DD, default the last 30 days."""
    today = timezone.localdate()
    try:
        end = date.fromisoformat(request.GET.get("to", "")) if request.GET.get("to") else today
        start = date.fromisoformat(request.GET.get("from", "")) if request.GET.get("from") else end - timedelta(days=29)
    except ValueError:
        start, end = today - timedelta(days=29), today
    if start > end:
        start, end = end, start
    return start, end, day_start(start), day_start(end + timedelta(days=1))


def per_day(qs, field, first_day, days):
    counts = dict(qs.filter(**{f"{field}__date__gte": first_day}).annotate(d=TruncDate(field))
                  .values_list("d").annotate(c=Count("id")).values_list("d", "c"))
    return [{"day": (first_day + timedelta(days=i)).isoformat(), "count": counts.get(first_day + timedelta(days=i), 0)} for i in range(days)]


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@require_GET
@admin_only
def stats(request):
    now = timezone.now()
    paying = Q(profile__is_blocked=False, profile__plan_ends_at__gt=now)
    not_paying = Q(profile__plan_ends_at__isnull=True) | Q(profile__plan_ends_at__lte=now)
    counts = User.objects.aggregate(
        users=Count("id"),
        paying=Count("id", filter=paying),
        trial=Count("id", filter=Q(profile__is_blocked=False, profile__trial_ends_at__gt=now) & not_paying),
        expired=Count("id", filter=Q(profile__is_blocked=False) & not_paying & (Q(profile__trial_ends_at__isnull=True) | Q(profile__trial_ends_at__lte=now))),
        blocked=Count("id", filter=Q(profile__is_blocked=True)),
        new7=Count("id", filter=Q(date_joined__gt=now - timedelta(days=7))),
    )
    paid = Payment.objects.filter(status="success")
    month_start = day_start(timezone.localdate().replace(day=1))
    money = {"total": paid.aggregate(s=Sum("amount"))["s"] or 0,
             "month": paid.filter(paid_at__gte=month_start).aggregate(s=Sum("amount"))["s"] or 0,
             "count": paid.count()}
    today = day_start(timezone.localdate())
    searches = {"today": Search.objects.filter(created_at__gte=today).count(),
                "week": Search.objects.filter(created_at__gt=now - timedelta(days=7)).count(),
                "total": Search.objects.count()}
    first = timezone.localdate() - timedelta(days=13)
    counter = Counter()
    for items in Search.objects.filter(created_at__gt=now - timedelta(days=30)).values_list("items", flat=True):
        counter.update(k for k in items.split(",") if k)
    top = [{"key": k, "name": engine.INGREDIENTS.get(k, {}).get("mg", k), "ml": engine.INGREDIENTS.get(k, {}).get("ml", ""), "count": c}
           for k, c in counter.most_common(8)]
    return JsonResponse({
        "counts": counts, "money": money, "searches": searches,
        "signups": per_day(User.objects.all(), "date_joined", first, 14), "topItems": top,
        "feedbackNew": Feedback.objects.filter(status="new").count(),
        "aiToday": AiLog.objects.filter(created_at__gte=today).count(),
        "recipes": Recipe.objects.filter(is_active=True).count(), "ingredients": Ingredient.objects.count(),
    })


# ---------------------------------------------------------------------------
# User Management
# ---------------------------------------------------------------------------

def user_rows(qs):
    rows = []
    for u in qs:
        p = u.profile
        rows.append({"id": u.id, "username": u.username, "name": u.first_name, "is_admin": u.is_staff,
                     "is_blocked": p.is_blocked, "trial_ends_at": p.trial_ends_at, "plan_ends_at": p.plan_ends_at,
                     "search_count": p.search_count, "created_at": u.date_joined, "last_login_at": u.last_login,
                     "paid_total": getattr(u, "paid_total", 0) or 0, "status": p.status()})
    return rows


def users_qs():
    return User.objects.select_related("profile").annotate(
        paid_total=Sum("payments__amount", filter=Q(payments__status="success"))).order_by("-date_joined")


@require_GET
@admin_only
def users(request):
    q = request.GET.get("q", "").strip()[:40]
    want = request.GET.get("status", "all")
    qs = users_qs()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q))
    rows = [r for r in user_rows(qs[:500]) if want == "all" or r["status"] == want]
    return JsonResponse({"users": rows})


@require_POST
@admin_only
def update_user(request):
    data = body(request)
    op = str(data.get("op", ""))
    try:
        target = User.objects.select_related("profile").get(id=int(data.get("userId")))
    except (User.DoesNotExist, TypeError, ValueError):
        return err("User not found.", 404)
    if target.id == request.user.id and op in ("block", "delete", "remove_admin"):
        return err("You can't do that to your own account.", 400)
    p = target.profile
    now = timezone.now()
    if op == "extend":
        p.add_month()
    elif op == "cancel":
        p.plan_ends_at = None
    elif op == "reset_trial":
        p.trial_ends_at = now + timedelta(days=SiteSetting.load().trial_days)
    elif op == "end_trial":
        p.trial_ends_at = now
    elif op in ("block", "unblock"):
        p.is_blocked = op == "block"
    elif op in ("make_admin", "remove_admin"):
        target.is_staff = target.is_superuser = op == "make_admin"
        target.save(update_fields=["is_staff", "is_superuser"])
    elif op == "delete":
        target.delete()
        return JsonResponse({"ok": True})
    else:
        return err("Unknown change.", 400)
    p.save()
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Subscription Management
# ---------------------------------------------------------------------------

@require_GET
@admin_only
def subscriptions(request):
    now = timezone.now()
    plan = SiteSetting.load()
    qs = users_qs()
    active = user_rows(qs.filter(profile__plan_ends_at__gt=now, profile__is_blocked=False).order_by("profile__plan_ends_at"))
    trials_ending = user_rows(qs.filter(profile__trial_ends_at__gt=now, profile__trial_ends_at__lte=now + timedelta(days=3))
                              .filter(Q(profile__plan_ends_at__isnull=True) | Q(profile__plan_ends_at__lte=now)).order_by("profile__trial_ends_at"))
    renewals = user_rows(qs.filter(profile__plan_ends_at__gt=now, profile__plan_ends_at__lte=now + timedelta(days=5)))
    pays = Payment.objects.exclude(status="created").select_related("user")[:300]
    return JsonResponse({
        "settings": {"price": plan.plan_price, "trialDays": plan.trial_days, "planDays": settings.PLAN_DAYS},
        "active": active, "trialsEnding": trials_ending, "renewalsDue": renewals,
        "payments": [{"order_id": p.order_id, "amount": p.amount, "status": p.status, "method": p.method,
                      "created_at": p.created_at, "paid_at": p.paid_at, "username": p.user.username} for p in pays],
    })


@require_POST
@admin_only
def save_settings(request):
    data = body(request)
    try:
        price, trial = int(data.get("price")), int(data.get("trialDays"))
    except (TypeError, ValueError):
        return err("Enter whole numbers.", 400)
    if not (1 <= price <= 10000 and 0 <= trial <= 90):
        return err("Price must be ₹1 to ₹10,000 and the trial 0 to 90 days.", 400)
    SiteSetting.objects.filter(pk=SiteSetting.load().pk).update(plan_price=price, trial_days=trial)
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Recipe Management
# ---------------------------------------------------------------------------

def recipe_json(r):
    unknown = [row[0] for row in r.ingredients if not engine.resolve(row[0])]
    return {"id": r.id, "slug": r.slug, "name": r.name, "ml": r.ml, "region": r.region, "meal": r.meal,
            "serves": r.serves, "level": r.level, "prep": r.prep, "cook": r.cook, "serveWith": r.serve_with,
            "tip": r.tip, "ingredients": r.ingredients, "steps": r.steps, "isActive": r.is_active,
            "unknown": unknown, "updatedAt": r.updated_at}


@require_GET
@admin_only
def recipes(request):
    q = request.GET.get("q", "").strip()
    qs = Recipe.objects.all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(ml__icontains=q) | Q(region__icontains=q))
    return JsonResponse({"recipes": [recipe_json(r) for r in qs]})


@require_POST
@admin_only
def save_recipe(request):
    d = body(request)
    name = str(d.get("name", "")).strip()[:100]
    if not name:
        return err("Give the recipe a name.", 400)
    rows = []
    for row in d.get("ingredients") or []:
        if isinstance(row, list) and row and str(row[0]).strip():
            r = [str(row[0]).strip()[:60], str(row[1] if len(row) > 1 else "").strip()[:60]]
            if len(row) > 2 and row[2]:
                r.append("optional")
            rows.append(r)
    steps = [str(s).strip()[:400] for s in d.get("steps") or [] if str(s).strip()]
    if not rows or not steps:
        return err("Add at least one ingredient and one step.", 400)

    def num(key, lo, hi, default):
        try:
            return max(lo, min(hi, int(d.get(key))))
        except (TypeError, ValueError):
            return default

    fields = dict(name=name, ml=str(d.get("ml", "")).strip()[:100], region=str(d.get("region", "Kerala")).strip()[:40] or "Kerala",
                  meal=str(d.get("meal", "")).strip()[:40], serves=num("serves", 1, 50, 2),
                  level=d.get("level") if d.get("level") in ("Easy", "Medium", "Involved") else "Easy",
                  prep=num("prep", 0, 600, 10), cook=num("cook", 0, 600, 15),
                  serve_with=str(d.get("serveWith", "")).strip()[:160], tip=str(d.get("tip", "")).strip()[:300],
                  ingredients=rows, steps=steps, is_active=d.get("isActive", True) is not False)
    if d.get("id"):
        r = Recipe.objects.filter(id=d["id"]).first()
        if not r:
            return err("Recipe not found.", 404)
        for k, v in fields.items():
            setattr(r, k, v)
        r.save()
    else:
        base = slugify(name)[:50] or "recipe"
        slug, n = base, 2
        while Recipe.objects.filter(slug=slug).exists():
            slug, n = f"{base}-{n}", n + 1
        r = Recipe.objects.create(slug=slug, **fields)
    return JsonResponse({"recipe": recipe_json(r)})


@require_POST
@admin_only
def recipe_action(request):
    d = body(request)
    r = Recipe.objects.filter(id=d.get("id")).first()
    if not r:
        return err("Recipe not found.", 404)
    if d.get("op") == "delete":
        r.delete()
    elif d.get("op") in ("hide", "show"):
        r.is_active = d["op"] == "show"
        r.save()
    else:
        return err("Unknown change.", 400)
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Ingredient Management
# ---------------------------------------------------------------------------

def ingredient_json(i, usage):
    return {"id": i.id, "key": i.key, "name": i.name, "ml": i.ml, "mg": i.mg, "aliases": i.aliases,
            "isStaple": i.is_staple, "isNonveg": i.is_nonveg, "subs": i.subs, "swaps": i.swaps,
            "usedIn": usage.get(i.key, 0)}


def ingredient_usage():
    usage = Counter()
    for r in engine.ALL_RECIPES:
        usage.update({i["key"] for i in r["ingredients"] if i["key"]})
    return usage


@require_GET
@admin_only
def ingredients(request):
    q = request.GET.get("q", "").strip()
    qs = Ingredient.objects.all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(ml__icontains=q) | Q(mg__icontains=q) | Q(aliases__icontains=q))
    usage = ingredient_usage()
    return JsonResponse({"ingredients": [ingredient_json(i, usage) for i in qs]})


@require_POST
@admin_only
def save_ingredient(request):
    d = body(request)
    name = str(d.get("name", "")).strip()[:60]
    ml = str(d.get("ml", "")).strip()[:60]
    mg = str(d.get("mg", "")).strip()[:60]
    if not name or not ml or not mg:
        return err("English, Malayalam and Manglish names are all needed.", 400)
    keys = set(Ingredient.objects.values_list("key", flat=True))
    subs = ", ".join(k.strip() for k in str(d.get("subs", "")).split(",") if k.strip() in keys)
    swaps = []
    for line in str(d.get("swaps", "")).splitlines():     # "onion: Use 1 onion for 8 shallots"
        m = re.match(r"\s*([a-z0-9_]+)\s*:\s*(.+)", line)
        if m and m.group(1) in keys:
            swaps.append({"key": m.group(1), "note": m.group(2).strip()[:160]})
    fields = dict(name=name, ml=ml, mg=mg, aliases=str(d.get("aliases", "")).strip()[:1000],
                  is_staple=bool(d.get("isStaple")), is_nonveg=bool(d.get("isNonveg")), subs=subs, swaps=swaps)
    if d.get("id"):
        i = Ingredient.objects.filter(id=d["id"]).first()
        if not i:
            return err("Ingredient not found.", 404)
        for k, v in fields.items():
            setattr(i, k, v)
        i.save()
    else:
        key = slugify(name).replace("-", "_")[:40] or "item"
        if key in keys:
            return err(f'"{name}" is already in the list.', 409)
        i = Ingredient.objects.create(key=key, **fields)
    return JsonResponse({"ok": True, "id": i.id})


@require_POST
@admin_only
def delete_ingredient(request):
    i = Ingredient.objects.filter(id=body(request).get("id")).first()
    if not i:
        return err("Ingredient not found.", 404)
    used = ingredient_usage().get(i.key, 0)
    if used:
        return err(f"{i.name} is used in {used} recipes. Remove it from those recipes first.", 400)
    i.delete()
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# AI Monitoring
# ---------------------------------------------------------------------------

@require_GET
@admin_only
def ai_monitor(request):
    now = timezone.now()
    week = AiLog.objects.filter(created_at__gt=now - timedelta(days=7))
    agg = week.aggregate(calls=Count("id"), good=Count("id", filter=Q(ok=True)), latency=Avg("latency_ms", filter=Q(ok=True)),
                         returned=Sum("returned"), exact=Sum("shown_exact"), close=Sum("shown_close"))
    returned = agg["returned"] or 0
    kept = (agg["exact"] or 0) + (agg["close"] or 0)
    logs = AiLog.objects.select_related("user")[:100]
    return JsonResponse({
        "enabled": bool(__import__("os").environ.get("GEMINI_API_KEY")),
        "summary": {"today": AiLog.objects.filter(created_at__gte=day_start(timezone.localdate())).count(),
                    "week": agg["calls"], "successRate": round(100 * agg["good"] / agg["calls"]) if agg["calls"] else None,
                    "avgLatency": round(agg["latency"]) if agg["latency"] else None,
                    "keptRate": round(100 * kept / returned) if returned else None,
                    "exactShare": round(100 * (agg["exact"] or 0) / returned) if returned else None},
        "perDay": per_day(AiLog.objects.all(), "created_at", timezone.localdate() - timedelta(days=13), 14),
        "logs": [{"when": l.created_at, "user": l.user.username if l.user else "deleted", "items": l.items, "model": l.model,
                  "ok": l.ok, "error": l.error, "latency": l.latency_ms, "returned": l.returned,
                  "exact": l.shown_exact, "close": l.shown_close} for l in logs],
    })


# ---------------------------------------------------------------------------
# Feedback Management
# ---------------------------------------------------------------------------

@require_GET
@admin_only
def feedback(request):
    want = request.GET.get("status", "all")
    qs = Feedback.objects.select_related("user")
    if want != "all":
        qs = qs.filter(status=want)
    avg = Feedback.objects.aggregate(a=Avg("rating"))["a"]
    return JsonResponse({
        "avgRating": round(avg, 1) if avg else None,
        "counts": {s: Feedback.objects.filter(status=s).count() for s, _ in Feedback.STATUS},
        "feedback": [{"id": f.id, "user": f.user.username, "rating": f.rating, "category": f.get_category_display(),
                      "message": f.message, "status": f.status, "reply": f.admin_reply, "createdAt": f.created_at,
                      "repliedAt": f.replied_at} for f in qs[:300]],
    })


@require_POST
@admin_only
def reply_feedback(request):
    d = body(request)
    f = Feedback.objects.filter(id=d.get("id")).first()
    if not f:
        return err("Feedback not found.", 404)
    if d.get("status") in dict(Feedback.STATUS):
        f.status = d["status"]
    if "reply" in d:
        reply = str(d.get("reply", "")).strip()[:2000]
        if reply and reply != f.admin_reply:
            f.admin_reply, f.replied_at = reply, timezone.now()
    f.save()
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

@require_GET
@admin_only
def report(request):
    start, end, t0, t1 = date_range(request)
    paid = Payment.objects.filter(status="success", paid_at__gte=t0, paid_at__lt=t1)
    searches = Search.objects.filter(created_at__gte=t0, created_at__lt=t1)
    ai = AiLog.objects.filter(created_at__gte=t0, created_at__lt=t1)
    fb = Feedback.objects.filter(created_at__gte=t0, created_at__lt=t1)
    days = (end - start).days + 1
    revenue_days = dict(paid.annotate(d=TruncDate("paid_at")).values_list("d").annotate(s=Sum("amount")).values_list("d", "s"))
    return JsonResponse({
        "from": start, "to": end,
        "summary": {
            "newUsers": User.objects.filter(date_joined__gte=t0, date_joined__lt=t1).count(),
            "revenue": paid.aggregate(s=Sum("amount"))["s"] or 0, "payments": paid.count(),
            "failedPayments": Payment.objects.filter(status="failed", created_at__gte=t0, created_at__lt=t1).count(),
            "searches": searches.count(), "aiCalls": ai.count(), "aiErrors": ai.filter(ok=False).count(),
            "feedback": fb.count(), "avgRating": round(fb.aggregate(a=Avg("rating"))["a"] or 0, 1) or None,
        },
        "revenueByDay": [{"day": (start + timedelta(days=i)).isoformat(), "amount": revenue_days.get(start + timedelta(days=i), 0)}
                         for i in range(min(days, 92))],
    })


EXPORTS = {
    "users": ["Username", "Name", "Status", "Joined", "Last login", "Trial ends", "Plan ends", "Searches", "Paid (Rs)"],
    "payments": ["Date", "Username", "Order", "Method", "Amount (Rs)", "Status"],
    "searches": ["Date", "Username", "Items", "Dishes found"],
    "ai": ["Date", "Username", "Items", "Model", "OK", "Error", "Time (ms)", "Dishes from AI", "Shown: only yours", "Shown: add 1-2"],
    "feedback": ["Date", "Username", "Rating", "Type", "Message", "Status", "Reply"],
}


@require_GET
@admin_only
def export(request, kind):
    if kind not in EXPORTS:
        return err("Unknown report.", 404)
    start, end, t0, t1 = date_range(request)
    fmt = lambda d: timezone.localtime(d).strftime("%Y-%m-%d %H:%M") if d else ""
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="adukala-{kind}-{start}-to-{end}.csv"'
    resp.write("\ufeff")   # so Excel reads Malayalam and ₹ correctly
    w = csv.writer(resp)
    w.writerow(EXPORTS[kind])
    if kind == "users":
        for u in user_rows(users_qs().filter(date_joined__gte=t0, date_joined__lt=t1)):
            w.writerow([u["username"], u["name"], u["status"], fmt(u["created_at"]), fmt(u["last_login_at"]),
                        fmt(u["trial_ends_at"]), fmt(u["plan_ends_at"]), u["search_count"], u["paid_total"]])
    elif kind == "payments":
        for p in Payment.objects.exclude(status="created").filter(created_at__gte=t0, created_at__lt=t1).select_related("user"):
            w.writerow([fmt(p.paid_at or p.created_at), p.user.username, p.order_id, p.method, p.amount, p.get_status_display()])
    elif kind == "searches":
        for s in Search.objects.filter(created_at__gte=t0, created_at__lt=t1).select_related("user"):
            items = ", ".join(engine.INGREDIENTS.get(k, {}).get("mg", k) for k in s.items.split(",") if k)
            w.writerow([fmt(s.created_at), s.user.username if s.user else "", items, s.results])
    elif kind == "ai":
        for l in AiLog.objects.filter(created_at__gte=t0, created_at__lt=t1).select_related("user"):
            w.writerow([fmt(l.created_at), l.user.username if l.user else "", l.items, l.model, "yes" if l.ok else "no",
                        l.error, l.latency_ms, l.returned, l.shown_exact, l.shown_close])
    elif kind == "feedback":
        for f in Feedback.objects.filter(created_at__gte=t0, created_at__lt=t1).select_related("user"):
            w.writerow([fmt(f.created_at), f.user.username, f.rating, f.get_category_display(), f.message, f.get_status_display(), f.admin_reply])
    return resp
