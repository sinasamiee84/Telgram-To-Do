from django.urls import path

from rest_framework.routers import DefaultRouter

from .views import CategoryViewSet, TaskViewSet
app_name = 'tasks'

router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("tasks", TaskViewSet, basename="task")

urlpatterns = []+router.urls