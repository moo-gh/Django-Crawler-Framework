import importlib
import json
from typing import Optional
from datetime import datetime
from rangefilter.filter import DateTimeRangeFilter

from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib import messages
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import ngettext
from django.template.defaultfilters import truncatechars
from django.urls import reverse
from django.http import HttpResponseRedirect
from djangoeditorwidgets.widgets import MonacoEditorWidget

from reusable.admins import ReadOnlyAdminDateFieldsMIXIN
from agency.redis_utils import (
    TRACKED_ARTICLE_FIELDS,
    clear_agency_duplicate_links,
    clear_page_pending_news,
    clear_page_redis_cache,
    get_page_redis_cache,
)
from agency.serializer import PageSerializer
from agency.models import (
    Agency,
    Page,
    Report,
    Structure,
    Log,
    DBLogEntry,
    OffTime,
    Day,
    CrawlScheduling,
)


@admin.register(Report)
class ReportAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for Report model."""

    list_per_page = 30
    search_fields = ("page__url",)
    list_display = (
        "id",
        "page_name",
        "url",
        "status",
        "agency",
        "duration",
        "fetched_links",
        "new_links",
        "image_tag",
        "started_at",
        "created_at",
    )
    readonly_fields = (
        "log",
        "page",
        "status",
        "picture",
        "new_links",
        "fetched_links",
    )
    list_filter = ["status", "page__agency", ("created_at", DateTimeRangeFilter)]

    def url(self, obj: Report) -> str:
        """Generate a clickable URL link."""
        return format_html('<a href="{url}">Link</a>', url=obj.page.url)

    def agency(self, obj: Report) -> str:
        """Get the agency name for the report."""
        return obj.page.agency.name

    def started_at(self, obj: Report) -> datetime:
        """Get the creation time of the report."""
        return obj.created_at

    def duration(self, obj: Report) -> str:
        """Calculate the duration of the report execution."""
        elapsed_seconds = round((obj.updated_at - obj.created_at).total_seconds())
        return f"{elapsed_seconds} sec"

    def image_tag(self, obj: Report) -> Optional[str]:
        """Generate a clickable image link if available."""
        if not obj.picture:
            return None
        filename = str(obj.picture.name).replace("\\", "/").rsplit("/", 1)[-1]
        static_url = settings.STATIC_URL
        if not static_url.endswith("/"):
            static_url = f"{static_url}/"
        url = f"{static_url}{filename}"
        return format_html('<a href="{url}">Link</a>', url=url)

    image_tag.short_description = "Image"


@admin.register(Agency)
class AgencyAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for Agency model."""

    ordering = ("name",)
    list_filter = ("status",)
    list_editable = ("status", "link_keep_days", "load_timeout")
    list_display = (
        "id",
        "name",
        "country",
        "website",
        "status",
        "link_keep_days",
        "load_timeout",
        "pages_count",
        "created_at",
        "updated_at",
    )


class StructureForm(forms.ModelForm):
    """Form for Structure model with custom widgets."""

    class Meta:
        model = Structure
        fields = "__all__"
        widgets = {
            "news_links_structure": MonacoEditorWidget(
                attrs={"data-wordwrap": "on", "data-language": "json"}
            ),
            "news_meta_structure": MonacoEditorWidget(
                attrs={"data-wordwrap": "on", "data-language": "json"}
            ),
            "news_links_code": MonacoEditorWidget(
                attrs={"data-wordwrap": "on", "data-language": "python"}
            ),
        }


