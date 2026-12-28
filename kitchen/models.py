"""
Database tables. Django's built-in User table holds the username, the hashed
password, is_staff (admin) and the login dates. These models add the rest.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


class Profile(models.Model):
    """Subscription details for one user."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    plan_ends_at = models.DateTimeField(null=True, blank=True)
    is_blocked = models.BooleanField(default=False)
    search_count = models.PositiveIntegerField(default=0)

    def status(self):
        """blocked | active (paid) | trial | expired"""
        now = timezone.now()
        if self.is_blocked:
            return "blocked"
        if self.plan_ends_at and self.plan_ends_at > now:
            return "active"
        if self.trial_ends_at and self.trial_ends_at > now:
            return "trial"
        return "expired"

    def can_use_app(self):
        return self.user.is_staff or self.status() in ("active", "trial")

    def add_month(self):
        """A new month starts today, or after the current paid month if one is still running."""
        start = max(self.plan_ends_at or timezone.now(), timezone.now())
        self.plan_ends_at = start + timedelta(days=settings.PLAN_DAYS)
        self.save()

    def __str__(self):
        return f"{self.user.username} ({self.status()})"


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    """Every new user (sign-up page or createsuperuser) gets a profile and a free trial."""
    if created:
        days = SiteSetting.load().trial_days
        Profile.objects.create(user=instance, trial_ends_at=timezone.now() + timedelta(days=days))


class Payment(models.Model):
    STATUS = [("created", "Created"), ("success", "Paid"), ("failed", "Failed")]
    order_id = models.CharField(max_length=40, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payments")
    amount = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=STATUS, default="created")
    method = models.CharField(max_length=20, default="test")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.order_id} {self.user.username} Rs.{self.amount} {self.status}"


class Search(models.Model):
    """One row per recipe search, for the admin dashboard."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="searches", null=True)
    items = models.TextField()              # ingredient keys, comma separated
    results = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name_plural = "searches"
        ordering = ["-created_at"]


# ---------------------------------------------------------------------------
# Site settings (editable by the admin in Subscription Management)
# ---------------------------------------------------------------------------

class SiteSetting(models.Model):
    """One row only. Plan price and trial length, plus a counter that tells the
    recipe engine to reload whenever the admin changes a recipe or ingredient."""
    plan_price = models.PositiveIntegerField(default=100)
    trial_days = models.PositiveIntegerField(default=7)
    data_version = models.PositiveIntegerField(default=1)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"plan_price": settings.PLAN_PRICE, "trial_days": settings.TRIAL_DAYS})
        return obj

    @classmethod
    def bump(cls):
        cls.load()
        cls.objects.filter(pk=1).update(data_version=models.F("data_version") + 1)


# ---------------------------------------------------------------------------
# Recipe and ingredient data (Recipe Management, Ingredient Management)
# ---------------------------------------------------------------------------

class Ingredient(models.Model):
    key = models.SlugField(max_length=40, unique=True)          # e.g. green_chilli
    name = models.CharField(max_length=60)                      # English, e.g. Green chilli
    ml = models.CharField("Malayalam", max_length=60)           # പച്ചമുളക്
    mg = models.CharField("Manglish", max_length=60)            # Pacha mulaku
    aliases = models.TextField(help_text="Other names, comma separated (Malayalam, Hindi, English)")
    is_staple = models.BooleanField("Kitchen basic", default=False)
    is_nonveg = models.BooleanField("Non-veg", default=False)
    subs = models.CharField(max_length=200, blank=True, help_text="Keys that fully replace this item, comma separated")
    swaps = models.JSONField(default=list, blank=True, help_text='Swap ideas: [{"key": "onion", "note": "..."}]')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.ml})"

    def alias_list(self):
        return [a.strip() for a in self.aliases.split(",") if a.strip()]


class Recipe(models.Model):
    slug = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=100)
    ml = models.CharField("Malayalam name", max_length=100, blank=True)
    region = models.CharField(max_length=40, default="Kerala")
    meal = models.CharField(max_length=40, blank=True)
    serves = models.PositiveIntegerField(default=2)
    level = models.CharField(max_length=10, default="Easy", choices=[("Easy", "Easy"), ("Medium", "Medium"), ("Involved", "Involved")])
    prep = models.PositiveIntegerField("Prep minutes", default=10)
    cook = models.PositiveIntegerField("Cook minutes", default=15)
    serve_with = models.CharField(max_length=160, blank=True)
    tip = models.CharField(max_length=300, blank=True)
    ingredients = models.JSONField(default=list, help_text='[["Eggs", "4"], ["Coriander leaves", "a handful", "optional"]]')
    steps = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def as_engine_dict(self):
        return {"id": self.slug, "name": self.name, "ml": self.ml, "region": self.region, "meal": self.meal,
                "serves": self.serves, "level": self.level, "prep": self.prep, "cook": self.cook,
                "serveWith": self.serve_with, "tip": self.tip, "ing": self.ingredients, "steps": self.steps}


@receiver([post_save, models.signals.post_delete], sender=Recipe)
@receiver([post_save, models.signals.post_delete], sender=Ingredient)
def data_changed(sender, **kwargs):
    SiteSetting.bump()


# ---------------------------------------------------------------------------
# User features
# ---------------------------------------------------------------------------

class KitchenItem(models.Model):
    """My Kitchen: what the user has at home, with an optional expiry date."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="kitchen")
    text = models.CharField(max_length=40)                 # as typed, e.g. "500 g paneer"
    key = models.CharField(max_length=40, blank=True)       # matched ingredient key
    expires_on = models.DateField(null=True, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["expires_on", "added_at"]


class Favourite(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="favourites")
    recipe_id = models.CharField(max_length=80)             # slug, or ai-<name> for AI dishes
    name = models.CharField(max_length=100)
    snapshot = models.JSONField(null=True, blank=True)       # full recipe, only for AI dishes
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "recipe_id")
        ordering = ["-created_at"]


class RecipeHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="history")
    recipe_id = models.CharField(max_length=80)
    name = models.CharField(max_length=100)
    snapshot = models.JSONField(null=True, blank=True)
    viewed_at = models.DateTimeField(default=timezone.now)
    cooked_count = models.PositiveIntegerField(default=0)
    last_cooked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "recipe_id")
        ordering = ["-viewed_at"]
        verbose_name_plural = "recipe history"


class RecipeCustomization(models.Model):
    """The user's own version of a recipe: servings, skipped items and notes."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="customizations")
    recipe_id = models.CharField(max_length=80)
    servings = models.PositiveIntegerField(null=True, blank=True)
    skipped = models.JSONField(default=list, blank=True)    # ingredient names left out
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "recipe_id")


class ShoppingItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="shopping")
    key = models.CharField(max_length=40, blank=True)
    name = models.CharField(max_length=80)
    ml = models.CharField(max_length=80, blank=True)
    qty = models.CharField(max_length=120, blank=True)
    for_recipes = models.CharField(max_length=300, blank=True)
    done = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["done", "created_at"]


class MealPlan(models.Model):
    SLOTS = [("breakfast", "Breakfast"), ("lunch", "Lunch"), ("dinner", "Dinner")]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="meal_plan")
    date = models.DateField()
    slot = models.CharField(max_length=10, choices=SLOTS)
    recipe_id = models.CharField(max_length=80)
    name = models.CharField(max_length=100)
    snapshot = models.JSONField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "date", "slot")
        ordering = ["date", "slot"]


class Feedback(models.Model):
    CATEGORIES = [("suggestion", "Suggestion"), ("problem", "Problem"), ("recipe", "Recipe request"), ("other", "Other")]
    STATUS = [("new", "New"), ("in_progress", "In progress"), ("resolved", "Resolved")]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="feedback")
    rating = models.PositiveSmallIntegerField(default=5)
    category = models.CharField(max_length=12, choices=CATEGORIES, default="suggestion")
    message = models.TextField()
    status = models.CharField(max_length=12, choices=STATUS, default="new")
    admin_reply = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    replied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "feedback"


class AiLog(models.Model):
    """AI Monitoring: one row per AI Chef request."""
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="ai_logs")
    items = models.TextField()
    model = models.CharField(max_length=40, blank=True)
    ok = models.BooleanField(default=True)
    error = models.CharField(max_length=200, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)
    returned = models.PositiveIntegerField(default=0)       # dishes the AI sent
    shown_exact = models.PositiveIntegerField(default=0)    # passed the check as "only with what you have"
    shown_close = models.PositiveIntegerField(default=0)    # moved to "add one or two things"
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
