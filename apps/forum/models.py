from django.db import models
from django.contrib.auth.models import User


# ─────────────────────────────────────────────────────────────────
# QUESTION FORUM
# Peut être liée à une leçon, un exercice ou un devoir
# ─────────────────────────────────────────────────────────────────


class QuestionForum(models.Model):
    SOURCE_CHOICES = [
        ("lecon", "Leçon"),
        ("exercice", "Exercice"),
        ("devoir", "Devoir"),
        ("libre", "Question libre"),
    ]

    auteur = models.ForeignKey(User, on_delete=models.CASCADE, related_name="questions_forum")
    contenu = models.TextField(
        null=True,
        blank=True,
    )
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="libre")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    # Liens optionnels
    lecon_id = models.IntegerField(null=True, blank=True)
    lecon_titre = models.CharField(max_length=255, blank=True)
    cours_id = models.IntegerField(null=True, blank=True)
    cours_titre = models.CharField(max_length=255, blank=True)
    exercice_id = models.IntegerField(null=True, blank=True)
    exercice_titre = models.CharField(max_length=255, blank=True)
    devoir_id = models.IntegerField(null=True, blank=True)
    devoir_titre = models.CharField(max_length=255, blank=True)

    est_resolue = models.BooleanField(default=False)
    nb_vues = models.IntegerField(default=0)

    # ⚠️ NOUVEAUX CHAMPS ⚠️
    image = models.ImageField(
        upload_to="forum/questions/images/",
        null=True,
        blank=True,
        help_text="Image jointe à la question",
    )
    audio = models.FileField(
        upload_to="forum/questions/audios/",
        null=True,
        blank=True,
        help_text="Fichier audio joint à la question",
    )

    class Meta:
        db_table = "yeki_questionforum"
        ordering = ["-cree_le"]

    def __str__(self):
        return f"[{self.source}] {self.auteur.username} — {self.contenu[:60]}"


# ─────────────────────────────────────────────────────────────────
# RÉPONSE À UNE QUESTION
# ─────────────────────────────────────────────────────────────────


class ReponseQuestion(models.Model):
    question = models.ForeignKey(QuestionForum, on_delete=models.CASCADE, related_name="reponses")
    auteur = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reponses_forum")
    contenu = models.TextField()
    cree_le = models.DateTimeField(auto_now_add=True)
    est_solution = models.BooleanField(default=False)

    class Meta:
        db_table = "yeki_reponsequestion"
        ordering = ["cree_le"]

    def __str__(self):
        return f"Réponse de {self.auteur.username} à Q{self.question.id}"


# ─────────────────────────────────────────────────────────────────
# LIKE sur une réponse
# ─────────────────────────────────────────────────────────────────


class LikeReponse(models.Model):
    reponse = models.ForeignKey(ReponseQuestion, on_delete=models.CASCADE, related_name="likes")
    utilisateur = models.ForeignKey(User, on_delete=models.CASCADE)

    class Meta:
        db_table = "yeki_likereponse"
        unique_together = ("reponse", "utilisateur")


class ReponseImage(models.Model):
    """Image jointe à une réponse du forum"""

    reponse = models.ForeignKey(ReponseQuestion, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="forum/reponses/images/")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "yeki_reponseimage"

    def __str__(self):
        return f"Image de réponse {self.reponse.id}"


# ─────────────────────────────────────────────────────────────────
# VOCAPIC — image commentée à la voix
# ─────────────────────────────────────────────────────────────────


class SequenceVocapic(models.Model):
    """
    Une image et son commentaire audio. Les séquences d'un même message
    (question OU réponse) sont jouées dans l'ordre : chaque image n'est
    affichée que le temps de son audio.
    """

    question = models.ForeignKey(
        QuestionForum, on_delete=models.CASCADE, null=True, blank=True, related_name="vocapic"
    )
    reponse = models.ForeignKey(
        ReponseQuestion, on_delete=models.CASCADE, null=True, blank=True, related_name="vocapic"
    )
    ordre = models.PositiveSmallIntegerField(default=0)
    image = models.ImageField(upload_to="forum/vocapic/images/")
    audio = models.FileField(upload_to="forum/vocapic/audios/")
    duree_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "yeki_sequencevocapic"
        ordering = ["ordre", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(question__isnull=False, reponse__isnull=True)
                | models.Q(question__isnull=True, reponse__isnull=False),
                name="vocapic_question_ou_reponse",
            )
        ]

    def __str__(self):
        return f"Vocapic {self.ordre} ({'Q' if self.question_id else 'R'})"


class SeanceDirect(models.Model):
    """
    Direct vidéo d'un forum de cours, animé par l'enseignant principal.

    Programmé (`debut_prevu` dans le futur) ou lancé tout de suite. À l'heure
    prévue, la séance s'ouvre d'elle-même (commande `ouvrir_directs`, et à la
    première consultation). Une seule personne parle à la fois (`intervenant`).
    À la fin, l'enregistrement est publié dans le forum (`question_forum`).
    """

    STATUTS = [
        ("programme", "Programmé"),
        ("en_cours", "En cours"),
        ("termine", "Terminé"),
        ("annule", "Annulé"),
    ]

    cours_id = models.IntegerField(db_index=True)
    cours_titre = models.CharField(max_length=255, blank=True)
    titre = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    animateur = models.ForeignKey(User, on_delete=models.CASCADE, related_name="directs_animes")
    statut = models.CharField(max_length=12, choices=STATUTS, default="programme", db_index=True)
    debut_prevu = models.DateTimeField()
    debut_reel = models.DateTimeField(null=True, blank=True)
    fin_reelle = models.DateTimeField(null=True, blank=True)
    salle = models.CharField(max_length=80, unique=True)
    notifie = models.BooleanField(default=False, help_text="Élèves prévenus de l'ouverture")

    # Tour de parole : une seule intervention à la fois.
    intervenant = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="interventions_direct"
    )
    intervention_depuis = models.DateTimeField(null=True, blank=True)

    # Enregistrement (LiveKit Egress) puis publication dans le forum.
    egress_id = models.CharField(max_length=80, blank=True)
    video = models.FileField(upload_to="forum/directs/", null=True, blank=True)
    duree_secondes = models.PositiveIntegerField(default=0)
    question_forum = models.OneToOneField(
        QuestionForum, on_delete=models.SET_NULL, null=True, blank=True, related_name="seance_direct"
    )

    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "yeki_forum_seance_direct"
        ordering = ["-debut_prevu"]

    def __str__(self):
        return f"{self.titre} ({self.get_statut_display()})"
