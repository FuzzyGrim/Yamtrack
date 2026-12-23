from django.conf import settings
from django.urls import re_path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
)

from . import views

urlpatterns = [
    re_path(r"^calendar/?$", views.CalendarView.as_view(), name="api_calendar"),
    re_path(
        r"^calendar/update/?$",
        views.CalendarUpdateView.as_view(),
        name="api_update_calendar",
    ),
    re_path(
        r"^changes_history/(?P<media_type>[^/]+)/(?P<history_id>[^/]+)/?$",
        views.MediaTypeChangesHistoryDetailView.as_view(),
        name="api_media_changes_history_detail",
    ),
    re_path(r"^franchises/?$", views.FranchisesView.as_view(), name="api_franchises"),
    re_path(
        r"^franchises/(?P<franchise_id>\d+)/?$",
        views.FranchiseDetailView.as_view(),
        name="api_franchise_detail",
    ),
    re_path(r"^health/?$", views.HealthView.as_view(), name="api_health"),
    re_path(r"^info/?$", views.InfoView.as_view(), name="api_info"),
    re_path(
        r"^library/availability/?$",
        views.AvailabilityView.as_view(),
        name="api_library_availability",
    ),
    re_path(
        r"^library/entitlements/?$",
        views.EntitlementsView.as_view(),
        name="api_library_entitlements",
    ),
    re_path(
        r"^library/possessions/?$",
        views.PossessionsView.as_view(),
        name="api_library_possessions",
    ),
    re_path(r"^listens/?$", views.ListensListView.as_view(), name="api_listens"),
    re_path(r"^lists/?$", views.ListsView.as_view(), name="api_lists"),
    re_path(
        r"^lists/(?P<list_id>\d+)/?$",
        views.ListDetailView.as_view(),
        name="api_list_detail",
    ),
    re_path(
        r"^lists/(?P<list_id>\d+)/items/?$",
        views.ListItemsView.as_view(),
        name="api_list_items",
    ),
    re_path(
        r"^lists/(?P<list_id>\d+)/items/(?P<list_item_id>\d+)/?$",
        views.ListItemView.as_view(),
        name="api_list_item_detail",
    ),
    re_path(r"^media/?$", views.MediaListView.as_view(), name="api_media_list"),
    re_path(
        r"^media/(?P<media_type>[^/]+)/?$",
        views.MediaTypeListView.as_view(),
        name="api_media_type_list",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/?$",
        views.MediaDetailView.as_view(),
        name="api_media_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/changes_history/?$",
        views.MediaChangesHistoryView.as_view(),
        name="api_media_changes_history",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/history/?$",
        views.MediaConsumptionHistoryView.as_view(),
        name="api_media_consumption_history",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/history/(?P<consumption_id>\d+)/?$",
        views.MediaConsumptionEntryDetailView.as_view(),
        name="api_media_consumption_entry_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/lists/?$",
        views.MediaListsView.as_view(),
        name="api_media_lists",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/lists/(?P<list_id>\d+)/?$",
        views.MediaListDetailView.as_view(),
        name="api_media_list_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/recommendations/?$",
        views.MediaRecommendationsView.as_view(),
        name="api_media_recommendations",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/seasons/?$",
        views.MediaSeasonsView.as_view(),
        name="api_media_seasons",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/sync/?$",
        views.MediaSyncView.as_view(),
        name="api_media_sync",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/?$",
        views.MediaSeasonDetailView.as_view(),
        name="api_media_season_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/changes_history/?$",
        views.MediaSeasonChangesHistoryView.as_view(),
        name="api_media_season_changes_history",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/episodes/?$",
        views.MediaSeasonEpisodesView.as_view(),
        name="api_media_season_episodes",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/history/?$",
        views.MediaSeasonConsumptionHistoryView.as_view(),
        name="api_media_season_consumption_history",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/history/(?P<consumption_id>\d+)/?$",
        views.MediaSeasonConsumptionEntryDetailView.as_view(),
        name="api_media_season_consumption_entry_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/lists/?$",
        views.MediaSeasonListsView.as_view(),
        name="api_media_season_lists",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/lists/(?P<list_id>\d+)/?$",
        views.MediaSeasonListDetailView.as_view(),
        name="api_media_season_list_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/sync/?$",
        views.MediaSeasonSyncView.as_view(),
        name="api_media_season_sync",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/?$",
        views.MediaEpisodeDetailView.as_view(),
        name="api_media_episode_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/changes_history/?$",
        views.MediaEpisodeChangesHistoryView.as_view(),
        name="api_media_episode_changes_history",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/history/?$",
        views.MediaEpisodeConsumptionHistoryView.as_view(),
        name="api_media_episode_consumption_history",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/history/(?P<consumption_id>\d+)/?$",
        views.MediaEpisodeConsumptionEntryDetailView.as_view(),
        name="api_media_episode_consumption_entry_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/lists/?$",
        views.MediaEpisodeListsView.as_view(),
        name="api_media_episode_lists",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/lists/(?P<list_id>\d+)/?$",
        views.MediaEpisodeListDetailView.as_view(),
        name="api_media_episode_list_detail",
    ),
    re_path(
        r"^media/(?P<media_type>[^/]+)/(?P<source>[^/]+)/(?P<media_id>[^/]+)/(?P<season_number>\d+)/(?P<episode_number>\d+)/sync/?$",
        views.MediaEpisodeSyncView.as_view(),
        name="api_media_episode_sync",
    ),
    re_path(r"^music/stats/?$", views.MusicStatsView.as_view(), name="api_music_stats"),
    re_path(
        r"^music/top/(?P<kind>[^/]+)/?$",
        views.MusicTopView.as_view(),
        name="api_music_top",
    ),
    re_path(
        r"^search/(?P<media_type>[^/]+)/?$",
        views.SearchProviderView.as_view(),
        name="api_search_provider",
    ),
    re_path(r"^statistics/?$", views.StatisticsView.as_view(), name="api_statistics"),
    re_path(r"^catch-up/?$", views.CatchUpView.as_view(), name="api_catch_up"),
    re_path(r"^diary/?$", views.DiaryView.as_view(), name="api_diary"),
    re_path(
        r"^exports/(?P<name>[a-z-]+)/?$", views.ExportView.as_view(), name="api_export"
    ),
    re_path(
        r"^library/possessions/(?P<possession_id>\d+)/?$",
        views.PossessionDetailView.as_view(),
        name="api_library_possession",
    ),
    re_path(r"^plugins/?$", views.PluginsView.as_view(), name="api_plugins"),
    re_path(
        r"^library/entitlements/(?P<entitlement_id>\d+)/?$",
        views.EntitlementDetailView.as_view(),
        name="api_library_entitlement",
    ),
    re_path(
        r"^listens/(?P<listen_id>\d+)/?$",
        views.ListenDetailView.as_view(),
        name="api_listen_detail",
    ),
    re_path(
        r"^music/(?P<kind>artists|albums|tracks)/(?P<item_id>\d+)/?$",
        views.MusicDetailView.as_view(),
        name="api_music_detail",
    ),
    re_path(
        r"^music/tracks/(?P<track_id>\d+)/lyrics/?$",
        views.LyricsView.as_view(),
        name="api_music_lyrics",
    ),
    re_path(r"^music/takes/?$", views.TakesView.as_view(), name="api_music_takes"),
    re_path(
        r"^music/takes/(?P<take_id>\d+)/?$",
        views.TakeDetailView.as_view(),
        name="api_music_take",
    ),
    re_path(r"^music/notes/?$", views.NotesView.as_view(), name="api_music_notes"),
    re_path(
        r"^music/notes/(?P<note_id>\d+)/?$",
        views.NoteDetailView.as_view(),
        name="api_music_note",
    ),
    re_path(
        r"^music/journal/(?P<day>\d{4}-\d{2}-\d{2})/?$",
        views.MusicJournalView.as_view(),
        name="api_music_journal",
    ),
    re_path(
        r"^music/rewind/(?P<year>\d{4})/?$",
        views.RewindView.as_view(),
        name="api_music_rewind",
    ),
    re_path(
        r"^music/connections/?$",
        views.ConnectionsView.as_view(),
        name="api_music_connections",
    ),
    re_path(r"^now-playing/?$", views.NowPlayingView.as_view(), name="api_now_playing"),
    re_path(
        r"^works/(?P<work_id>\d+)/runs/?$",
        views.RunsView.as_view(),
        name="api_work_runs",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/modes/?$",
        views.ModesView.as_view(),
        name="api_work_modes",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/ranks/?$",
        views.RanksView.as_view(),
        name="api_work_ranks",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/trackers/?$",
        views.TrackersView.as_view(),
        name="api_work_trackers",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/art/?$",
        views.ArtView.as_view(),
        name="api_work_art",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/comments/?$",
        views.CommentsView.as_view(),
        name="api_work_comments",
    ),
    re_path(
        r"^games/(?P<item_id>\d+)/records/?$",
        views.GameRecordsView.as_view(),
        name="api_game_records",
    ),
    re_path(
        r"^games/(?P<item_id>\d+)/records/(?P<record_id>\d+)/?$",
        views.GameRecordDetailView.as_view(),
        name="api_game_record",
    ),
    re_path(r"^relations/?$", views.RelationsView.as_view(), name="api_relations"),
    re_path(
        r"^relations/(?P<relation_id>\d+)/?$",
        views.RelationDetailView.as_view(),
        name="api_relation",
    ),
    re_path(
        r"^sports/events/(?P<event_id>\d+)/attendance/?$",
        views.AttendanceView.as_view(),
        name="api_sports_attendance",
    ),
    re_path(
        r"^sports/follows/?$", views.FollowsView.as_view(), name="api_sports_follows"
    ),
    re_path(
        r"^sports/follows/(?P<follow_id>\d+)/?$",
        views.FollowDetailView.as_view(),
        name="api_sports_follow",
    ),
    re_path(r"^friends/?$", views.FriendsView.as_view(), name="api_friends"),
    re_path(
        r"^friends/(?P<friendship_id>\d+)/accept/?$",
        views.FriendAcceptView.as_view(),
        name="api_friend_accept",
    ),
    re_path(r"^plans/?$", views.PlansView.as_view(), name="api_plans"),
    re_path(
        r"^plans/(?P<plan_id>\d+)/?$",
        views.PlanDetailView.as_view(),
        name="api_plan",
    ),
    re_path(
        r"^plans/(?P<plan_id>\d+)/members/?$",
        views.PlanMembersView.as_view(),
        name="api_plan_members",
    ),
    re_path(
        r"^plans/(?P<plan_id>\d+)/items/?$",
        views.PlanItemsView.as_view(),
        name="api_plan_items",
    ),
    re_path(
        r"^plans/(?P<plan_id>\d+)/items/(?P<item_id>\d+)/(?P<action>vote|done|together)/?$",
        views.PlanItemActionView.as_view(),
        name="api_plan_item_action",
    ),
    re_path(
        r"^plans/(?P<plan_id>\d+)/rsvp/?$",
        views.PlanRsvpView.as_view(),
        name="api_plan_rsvp",
    ),
    re_path(r"^duplicates/?$", views.DuplicatesView.as_view(), name="api_duplicates"),
    re_path(r"^journal/?$", views.JournalView.as_view(), name="api_journal"),
    re_path(
        r"^users/(?P<username>[\w.@+-]+)/?$",
        views.PublicProfileView.as_view(),
        name="api_user_profile",
    ),
    re_path(
        r"^users/(?P<username>[\w.@+-]+)/(?P<section>library|shared)/?$",
        views.PublicSectionView.as_view(),
        name="api_user_section",
    ),
    re_path(
        r"^imports/(?P<source>[a-z]+)/?$",
        views.ImportView.as_view(),
        name="api_import",
    ),
    re_path(r"^backup/?$", views.BackupView.as_view(), name="api_backup"),
    re_path(r"^me/?$", views.MeView.as_view(), name="api_me"),
    re_path(r"^me/avatar/?$", views.MyAvatarView.as_view(), name="api_me_avatar"),
    re_path(r"^rip-queue/?$", views.RipQueueView.as_view(), name="api_rip_queue"),
    re_path(
        r"^sports/events/?$", views.SportsEventsView.as_view(), name="api_sports_events"
    ),
    re_path(r"^videos/?$", views.VideosView.as_view(), name="api_videos"),
    re_path(r"^wants/?$", views.WantsView.as_view(), name="api_wants"),
    re_path(
        r"^wants/(?P<work_id>\d+)/?$",
        views.WantDetailView.as_view(),
        name="api_want_detail",
    ),
    re_path(r"^works/?$", views.WorksView.as_view(), name="api_works"),
    re_path(
        r"^works/(?P<work_id>\d+)/?$",
        views.WorkDetailView.as_view(),
        name="api_work_detail",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/log/?$",
        views.WorkLogView.as_view(),
        name="api_work_log",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/rating/?$",
        views.WorkRatingView.as_view(),
        name="api_work_rating",
    ),
    re_path(
        r"^works/(?P<work_id>\d+)/relations/?$",
        views.WorkRelationsView.as_view(),
        name="api_work_relations",
    ),
]

if settings.SPECTACULAR_ENABLE_SERVE:
    urlpatterns += [
        re_path(r"^schema/?$", SpectacularAPIView.as_view(), name="api_schema"),
        re_path(
            r"^docs/?$",
            SpectacularSwaggerView.as_view(url_name="api_schema"),
            name="api_docs",
        ),
    ]