@admin.register(Structure)
class StructureAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for Structure model."""

    list_display = ("id", "name", "created_at", "updated_at")
    form = StructureForm
    ordering = ("-updated_at",)
    search_fields = ("name",)
    fields = (
        "name",
        "news_links_structure",
        "news_meta_structure",
        "news_links_code",
        "created_at",
        "updated_at",
        "deleted_at",
    )


class PageAdminForm(forms.ModelForm):
    """Form for Page model with custom widgets."""

    class Meta:
        model = Page
        fields = "__all__"
        widgets = {
            "message_code": MonacoEditorWidget(
                attrs={"data-wordwrap": "on", "data-language": "python"}
            ),
            "url": forms.URLInput(attrs={"style": "width: 80%;"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.url:
            self.fields["url"].help_text = format_html(
                '<a href="{url}" target="_blank" style="margin-left: 0px;">Link</a>',
                url=self.instance.url,
            )


@admin.register(Page)
class PageAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for Page model."""

    form = PageAdminForm
    list_filter = ("lock", "status", "agency")
    list_editable = (
        "load_sleep",
        "links_sleep",
        "status",
        "use_proxy",
        "crawl_interval",
    )
    readonly_fields = (
        "last_crawl",
        "created_at",
        "updated_at",
        "deleted_at",
        "crawl_buttons",
        "redis_cache_preview",
    )
    list_display = (
        "get_masked_name",
        "agency",
        "page_url",
        "crawl_interval",
        "links_sleep",
        "load_sleep",
        "last_crawl",
        "get_last_crawl_count",
        "get_last_crawl_new_count",
        "status",
        "use_proxy",
        "today_crawl_count",
        "lock",
        "fetch_content",
        "take_picture",
    )
    fields = (
        "name",
        "agency",
        "url",
        "structure",
        ("crawl_interval", "load_sleep", "links_sleep", "scroll"),
        (
            "status",
            "fetch_content",
            "take_picture",
            "remove_images",
            "lock",
            "use_proxy",
        ),
        ("telegram_channel", "iv_code"),
        "message_code",
        ("filtering_tags", "off_times"),
        "message_template",
        "last_crawl",
        "crawl_buttons",
        "redis_cache_preview",
        ("created_at", "updated_at", "deleted_at"),
    )

    def get_queryset(self, request):
        """Filter queryset to only show pages from active agencies."""
        qs = super().get_queryset(request)
        return qs.filter(agency__status=True)

    def get_ordering(self, request):
        """Order pages by last crawl time."""
        return ["-last_crawl"]

    def page_url(self, obj):
        """Generate a clickable URL link."""
        return format_html('<a href="{url}">Link</a>', url=obj.url)

    @admin.display(description="NAME")
    def get_masked_name(self, instance):
        """Get the masked name of the page."""
        return instance.masked_name

    @admin.display(description="L. Crawl")
    def get_last_crawl(self, instance):
        """Get the last crawl time."""
        return instance.get_last_crawl_at

    @admin.display(description="L. Count")
    def get_last_crawl_count(self, instance):
        """Get the last crawl count if available."""
        if instance.last_crawl_count:
            return instance.last_crawl_count
        return None

    @admin.display(description="L. New Count")
    def get_last_crawl_new_count(self, instance):
        """Get the last crawl new count if available."""
        if instance.last_crawl_new_count:
            return instance.last_crawl_new_count
        return None

    @admin.display(description="Redis Cache")
    def redis_cache_preview(self, obj):
        """Show pending news and duplicate-checker entries from Redis."""
        if not obj.pk:
            return "-"

        try:
            cache = get_page_redis_cache(obj.id, obj.agency.website)
        except Exception as error:
            return format_html(
                '<p style="color: #ba2121;">Could not read Redis: {}</p>',
                escape(str(error)),
            )

        pending_news = cache["pending_news"]
        duplicate = cache["duplicate_checker"]
        duplicate_error = duplicate.get("error")

        html_parts = [
            "<div style='max-width: 100%; overflow-x: auto;'>",
            "<h4>Pending news (Redis db0) — waiting for Telegram</h4>",
            f"<p><strong>{len(pending_news)}</strong> article(s) for this page "
            f"(page_id={obj.id}).</p>",
        ]

        if pending_news:
            html_parts.append(
                "<table style='width:100%; border-collapse: collapse; font-size: 12px;'>"
                "<thead><tr>"
                "<th style='border:1px solid #ccc; padding:4px;'>Link</th>"
                "<th style='border:1px solid #ccc; padding:4px;'>Title</th>"
                "<th style='border:1px solid #ccc; padding:4px;'>info3</th>"
                "<th style='border:1px solid #ccc; padding:4px;'>info4</th>"
                "<th style='border:1px solid #ccc; padding:4px;'>built</th>"
                "<th style='border:1px solid #ccc; padding:4px;'>room</th>"
                "</tr></thead><tbody>"
            )
            for article in pending_news:
                link = truncatechars(article.get("link", ""), 40)
                html_parts.append(
                    "<tr>"
                    f"<td style='border:1px solid #ccc; padding:4px;'>{escape(link)}</td>"
                    f"<td style='border:1px solid #ccc; padding:4px;'>{escape(str(article.get('title', '')))}</td>"
                    f"<td style='border:1px solid #ccc; padding:4px;'>{escape(str(article.get('info3', '')))}</td>"
                    f"<td style='border:1px solid #ccc; padding:4px;'>{escape(str(article.get('info4', '')))}</td>"
                    f"<td style='border:1px solid #ccc; padding:4px;'>{escape(str(article.get('built', '')))}</td>"
                    f"<td style='border:1px solid #ccc; padding:4px;'>{escape(str(article.get('room', '')))}</td>"
                    "</tr>"
                )
            html_parts.append("</tbody></table>")

            raw_preview = []
            for article in pending_news[:5]:
                preview_item = {
                    field: article.get(field, "")
                    for field in TRACKED_ARTICLE_FIELDS
                    if field in article
                }
                preview_item["link"] = article.get("link", "")
                raw_preview.append(preview_item)
            html_parts.append(
                "<details style='margin-top: 10px;'><summary>Raw JSON preview (max 5)</summary>"
                f"<pre style='white-space: pre-wrap; font-size: 11px;'>{escape(json.dumps(raw_preview, ensure_ascii=False, indent=2))}</pre>"
                "</details>"
            )
        else:
            html_parts.append(
                "<p style='color: #666;'>No pending articles. "
                "Either already sent to Telegram or not crawled yet.</p>"
            )

        html_parts.append("<h4 style='margin-top: 16px;'>Duplicate checker (Redis db1)</h4>")
        if duplicate_error:
            html_parts.append(
                f"<p style='color: #ba2121;'>{escape(duplicate_error)}</p>"
            )
        else:
            html_parts.append(
                f"<p><strong>{duplicate['total']}</strong> link(s) marked as seen "
                f"for agency domain <code>{escape(obj.agency.website)}</code>. "
                "Normal crawl skips these; use <em>Crawl Page (Repetitive)</em> to re-fetch.</p>"
            )
            if duplicate["links"]:
                html_parts.append("<ul style='font-size: 12px; margin: 0; padding-left: 18px;'>")
                for item in duplicate["links"]:
                    ttl = item["ttl_seconds"]
                    ttl_label = f"{ttl}s" if ttl and ttl > 0 else "no expiry"
                    html_parts.append(
                        f"<li>{escape(truncatechars(item['link'], 80))} "
                        f"<span style='color:#666;'>(TTL: {ttl_label})</span></li>"
                    )
                if duplicate["total"] > len(duplicate["links"]):
                    html_parts.append(
                        f"<li style='color:#666;'>… and {duplicate['total'] - len(duplicate['links'])} more</li>"
                    )
                html_parts.append("</ul>")

        html_parts.append(
            "<div style='display: flex; gap: 10px; margin-top: 16px; flex-wrap: wrap;'>"
            "<a href='?action=clear_pending_cache' class='button' "
            "style='padding: 8px 12px; background-color: #ba2121; color: white; "
            "text-decoration: none; border-radius: 4px;'>"
            "Clear pending news</a>"
            "<a href='?action=clear_duplicate_cache' class='button' "
            "style='padding: 8px 12px; background-color: #ba2121; color: white; "
            "text-decoration: none; border-radius: 4px;'>"
            "Clear duplicate checker</a>"
            "<a href='?action=clear_all_cache' class='button' "
            "style='padding: 8px 12px; background-color: #8b0000; color: white; "
            "text-decoration: none; border-radius: 4px; font-weight: bold;'>"
            "Clear all cache</a>"
            "</div>"
            "<p style='color: #666; font-size: 11px; margin-top: 8px;'>"
            "<strong>Clear pending news</strong>: removes unsent articles for this page (db0). "
            "<strong>Clear duplicate checker</strong>: removes seen-link memory for this agency "
            f"domain ({escape(obj.agency.website)}) so the next crawl re-fetches listings (db1). "
            "<strong>Clear all cache</strong>: does both."
            "</p>"
        )

        html_parts.append("</div>")
        return mark_safe("".join(html_parts))

    @admin.display(description="Crawl Actions")
    def crawl_buttons(self, obj):
        """Display action buttons for crawling."""
        if obj.pk:  # Only show buttons if object exists
            return format_html(
                """
                <div style="display: flex; gap: 10px; margin: 10px 0;">
                    <a href="?action=crawl" class="button" style="padding: 10px 15px; background-color: #417690; color: white; text-decoration: none; border-radius: 4px;">
                        Crawl Page
                    </a>
                    <a href="?action=crawl_repetitive" class="button" style="padding: 10px 15px; background-color: #417690; color: white; text-decoration: none; border-radius: 4px;">
                        Crawl Page (Repetitive)
                    </a>
                </div>
                """
            )
        return "-"

    def change_view(self, request, object_id, form_url="", extra_context=None):
        """Override change view to handle custom actions."""
        action = request.GET.get("action")
        obj = self.get_object(request, object_id)

        if obj and action in [
            "crawl",
            "crawl_repetitive",
            "clear_pending_cache",
            "clear_duplicate_cache",
            "clear_all_cache",
        ]:
            if action == "crawl":
                tasks_module = importlib.import_module("agency.tasks")
                tasks_module.page_crawl.delay(PageSerializer(obj).data)
                self.message_user(
                    request,
                    f"Page '{obj.masked_name}' is in queue to crawl.",
                    messages.SUCCESS,
                )
            elif action == "crawl_repetitive":
                tasks_module = importlib.import_module("agency.tasks")
                tasks_module.page_crawl_repetitive.delay(PageSerializer(obj).data)
                self.message_user(
                    request,
                    f"Page '{obj.masked_name}' is in queue to crawl. (repetitive)",
                    messages.SUCCESS,
                )
            elif action == "clear_pending_cache":
                try:
                    deleted, _links = clear_page_pending_news(obj.id)
                    self.message_user(
                        request,
                        f"Cleared {deleted} pending article(s) from Redis for page '{obj.masked_name}'.",
                        messages.SUCCESS,
                    )
                except Exception as error:
                    self.message_user(
                        request,
                        f"Failed to clear pending cache: {error}",
                        messages.ERROR,
                    )
            elif action == "clear_duplicate_cache":
                try:
                    deleted = clear_agency_duplicate_links(obj.agency.website)
                    self.message_user(
                        request,
                        f"Cleared {deleted} duplicate link(s) from Redis for agency domain '{obj.agency.website}'.",
                        messages.SUCCESS,
                    )
                except Exception as error:
                    self.message_user(
                        request,
                        f"Failed to clear duplicate cache: {error}",
                        messages.ERROR,
                    )
            elif action == "clear_all_cache":
                try:
                    result = clear_page_redis_cache(
                        obj.id,
                        obj.agency.website,
                        clear_pending=True,
                        clear_duplicates=True,
                        clear_agency_duplicates=True,
                    )
                    self.message_user(
                        request,
                        (
                            f"Cleared Redis cache for page '{obj.masked_name}': "
                            f"{result['pending_deleted']} pending article(s), "
                            f"{result['agency_duplicate_deleted']} duplicate link(s)."
                        ),
                        messages.SUCCESS,
                    )
                except Exception as error:
                    self.message_user(
                        request,
                        f"Failed to clear cache: {error}",
                        messages.ERROR,
                    )

            return HttpResponseRedirect(
                reverse(
                    "admin:agency_page_change",
                    args=[object_id],
                )
            )

        return super().change_view(request, object_id, form_url, extra_context)

    # actions
    def crawl_action(self, request, queryset):
        """Action to queue selected pages for crawling."""
        tasks_module = importlib.import_module("agency.tasks")

        for page in queryset:
            tasks_module.page_crawl.delay(PageSerializer(page).data)

        self.message_user(
            request,
            ngettext(
                "%d page is in queue to crawl.",
                "%d pages are in queue to crawl.",
                len(queryset),
            )
            % len(queryset),
            messages.SUCCESS,
        )

    crawl_action.short_description = "Crawl page"

    def crawl_and_ignore_repetitive_action(self, request, queryset):
        """Action to queue selected pages for crawling with repetitive links."""
        tasks_module = importlib.import_module("agency.tasks")

        for page in queryset:
            tasks_module.page_crawl_repetitive.delay(PageSerializer(page).data)

        self.message_user(
            request,
            ngettext(
                "%d page is in queue to crawl. (repetitive)",
                "%d pages are in queue to crawl. (repetitive)",
                len(queryset),
            )
            % len(queryset),
            messages.SUCCESS,
        )

    crawl_and_ignore_repetitive_action.short_description = "Crawl page with repetitive"
    actions = (crawl_action, crawl_and_ignore_repetitive_action)


