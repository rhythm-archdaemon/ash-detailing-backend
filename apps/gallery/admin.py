from django.contrib import admin

from .models import MediaGroup, MediaItem

admin.site.register(MediaGroup)
admin.site.register(MediaItem)