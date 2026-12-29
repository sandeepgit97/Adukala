"""Registers every table in Django's built-in admin site at /django-admin/."""

from django.contrib import admin

from .models import (AiLog, Favourite, Feedback, Ingredient, KitchenItem, MealPlan, Payment, Profile, Recipe,
                     RecipeCustomization, RecipeHistory, Search, ShoppingItem, SiteSetting)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "status", "trial_ends_at", "plan_ends_at", "is_blocked", "search_count")
    list_filter = ("is_blocked",)
    search_fields = ("user__username", "user__first_name")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order_id", "user", "amount", "status", "method", "created_at", "paid_at")
    list_filter = ("status", "method")
    search_fields = ("order_id", "user__username")


@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    list_display = ("name", "ml", "region", "meal", "level", "is_active", "updated_at")
    list_filter = ("region", "level", "is_active")
    search_fields = ("name", "ml")


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = ("name", "ml", "mg", "key", "is_staple", "is_nonveg")
    list_filter = ("is_staple", "is_nonveg")
    search_fields = ("name", "ml", "mg", "aliases")


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("user", "rating", "category", "status", "created_at")
    list_filter = ("status", "category", "rating")


@admin.register(AiLog)
class AiLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "ok", "latency_ms", "returned", "shown_exact", "shown_close", "model")
    list_filter = ("ok",)


for model in (Search, KitchenItem, Favourite, RecipeHistory, RecipeCustomization, ShoppingItem, MealPlan, SiteSetting):
    admin.site.register(model)


# Django's built-in admin site follows the same rule as the admin panel:
# only the one admin account, signed in through /admin-panel/, can open it.
def _only_the_admin(request):
    from .views import is_admin_request
    return is_admin_request(request)


admin.site.has_permission = _only_the_admin