@admin.register(Log)
class LogAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for Log model."""

    list_display = (
        "pk",
        "base",
        "phase",
        "error",
        "agency",
        "source",
        "created_at",
        "short_description",
    )
    list_filter = ("phase", "page__agency")
    readonly_fields = ("created_at", "updated_at", "deleted_at")

    def source(self, obj):
        """Generate a clickable source link if available."""
        if obj.page is not None:
            return format_html('<a href="{url}">Link</a>', url=obj.page.url)
        return None

    def created_at(self, obj):
        """Format the creation time."""
        return obj.created_at.strftime("%h. %d %H:%M %p")

    def base(self, obj):
        """Generate a clickable URL link if available."""
        if obj.url is not None:
            return format_html('<a href="{url}">Link</a>', url=obj.url)
        return None

    def agency(self, obj):
        """Get the agency name if available."""
        if obj.page is not None:
            return obj.page.agency.name
        return None

    def short_description(self, obj):
        """Get a truncated description."""
        return truncatechars(obj.description, 50)

    def has_change_permission(self, _request, _obj=None):
        """Disable editing logs."""
        return False


@admin.register(DBLogEntry)
class DBLogEntryAdmin(admin.ModelAdmin):
    """Admin interface for DBLogEntry model."""

    list_filter = ("level",)
    readonly_fields = ("level", "message", "time")
    list_display = ("pk", "level", "short_message", "time")

    def delete_all_logs(self, _request, _queryset):
        """Action to delete all log entries."""
        DBLogEntry.objects.all().delete()

    actions = (delete_all_logs,)


@admin.register(OffTime)
class OffTimeAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for OffTime model."""

    list_display = (
        "id",
        "day_of_week",
        "start_time",
        "end_time",
        "get_page_names",
        "updated_at",
    )
    list_editable = ("start_time", "end_time")

    def get_page_names(self, obj):
        """Return the names of pages related to this OffTime, separated by comma."""
        page_names = [page.masked_name for page in obj.pages.all()]
        return ", ".join(page_names) if page_names else "-"

    get_page_names.short_description = "Pages"


@admin.register(Day)
class DayAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for Day model."""

    list_display = ("id", "name", "abbreviation", "created_at")


@admin.register(CrawlScheduling)
class CrawlSchedulingAdmin(ReadOnlyAdminDateFieldsMIXIN):
    """Admin interface for CrawlScheduling model."""

    list_display = ("id", "page", "start_times", "days", "created_at")
    search_fields = ("page__name", "page__url")
