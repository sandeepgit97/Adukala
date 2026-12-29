"""
Pages and JSON API for Adukala AI.

Pages:   /            the app         /admin-panel/   the admin panel
API:     /api/auth/...   /api/check   /api/recipes   /api/search   /api/ai
         /api/pay/...    /api/admin/...
"""

import json
import re
import secrets
import time
from collections import Counter
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import constant_time_compare
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from . import engine, gemini
from .models import AiLog, KitchenItem, Payment, Profile, Search, SiteSetting

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@ensure_csrf_cookie
def home(request):
    plan = SiteSetting.load()
    return render(request, "index.html", {"trial_days": plan.trial_days, "price": plan.plan_price})


@ensure_csrf_cookie
def admin_panel(request):
    return render(request, "admin_panel.html")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def body(request):
    try:
        data = json.loads(request.body or b"{}")
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


def err(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


def user_json(user):
    p = user.profile
    plan = SiteSetting.load()
    status = p.status()
    end = p.plan_ends_at if status == "active" else p.trial_ends_at if status == "trial" else None
    days_left = max(0, -(-(end - timezone.now()).total_seconds() // 86400)) if end else 0
    return {
        "id": user.id, "username": user.username, "name": user.first_name or user.username,
        "isAdmin": is_admin_user(user), "status": status,
        "trialEndsAt": p.trial_ends_at, "planEndsAt": p.plan_ends_at, "daysLeft": int(days_left),
        "price": plan.plan_price, "trialDays": plan.trial_days,
    }


def api_user(paid=False, admin=False):
    """Decorator for API views: checks login, blocked accounts, admin rights and the subscription."""
    def wrap(view):
        @wraps(view)
        def inner(request, *args, **kwargs):
            engine.ensure_fresh()
            user = request.user
            if not user.is_authenticated:
                return err("Please log in.", 401)
            p = user.profile
            if p.is_blocked:
                return err("This account is blocked. Contact the admin.", 403)
            if admin and not is_admin_request(request):
                return err("Admins only.", 403)
            if paid and not p.can_use_app():
                return err("Your free trial has ended. Subscribe to keep cooking.", 402, code="subscribe")
            return view(request, *args, **kwargs)
        return inner
    return wrap


RESERVED_USERNAMES = {"admin", "administrator", "root", "superuser", "staff", "support"}


def is_admin_user(user):
    """The single admin account: the configured username, marked as staff."""
    return bool(user.is_authenticated and user.is_staff and user.username == settings.ADMIN_USERNAME)


def is_admin_request(request):
    """Admin rights need the admin account AND a session that came through the admin login page."""
    return is_admin_user(request.user) and request.session.get("admin_ok") is True


def expiring_keys(user, days=3):
    """{ingredient key: days left} for My Kitchen items that expire within a few days."""
    today = timezone.localdate()
    out = {}
    for k in user.kitchen.filter(expires_on__isnull=False, expires_on__lte=today + timedelta(days=days)).exclude(key=""):
        out[k.key] = (k.expires_on - today).days
    return out


def clean_items(items):
    if not isinstance(items, list):
        return []
    out = [re.sub(r"[\r\n<>{}]", " ", str(s)).strip()[:40] for s in items]
    return [s for s in out if s][:20]


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------

@require_GET
def me(request):
    if not request.user.is_authenticated:
        return err("Not logged in.", 401)
    return JsonResponse({"user": user_json(request.user)})


@require_POST
def signup(request):
    data = body(request)
    username = str(data.get("username", "")).strip().lower()
    name = str(data.get("name", "")).strip()[:60]
    password = str(data.get("password", ""))
    if not USERNAME_RE.match(username):
        return err("Username: 3 to 20 letters, numbers or _ only.", 400)
    if username == settings.ADMIN_USERNAME or username in RESERVED_USERNAMES:
        return err("That username is taken. Try another.", 409)
    if len(password) < 6:
        return err("Password must be at least 6 characters.", 400)
    if User.objects.filter(username=username).exists():
        return err("That username is taken. Try another.", 409)
    user = User.objects.create_user(username=username, password=password, first_name=name)
    login(request, user)
    return JsonResponse({"user": user_json(user)})


@require_POST
def login_view(request):
    data = body(request)
    username = str(data.get("username", "")).strip().lower()
    if username == settings.ADMIN_USERNAME:
        return err("Wrong username or password.", 401)   # the admin signs in only at /admin-panel/
    user = authenticate(request, username=username, password=str(data.get("password", "")))
    if user is None or user.is_staff:
        return err("Wrong username or password.", 401)
    if user.profile.is_blocked:
        return err("This account is blocked. Contact the admin.", 403)
    login(request, user)
    return JsonResponse({"user": user_json(user)})


def _login_attempts_key(request):
    ip = (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR") or "?").split(",")[0].strip()
    return "admin-login-fails:" + ip


@require_POST
def admin_login(request):
    """The only way into the admin panel. Checks the username and password set in the environment."""
    key = _login_attempts_key(request)
    fails = cache.get(key, 0)
    if fails >= 5:
        return err("Too many wrong tries. Wait 15 minutes and try again.", 429)
    data = body(request)
    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))
    ok = bool(settings.ADMIN_PASSWORD) and constant_time_compare(username, settings.ADMIN_USERNAME) \
        and constant_time_compare(password, settings.ADMIN_PASSWORD)
    if not ok:
        cache.set(key, fails + 1, 15 * 60)
        time.sleep(0.5)
        if not settings.ADMIN_PASSWORD:
            return err("Admin login isn't set up yet. Add ADMIN_PASSWORD in the settings.", 503)
        return err("Wrong admin username or password.", 401)
    cache.delete(key)
    user, _ = User.objects.get_or_create(username=settings.ADMIN_USERNAME, defaults={"first_name": "Admin"})
    user.set_unusable_password()          # this account can't use the normal login at all
    user.is_staff = user.is_superuser = user.is_active = True
    user.save()
    if user.profile.is_blocked:
        user.profile.is_blocked = False
        user.profile.save(update_fields=["is_blocked"])
    # Only one admin: nobody else keeps admin rights
    User.objects.filter(is_staff=True).exclude(pk=user.pk).update(is_staff=False, is_superuser=False)
    login(request, user)
    request.session["admin_ok"] = True
    return JsonResponse({"user": user_json(user)})


@require_POST
def logout_view(request):
    logout(request)
    return JsonResponse({"ok": True})


@require_POST
@api_user()
def change_password(request):
    data = body(request)
    user = request.user
    if not user.check_password(str(data.get("current", ""))):
        return err("Current password is wrong.", 400)
    new = str(data.get("next", ""))
    if len(new) < 6:
        return err("New password must be at least 6 characters.", 400)
    user.set_password(new)
    user.save()
    update_session_auth_hash(request, user)   # stay logged in
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Kitchen check and recipes
# ---------------------------------------------------------------------------

@require_POST
@api_user()
def check(request):
    """Checks the typed items as the user adds them (spelling, not food, foreign, ...)."""
    checked = engine.check_items(clean_items(body(request).get("items")))
    return JsonResponse({"checked": checked, "warnings": engine.list_warnings(checked)})


@require_GET
@api_user(paid=True)
def recipes(request):
    return JsonResponse({"recipes": engine.ALL_RECIPES, "ai": gemini.enabled()})


@require_POST
@api_user(paid=True)
def search(request):
    data = body(request)
    checked = engine.check_items(clean_items(data.get("items")))
    pantry = data.get("pantry") is not False
    if not any(c["status"] in ("ok", "staple", "unknown", "typo") for c in checked):
        return err("None of these can be used. Check the notes.", 400)
    usable = [c for c in checked if c["status"] in ("ok", "staple")]
    result = engine.recommend(usable, pantry, expiring=expiring_keys(request.user))
    Search.objects.create(user=request.user, items=",".join(c["key"] for c in usable),
                          results=len(result["exact"]) + len(result["close"]))
    Profile.objects.filter(user=request.user).update(search_count=F("search_count") + 1)
    return JsonResponse({"checked": checked, "warnings": engine.list_warnings(checked), **result, "ai": gemini.enabled()})


@require_POST
@api_user(paid=True)
def ai(request):
    if not gemini.enabled():
        return JsonResponse({"off": True})
    data = body(request)
    checked = engine.check_items(clean_items(data.get("items")))
    pantry = data.get("pantry") is not False
    for_ai = [c["raw"] for c in checked if c["status"] in ("ok", "staple", "unknown", "typo")]
    if not for_ai:
        return err("Nothing to send.", 400)
    started = time.monotonic()
    log = AiLog(user=request.user, items=", ".join(for_ai)[:1000])
    try:
        answer = gemini.ask_chef(for_ai, pantry)
    except gemini.ChefError as e:
        log.ok, log.error = False, str(e)[:200]
        log.latency_ms = int((time.monotonic() - started) * 1000)
        log.save()
        return err(str(e), e.status)
    result = engine.verify_ai(answer, checked, pantry)
    log.model = answer.get("model", "")
    log.latency_ms = int((time.monotonic() - started) * 1000)
    log.returned = len(answer["only_these"]) + len(answer["add_a_few"])
    log.shown_exact, log.shown_close = len(result["exact"]), len(result["close"])
    log.save()
    return JsonResponse({"aiItems": answer["items"], **result})


# ---------------------------------------------------------------------------
# Payments (DUMMY / test mode)
# To take real money later, replace checkout() and confirm() with Razorpay
# order creation and signature verification. Everything else stays.
# ---------------------------------------------------------------------------

@require_POST
@api_user()
def checkout(request):
    order_id = "ADK" + timezone.now().strftime("%y%m%d%H%M%S") + secrets.token_hex(3).upper()
    price = SiteSetting.load().plan_price
    Payment.objects.create(order_id=order_id, user=request.user, amount=price)
    return JsonResponse({"orderId": order_id, "amount": price, "days": settings.PLAN_DAYS, "testMode": True})


@require_POST
@api_user()
def confirm(request):
    data = body(request)
    outcome = "failed" if data.get("outcome") == "failed" else "success"
    method = f"test-{data['method']}" if data.get("method") in ("upi", "card") else "test"
    with transaction.atomic():
        order = Payment.objects.select_for_update().filter(order_id=str(data.get("orderId", "")), user=request.user).first()
        if not order:
            return err("Order not found.", 404)
        if order.status != "created":
            return err("This order is already closed.", 409)
        order.method = method
        if outcome == "failed":
            order.status = "failed"
            order.save()
            return JsonResponse({"ok": False, "message": "Payment failed. No money was taken. Try again."})
        order.status, order.paid_at = "success", timezone.now()
        order.save()
        request.user.profile.add_month()
    return JsonResponse({"ok": True, "user": user_json(request.user)})


@require_GET
@api_user()
def history(request):
    rows = request.user.payments.exclude(status="created")[:24]
    return JsonResponse({"payments": [{"order_id": p.order_id, "amount": p.amount, "status": p.status, "method": p.method,
                                       "created_at": p.created_at, "paid_at": p.paid_at} for p in rows]})
