from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/booking/", include("apps.bookings.urls")),
    path("api/catalogue/", include("apps.catalogue.urls")),
    path("api/staff/", include("apps.staff.urls")),
    path("api/accounts/", include("apps.users.urls")),
    path("api/membership/", include("apps.memberships.urls")),
    path("api/gallery/", include("apps.gallery.urls")),
    path("api/tools/", include("apps.tools.urls")),
    path("api/diy/", include("apps.diy.urls")),
]

if settings.ENABLE_API_DOCS:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/schema/swagger-ui/", SpectacularSwaggerView.as_view(url_name="schema")),
        path("api/schema/redoc/", SpectacularRedocView.as_view(url_name="schema")),
    ]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
