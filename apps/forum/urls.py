from django.urls import path

from apps.forum.directs import (
    DirectsView,
    IntervenirView,
    LibererParoleView,
    RejoindreDirectView,
    TerminerDirectView,
    WebhookLiveKitView,
)

from apps.forum.views import (
    ListeQuestionsView,
    DetailQuestionView,
    ResoudreQuestionView,
    RepondreQuestionView,
    LikerReponseView,
    MarquerSolutionView,
    StatsForumView,
    ForumMessagesPollingView,
)

urlpatterns = [
    # Directs vidéo du forum d'un cours.
    path("forum/directs/", DirectsView.as_view(), name="forum-directs"),
    path("forum/directs/webhook/", WebhookLiveKitView.as_view(), name="forum-directs-webhook"),
    path("forum/directs/<int:pk>/rejoindre/", RejoindreDirectView.as_view(), name="forum-direct-rejoindre"),
    path("forum/directs/<int:pk>/intervenir/", IntervenirView.as_view(), name="forum-direct-intervenir"),
    path("forum/directs/<int:pk>/liberer/", LibererParoleView.as_view(), name="forum-direct-liberer"),
    path("forum/directs/<int:pk>/terminer/", TerminerDirectView.as_view(), name="forum-direct-terminer"),
    path("forum/questions/", ListeQuestionsView.as_view()),
    path("forum/questions/<int:pk>/", DetailQuestionView.as_view()),
    path("forum/questions/<int:pk>/resoudre/", ResoudreQuestionView.as_view()),
    path("forum/questions/<int:pk>/repondre/", RepondreQuestionView.as_view()),
    path("forum/reponses/<int:pk>/liker/", LikerReponseView.as_view()),
    path("forum/reponses/<int:pk>/solution/", MarquerSolutionView.as_view()),
    path("forum/stats/", StatsForumView.as_view()),
    # Sondage incrémental (repli WebSocket) — voir docs/FORUM_TEMPS_REEL.md
    path(
        "forum/<str:room>/messages/",
        ForumMessagesPollingView.as_view(),
        name="forum-messages-polling",
    ),
]
