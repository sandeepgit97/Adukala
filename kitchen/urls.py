from django.urls import path

from . import views, views_admin as A, views_user as U

urlpatterns = [
    # pages
    path("", views.home, name="home"),
    path("admin-panel/", views.admin_panel, name="admin_panel"),

    # accounts
    path("api/auth/me", views.me),
    path("api/auth/signup", views.signup),
    path("api/auth/login", views.login_view),
    path("api/auth/logout", views.logout_view),
    path("api/auth/password", views.change_password),

    # cooking
    path("api/check", views.check),
    path("api/recipes", views.recipes),
    path("api/search", views.search),
    path("api/ai", views.ai),

    # My Kitchen and expiry
    path("api/kitchen", U.kitchen),
    path("api/kitchen/add", U.kitchen_add),
    path("api/kitchen/update", U.kitchen_update),
    path("api/kitchen/delete", U.kitchen_delete),

    # favourites, history, customization
    path("api/favourites", U.favourites),
    path("api/favourites/toggle", U.favourite_toggle),
    path("api/history", U.history),
    path("api/history/view", U.history_view),
    path("api/history/cooked", U.history_cooked),
    path("api/custom/save", U.custom_save),

    # smart shopping list
    path("api/shopping", U.shopping),
    path("api/shopping/add", U.shopping_add),
    path("api/shopping/from-recipe", U.shopping_from_recipe),
    path("api/shopping/toggle", U.shopping_toggle),
    path("api/shopping/delete", U.shopping_delete),
    path("api/shopping/clear-done", U.shopping_clear_done),

    # meal planner
    path("api/plan", U.plan),
    path("api/plan/set", U.plan_set),
    path("api/plan/clear", U.plan_clear),
    path("api/plan/shopping", U.plan_shopping),

    # feedback
    path("api/feedback", U.feedback),
    path("api/feedback/add", U.feedback_add),

    # payments
    path("api/pay/checkout", views.checkout),
    path("api/pay/confirm", views.confirm),
    path("api/pay/history", views.history),

    # admin panel
    path("api/admin/login", views.admin_login),
    path("api/admin/stats", A.stats),
    path("api/admin/users", A.users),
    path("api/admin/update", A.update_user),
    path("api/admin/subscriptions", A.subscriptions),
    path("api/admin/settings", A.save_settings),
    path("api/admin/payments", A.subscriptions),
    path("api/admin/recipes", A.recipes),
    path("api/admin/recipes/save", A.save_recipe),
    path("api/admin/recipes/action", A.recipe_action),
    path("api/admin/ingredients", A.ingredients),
    path("api/admin/ingredients/save", A.save_ingredient),
    path("api/admin/ingredients/delete", A.delete_ingredient),
    path("api/admin/ai", A.ai_monitor),
    path("api/admin/feedback", A.feedback),
    path("api/admin/feedback/reply", A.reply_feedback),
    path("api/admin/report", A.report),
    path("api/admin/export/<str:kind>", A.export),
]
