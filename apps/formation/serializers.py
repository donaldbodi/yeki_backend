from rest_framework import serializers

from apps.accounts.serializers import EnseignantSerializer, EnseignantCadreLightSerializer
from apps.accounts.models import Profile
from apps.core.services import AccesService
from apps.formation.models import (
    Parcours,
    Departement,
    DemandeAccesFormation,
    Cours,
    Module,
    Lecon,
    ProgressionLecon,
    SupplementCours,
)
from apps.formation.cycles import (
    PLACEMENT_SUITE,
    configuration as configuration_cycles,
    cycles_de_l_annee,
    erreurs_configuration,
)
from apps.formation.services import codes_niveaux_formation_disponibles
from apps.formation.statistiques import stats_cours, stats_departements


class _ListeAvecStats(serializers.ListSerializer):
    """Calcule les statistiques de tous les éléments de la liste en une fois,
    y compris quand la liste est imbriquée (départements d'un parcours, cours
    d'un département), au lieu d'une série de requêtes par élément."""

    def to_representation(self, data):
        elements = list(data.all() if hasattr(data, "all") else data)
        contexte = self.context if isinstance(self.context, dict) else {}
        self.child._precalculer(contexte, [o.pk for o in elements])
        return [self.child.to_representation(o) for o in elements]


def _precalculer_departements(contexte, ids):
    cache = contexte.setdefault("_stats_departements", {})
    manquants = [i for i in ids if i not in cache]
    if manquants:
        cache.update(stats_departements(manquants, stats_cours_sortie=contexte.setdefault("_stats_cours", {})))


def _precalculer_cours(contexte, ids):
    cache = contexte.setdefault("_stats_cours", {})
    manquants = [i for i in ids if i not in cache]
    if manquants:
        cache.update(stats_cours(manquants))


def _stats_en_lot(serializer, obj, cle, calcul):
    """Statistiques réelles de [obj], calculées une seule fois pour toute la
    liste sérialisée (et non une série de requêtes par élément)."""
    contexte = serializer.context if isinstance(serializer.context, dict) else {}
    cache = contexte.setdefault(cle, {})
    if obj.pk not in cache:
        parent = getattr(serializer, "parent", None)
        lot = getattr(parent, "instance", None) if parent is not None else None
        ids = [o.pk for o in lot] if lot is not None and hasattr(lot, "__iter__") else []
        if obj.pk not in ids:
            ids = [obj.pk]
        cache.update(calcul(ids))
    return cache[obj.pk]

CHAMPS_CYCLES = ["cycle_date_debut", "cycle_duree_mois", "cycle_nombre", "cycle_placement"]


class CyclesDepartementMixin(serializers.Serializer):
    """Cycles d'abonnement et de classement, en lecture (voir apps/formation/cycles.py)."""

    libelle_abonnement_cycle = serializers.SerializerMethodField()
    cycle_en_cours = serializers.SerializerMethodField()
    cycles = serializers.SerializerMethodField()

    def get_libelle_abonnement_cycle(self, obj):
        return obj.libelle_abonnement_cycle()

    def get_cycle_en_cours(self, obj):
        return obj.cycle_en_cours().en_json()

    def get_cycles(self, obj):
        annee = obj.cycle_en_cours().annee
        return [c.en_json() for c in cycles_de_l_annee(obj, annee)]


class LeconSerializer(serializers.ModelSerializer):
    fichier_pdf = serializers.SerializerMethodField()
    video = serializers.SerializerMethodField()
    video_verrouille = serializers.SerializerMethodField()
    created_by = EnseignantSerializer(read_only=True)

    class Meta:
        model = Lecon
        fields = [
            "id",
            "titre",
            "description",
            "fichier_pdf",
            "video",
            "video_verrouille",
            "module",
            "created_by",
            "cours",
            "created_at",
        ]

    def get_fichier_pdf(self, obj):
        if obj.fichier_pdf:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.fichier_pdf.url)
            return obj.fichier_pdf.url
        return None

    def get_video(self, obj):
        # P9.1 : matrice d'accès — GRATUIT = PDF seulement, la vidéo est
        # réservée aux abonnés Premium (AccesService.peut_voir_video_lecon).
        request = self.context.get("request")
        user = request.user if request else None
        if not obj.video or not AccesService.peut_voir_video_lecon(user, obj):
            return None
        return request.build_absolute_uri(obj.video.url) if request else obj.video.url

    def get_video_verrouille(self, obj):
        # Distingue « leçon sans vidéo du tout » de « vidéo existante mais
        # cachée par le palier gratuit » — les deux cas renvoyaient
        # jusqu'ici `video: null`, indiscernables côté client (bug
        # corrigé : aucun bouton d'abonnement ne pouvait être affiché sur
        # une vidéo réellement verrouillée).
        request = self.context.get("request")
        user = request.user if request else None
        return bool(obj.video) and not AccesService.peut_voir_video_lecon(user, obj)


class LeconCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lecon
        fields = [
            "titre",
            "description",
            "fichier_pdf",
            "video",
            "module",
        ]

    def validate_fichier_pdf(self, value):
        if not value.name.endswith(".pdf"):
            raise serializers.ValidationError("Seuls les fichiers PDF sont autorisés.")
        return value


class CoursSerializer(serializers.ModelSerializer):
    enseignant_principal = EnseignantSerializer(read_only=True)
    enseignants = EnseignantSerializer(many=True, read_only=True)
    lecons = LeconSerializer(many=True, read_only=True)
    # Statistiques réelles (apps/formation/statistiques.py), plus les
    # compteurs stockés sur le cours, qui n'étaient pas tenus à jour.
    nb_lecons = serializers.SerializerMethodField()
    nb_devoirs = serializers.SerializerMethodField()
    nb_exercices = serializers.SerializerMethodField()
    nb_apprenants = serializers.SerializerMethodField()
    nb_inscrits = serializers.SerializerMethodField()

    @staticmethod
    def _precalculer(contexte, ids):
        _precalculer_cours(contexte, ids)

    def _stats(self, obj):
        return _stats_en_lot(self, obj, "_stats_cours", stats_cours)

    def get_nb_lecons(self, obj):
        return self._stats(obj)["nb_lecons"]

    def get_nb_devoirs(self, obj):
        return self._stats(obj)["nb_devoirs"]

    def get_nb_exercices(self, obj):
        return self._stats(obj)["nb_exercices"]

    def get_nb_apprenants(self, obj):
        return self._stats(obj)["nb_apprenants"]

    def get_nb_inscrits(self, obj):
        return self._stats(obj)["nb_inscrits"]

    class Meta:
        model = Cours
        list_serializer_class = _ListeAvecStats
        fields = [
            "id",
            "titre",
            "niveau",
            "sous_niveau",
            "matiere",
            # UI / Présentation
            "description_brief",
            "color_code",
            "icon_name",
            # Stats
            "nb_lecons",
            "nb_devoirs",
            "nb_exercices",
            "nb_apprenants",
            "nb_inscrits",
            # Relations
            "departement",
            "enseignant_principal",
            "enseignants",
            "lecons",
        ]


class CoursListeSerializer(CoursSerializer):
    """Ligne légère d'une liste de cours (`GET /cours/`) : sans les leçons,
    avec le département, le parcours, l'enseignant principal et le taux de
    complétion réel."""

    departement_nom = serializers.CharField(source="departement.nom", read_only=True)
    parcours_id = serializers.IntegerField(source="departement.parcours_id", read_only=True)
    parcours_nom = serializers.CharField(source="departement.parcours.nom", read_only=True, default="")
    enseignant_principal_nom = serializers.SerializerMethodField()
    taux_completion = serializers.SerializerMethodField()

    def get_enseignant_principal_nom(self, obj):
        ep = obj.enseignant_principal
        if ep is None:
            return None
        return f"{ep.user.first_name} {ep.user.last_name}".strip() or ep.user.username

    def get_taux_completion(self, obj):
        return self._stats(obj)["taux_moyen"]

    class Meta(CoursSerializer.Meta):
        fields = [
            "id",
            "titre",
            "niveau",
            "sous_niveau",
            "matiere",
            "description_brief",
            "color_code",
            "icon_name",
            "created_at",
            "departement",
            "departement_nom",
            "parcours_id",
            "parcours_nom",
            "enseignant_principal_nom",
            "nb_lecons",
            "nb_devoirs",
            "nb_exercices",
            "nb_apprenants",
            "nb_inscrits",
            "taux_completion",
        ]


class CoursCreateSerializer(serializers.ModelSerializer):
    departement = serializers.PrimaryKeyRelatedField(queryset=Departement.objects.all())
    enseignant_principal = serializers.PrimaryKeyRelatedField(
        queryset=Profile.objects.filter(user_type="enseignant_principal"),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Cours
        fields = [
            "titre",
            "niveau",
            "matiere",
            "concours",
            "description_brief",
            "color_code",
            "icon_name",
            "departement",
            "enseignant_principal",
            "sous_niveau",
        ]
        extra_kwargs = {
            "sous_niveau": {"required": False, "allow_blank": True},
            "titre": {"required": True},
            "niveau": {"required": True},
            "matiere": {"required": False, "allow_blank": True},
            "concours": {"required": False, "allow_blank": True},
            "description_brief": {"required": False, "allow_blank": True, "allow_null": True},
            "color_code": {"required": False},
            "icon_name": {"required": False},
        }

    def validate_departement(self, departement):
        request = self.context.get("request")
        if not request:
            return departement
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            raise serializers.ValidationError("Profil introuvable.")
        if profile.user_type == "enseignant_cadre":
            if departement.cadre != profile:
                raise serializers.ValidationError(
                    "Vous ne pouvez créer un cours que dans votre propre département."
                )
        return departement

    def validate_enseignant_principal(self, ep):
        if ep is not None and ep.user_type != "enseignant_principal":
            raise serializers.ValidationError("Cet utilisateur n'est pas un enseignant principal.")
        return ep

    def validate(self, attrs):
        color = attrs.get("color_code", "#008080")
        if color and not color.startswith("#"):
            attrs["color_code"] = f"#{color}"
        from apps.formation.services import valider_sous_niveau_cours

        attrs["sous_niveau"] = valider_sous_niveau_cours(attrs.get("departement"), attrs.get("sous_niveau"))
        return attrs

    def create(self, validated_data):
        return Cours.objects.create(**validated_data)


class CoursListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cours
        fields = [
            "id",
            "titre",
            "niveau",
            "description_brief",
            "color_code",
            "icon_name",
            "nb_lecons",
            "nb_devoirs",
        ]


class CursusApprenantSerializer(serializers.ModelSerializer):
    enseignant_principal = serializers.SerializerMethodField()
    title = serializers.CharField(source="titre")
    description = serializers.CharField(source="description_brief")
    lessons = serializers.IntegerField(source="nb_lecons")
    assignments = serializers.IntegerField(source="nb_devoirs")
    icon = serializers.CharField(source="icon_name")
    color = serializers.CharField(source="color_code")

    class Meta:
        model = Cours
        fields = [
            "id",
            "title",
            "description",
            "enseignant_principal",
            "lessons",
            "assignments",
            "icon",
            "color",
        ]

    def get_enseignant_principal(self, obj):
        if obj.enseignant_principal:
            return obj.enseignant_principal.user.username
        return "—"


class ModuleCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = ["titre", "ordre", "description"]


class ModuleListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = ["id", "titre", "ordre", "description"]


class DepartementSerializer(CyclesDepartementMixin, serializers.ModelSerializer):
    cadre = EnseignantCadreLightSerializer(read_only=True)
    cours = CoursSerializer(many=True, read_only=True)
    niveaux_accessibles = serializers.SerializerMethodField()
    demandes_acces = serializers.SerializerMethodField()
    label_catalogue = serializers.SerializerMethodField()
    # Ajoutés (bug corrigé, cascade Admin Général « Parcours » →
    # départements) : ces 4 champs étaient déjà lus par
    # `parcours_detail_page.dart` (chaque carte département) mais jamais
    # exposés par ce serializer — chaque carte affichait 0/0/0%/cursus par
    # défaut, même une fois la pagination de l'endpoint corrigée côté
    # frontend.
    nb_cours = serializers.SerializerMethodField()
    nb_apprenants = serializers.SerializerMethodField()
    nb_inscrits = serializers.SerializerMethodField()
    taux_moyen = serializers.SerializerMethodField()
    type_departement = serializers.CharField(read_only=True)

    class Meta:
        model = Departement
        list_serializer_class = _ListeAvecStats
        fields = [
            "id",
            "nom",
            "parcours",
            "cadre",
            "cours",
            "niveaux_accessibles",
            "niveaux_cibles",
            "sous_niveaux",
            "description",
            "image",
            "couleur",
            "est_actif",
            "prix",
            "prix_presentiel",
            "prix_mensuel",
            "prix_annuel",
            "prix_presentiel_mensuel",
            "prix_presentiel_annuel",
            "prix_cycle",
            "prix_presentiel_cycle",
            "label_catalogue",
            *CHAMPS_CYCLES,
            "periode",
            "libelle_abonnement_cycle",
            "cycle_en_cours",
            "cycles",
            "created_at",
            "est_prepa_concours",
            "nom_concours",
            "organisme_concours",
            "date_limite_inscription",
            "date_examen",
            "arrete_ministeriel",
            "places_disponibles",
            "debouches",
            "mode",
            "est_formation_metier",
            "est_formation_classique",
            "duree_formation",
            "certificat_delivre",
            "prerequis",
            "objectifs",
            "domaine",
            "ville",
            "est_certifiante",
            "acces_restreint",
            "apprenants_autorises",
            "demandes_acces",
            "niveau_formation",
            "nb_cours",
            "nb_apprenants",
            "nb_inscrits",
            "taux_moyen",
            "type_departement",
        ]

    def get_niveaux_accessibles(self, obj):
        return obj.get_niveaux_accessibles_list()

    @staticmethod
    def _precalculer(contexte, ids):
        _precalculer_departements(contexte, ids)

    def _stats(self, obj):
        return _stats_en_lot(self, obj, "_stats_departements", stats_departements)

    def get_nb_cours(self, obj):
        return self._stats(obj)["nb_cours"]

    def get_nb_apprenants(self, obj):
        return self._stats(obj)["nb_apprenants"]

    def get_nb_inscrits(self, obj):
        return self._stats(obj)["nb_inscrits"]

    def get_taux_moyen(self, obj):
        return self._stats(obj)["taux_moyen"]

    def get_label_catalogue(self, obj):
        return obj.label_catalogue()

    def get_demandes_acces(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            try:
                profile = request.user.profile
                if profile.user_type == "enseignant_cadre":
                    demandes = DemandeAccesFormation.objects.filter(
                        departement=obj, statut="en_attente"
                    ).select_related("apprenant")
                    return [
                        {
                            "id": d.id,
                            "apprenant_id": d.apprenant.id,
                            "apprenant_nom": f"{d.apprenant.first_name} {d.apprenant.last_name}".strip()
                            or d.apprenant.username,
                            "apprenant_username": d.apprenant.username,
                            "message": d.message,
                            "cree_le": d.cree_le.isoformat(),
                        }
                        for d in demandes
                    ]
            except Profile.DoesNotExist:
                pass
        return []


class DepartementUpdateSerializer(serializers.ModelSerializer):
    niveaux_accessibles = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True,
        help_text="Liste des niveaux accessibles",
    )

    date_limite_inscription = serializers.DateField(
        required=False,
        allow_null=True,
        input_formats=["%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%fZ", ""],
    )
    date_examen = serializers.DateField(
        required=False,
        allow_null=True,
        input_formats=["%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%fZ", ""],
    )

    class Meta:
        model = Departement
        fields = [
            "nom",
            "description",
            "prix",
            "prix_presentiel",
            "prix_mensuel",
            "prix_annuel",
            "prix_presentiel_mensuel",
            "prix_presentiel_annuel",
            "prix_cycle",
            "prix_presentiel_cycle",
            "est_prepa_concours",
            "nom_concours",
            "organisme_concours",
            "date_limite_inscription",
            "date_examen",
            "arrete_ministeriel",
            "places_disponibles",
            "debouches",
            "mode",
            "est_formation_metier",
            "est_formation_classique",
            "duree_formation",
            "certificat_delivre",
            "prerequis",
            "objectifs",
            "domaine",
            "ville",
            "est_certifiante",
            "acces_restreint",
            "niveaux_accessibles",
            "niveau_formation",
            "periode",
            *CHAMPS_CYCLES,
        ]
        extra_kwargs = {
            "cycle_date_debut": {"required": False},
            "cycle_duree_mois": {"required": False},
            "cycle_nombre": {"required": False},
            "cycle_placement": {"required": False},
            "nom": {"required": False, "allow_blank": False},
            "description": {"required": False, "allow_blank": True},
            "prix": {"required": False, "min_value": 0},
            "prix_presentiel": {"required": False, "min_value": 0},
            "prix_mensuel": {"required": False, "min_value": 0},
            "prix_annuel": {"required": False, "min_value": 0},
            "prix_presentiel_mensuel": {"required": False, "min_value": 0},
            "prix_presentiel_annuel": {"required": False, "min_value": 0},
            "prix_cycle": {"required": False, "min_value": 0},
            "prix_presentiel_cycle": {"required": False, "min_value": 0},
            "est_prepa_concours": {"required": False},
            "est_formation_metier": {"required": False},
            "est_formation_classique": {"required": False},
            "acces_restreint": {"required": False},
            "mode": {"required": False, "allow_blank": True},
            "niveau_formation": {"required": False, "allow_blank": True},
            "nom_concours": {"required": False, "allow_blank": True},
            "organisme_concours": {"required": False, "allow_blank": True},
            "arrete_ministeriel": {"required": False, "allow_blank": True},
            "places_disponibles": {"required": False, "allow_null": True},
            "debouches": {"required": False, "allow_blank": True},
            "duree_formation": {"required": False, "allow_blank": True},
            "certificat_delivre": {"required": False, "allow_blank": True},
            "prerequis": {"required": False, "allow_blank": True},
            "objectifs": {"required": False, "allow_blank": True},
            "domaine": {"required": False, "allow_blank": True},
            "ville": {"required": False, "allow_blank": True},
            "est_certifiante": {"required": False},
            # Bug corrigé : envoyé par `departement_form_sheet.dart` (création
            # ET modification) mais absent d'ici — DRF l'ignorait
            # silencieusement, la période ne pouvait jamais être modifiée.
            "periode": {"required": False, "min_value": 1},
        }

    def validate(self, data):
        instance = self.instance
        if instance and instance.parcours.type_parcours == "formation":
            est_metier = data.get("est_formation_metier", instance.est_formation_metier)
            est_classique = data.get("est_formation_classique", instance.est_formation_classique)
            if not est_metier and not est_classique:
                raise serializers.ValidationError(
                    "Veuillez sélectionner au moins un type de formation (Métier ou Classique)"
                )
            if est_metier:
                niveau = data.get("niveau_formation", instance.niveau_formation)
                codes_valides = codes_niveaux_formation_disponibles()
                if niveau and niveau not in codes_valides:
                    raise serializers.ValidationError(
                        f"Niveau de formation invalide. Choisissez : {', '.join(codes_valides)}"
                    )
        if instance and any(champ in data for champ in CHAMPS_CYCLES):
            # Validation de la combinaison complète (valeurs envoyées +
            # valeurs déjà en base) : le nombre maximal dépend de la durée.
            debut, duree, nombre, placement = configuration_cycles(instance)
            erreurs = erreurs_configuration(
                data.get("cycle_date_debut", instance.cycle_date_debut or debut),
                data.get("cycle_duree_mois", duree),
                data.get("cycle_nombre", nombre),
                data.get("cycle_placement", placement or PLACEMENT_SUITE),
            )
            if erreurs:
                raise serializers.ValidationError(" ".join(erreurs))
        return data

    def update(self, instance, validated_data):
        cycles_modifies = any(champ in validated_data for champ in CHAMPS_CYCLES)
        if cycles_modifies and instance.cycle_date_debut is None:
            # Département d'avant les cycles : on fige sa configuration
            # actuelle avant d'appliquer les champs modifiés.
            debut, duree, nombre, placement = configuration_cycles(instance)
            instance.cycle_date_debut = debut
            instance.cycle_duree_mois = duree
            instance.cycle_nombre = nombre
            instance.cycle_placement = placement
        niveaux_accessibles = validated_data.pop("niveaux_accessibles", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if niveaux_accessibles is not None:
            if isinstance(niveaux_accessibles, list):
                instance.niveaux_accessibles = ",".join(niveaux_accessibles)
            else:
                instance.niveaux_accessibles = niveaux_accessibles
        instance.save()
        if cycles_modifies:
            instance.appliquer_cycles()
        return instance


class DemandeAccesSerializer(serializers.ModelSerializer):
    apprenant_nom = serializers.SerializerMethodField()
    apprenant_username = serializers.CharField(source="apprenant.username", read_only=True)

    class Meta:
        model = DemandeAccesFormation
        fields = [
            "id",
            "apprenant",
            "apprenant_nom",
            "apprenant_username",
            "departement",
            "statut",
            "message",
            "reponse_cadre",
            "cree_le",
            "traite_le",
        ]

    def get_apprenant_nom(self, obj):
        return (
            f"{obj.apprenant.first_name} {obj.apprenant.last_name}".strip()
            or obj.apprenant.username
        )


class DepartementCreateSerializer(serializers.ModelSerializer):
    niveaux_accessibles = serializers.ListField(
        child=serializers.CharField(), required=False, default=[]
    )

    class Meta:
        model = Departement
        fields = [
            "nom",
            "description",
            "couleur",
            "prix",
            "prix_presentiel",
            "prix_mensuel",
            "prix_annuel",
            "prix_presentiel_mensuel",
            "prix_presentiel_annuel",
            "prix_cycle",
            "prix_presentiel_cycle",
            "parcours",
            "image",
            "est_prepa_concours",
            "nom_concours",
            "organisme_concours",
            "date_limite_inscription",
            "date_examen",
            "arrete_ministeriel",
            "places_disponibles",
            "debouches",
            "mode",
            "est_formation_metier",
            "est_formation_classique",
            "duree_formation",
            "certificat_delivre",
            "prerequis",
            "objectifs",
            "domaine",
            "ville",
            "est_certifiante",
            "acces_restreint",
            "niveaux_accessibles",
            "niveau_formation",
            "periode",
        ]
        extra_kwargs = {
            "description": {"required": False, "allow_blank": True},
            "couleur": {"required": False, "default": "#2884A0"},
            "prix": {"required": False, "default": 0},
            "prix_presentiel": {"required": False, "default": 0},
            "prix_mensuel": {"required": False, "default": 0},
            "prix_annuel": {"required": False, "default": 0},
            "prix_presentiel_mensuel": {"required": False, "default": 0},
            "prix_presentiel_annuel": {"required": False, "default": 0},
            "prix_cycle": {"required": False, "default": 0},
            "prix_presentiel_cycle": {"required": False, "default": 0},
            "image": {"required": False},
            "mode": {"required": False, "default": "hybride"},
            "est_prepa_concours": {"required": False, "default": False},
            "est_formation_metier": {"required": False, "default": False},
            "est_formation_classique": {"required": False, "default": False},
            "acces_restreint": {"required": False, "default": False},
            "niveau_formation": {"required": False, "allow_blank": True, "default": "debutant"},
            # P2.3 (CDC §6.4/§7.4) : « obligatoire lors de la création » —
            # le default=6 du modèle est conservé pour ne pas casser les
            # lignes existantes, mais l'API exige désormais une valeur
            # explicite à la création.
            "periode": {"required": True},
        }

    def validate(self, data):
        parcours = data.get("parcours")
        if parcours and parcours.type_parcours == "formation":
            est_metier = data.get("est_formation_metier", False)
            est_classique = data.get("est_formation_classique", False)
            if not est_metier and not est_classique:
                raise serializers.ValidationError(
                    "Veuillez sélectionner au moins un type de formation (Métier ou Classique)"
                )
            if est_metier:
                niveau = data.get("niveau_formation", "debutant")
                codes_valides = codes_niveaux_formation_disponibles()
                if niveau not in codes_valides:
                    raise serializers.ValidationError(
                        f"Niveau de formation invalide. Choisissez : {', '.join(codes_valides)}"
                    )
        return data

    def create(self, validated_data):
        niveaux_accessibles = validated_data.pop("niveaux_accessibles", [])
        departement = Departement.objects.create(**validated_data)
        if niveaux_accessibles:
            departement.niveaux_accessibles = ",".join(niveaux_accessibles)
            departement.save(update_fields=["niveaux_accessibles"])
        return departement

    def update(self, instance, validated_data):
        niveaux_accessibles = validated_data.pop("niveaux_accessibles", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if niveaux_accessibles is not None:
            instance.niveaux_accessibles = ",".join(niveaux_accessibles)
        instance.save()
        return instance


class ApprenantDepartementDetailSerializer(serializers.ModelSerializer):
    est_accessible = serializers.SerializerMethodField()
    demande_statut = serializers.SerializerMethodField()
    label_catalogue = serializers.SerializerMethodField()

    class Meta:
        model = Departement
        fields = [
            "id",
            "nom",
            "description",
            "image",
            "couleur",
            "prix",
            "prix_presentiel",
            "prix_mensuel",
            "prix_annuel",
            "prix_presentiel_mensuel",
            "prix_presentiel_annuel",
            "prix_cycle",
            "prix_presentiel_cycle",
            "label_catalogue",
            "est_prepa_concours",
            "nom_concours",
            "organisme_concours",
            "date_limite_inscription",
            "date_examen",
            "arrete_ministeriel",
            "places_disponibles",
            "debouches",
            "mode",
            "est_formation_metier",
            "est_formation_classique",
            "duree_formation",
            "certificat_delivre",
            "prerequis",
            "objectifs",
            "domaine",
            "ville",
            "est_certifiante",
            "acces_restreint",
            "niveaux_accessibles",
            "est_accessible",
            "demande_statut",
        ]

    def get_label_catalogue(self, obj):
        return obj.label_catalogue()

    def get_est_accessible(self, obj):
        user = self.context.get("request").user
        if not user.is_authenticated:
            return False
        if not obj.acces_restreint:
            return True
        return user in obj.apprenants_autorises.all()

    def get_demande_statut(self, obj):
        user = self.context.get("request").user
        if not user.is_authenticated:
            return None
        try:
            demande = DemandeAccesFormation.objects.get(apprenant=user, departement=obj)
            return demande.statut
        except DemandeAccesFormation.DoesNotExist:
            return None


class ParcoursSerializer(serializers.ModelSerializer):
    admin = EnseignantSerializer(read_only=True)
    departements = DepartementSerializer(many=True, read_only=True)

    class Meta:
        model = Parcours
        fields = ["id", "nom", "admin", "departements", "type_parcours"]


class LeconLightSerializer(serializers.ModelSerializer):
    fichier_pdf = serializers.SerializerMethodField()
    video = serializers.SerializerMethodField()
    video_verrouille = serializers.SerializerMethodField()
    # « J'aime » et favoris (contexte rempli par `reactions_lecons`).
    nb_likes = serializers.SerializerMethodField()
    aime = serializers.SerializerMethodField()
    nb_favoris = serializers.SerializerMethodField()
    en_favori = serializers.SerializerMethodField()

    class Meta:
        model = Lecon
        fields = [
            "id",
            "titre",
            "description",
            "fichier_pdf",
            "video",
            "video_verrouille",
            "nb_likes",
            "aime",
            "nb_favoris",
            "en_favori",
        ]

    def get_nb_likes(self, obj):
        return self.context.get("nb_likes", {}).get(obj.id, 0)

    def get_aime(self, obj):
        return obj.id in self.context.get("mes_likes", set())

    def get_nb_favoris(self, obj):
        return self.context.get("nb_favoris", {}).get(obj.id, 0)

    def get_en_favori(self, obj):
        return obj.id in self.context.get("mes_favoris", set())

    def get_fichier_pdf(self, obj):
        if obj.fichier_pdf:
            request = self.context.get("request")
            return request.build_absolute_uri(obj.fichier_pdf.url)
        return None

    def get_video(self, obj):
        # P9.1 : matrice d'accès — GRATUIT = PDF seulement.
        request = self.context.get("request")
        user = request.user if request else None
        if not obj.video or not AccesService.peut_voir_video_lecon(user, obj):
            return None
        return request.build_absolute_uri(obj.video.url)

    def get_video_verrouille(self, obj):
        # Voir LeconSerializer.get_video_verrouille — même distinction.
        request = self.context.get("request")
        user = request.user if request else None
        return bool(obj.video) and not AccesService.peut_voir_video_lecon(user, obj)


class ModuleAvecLeconsSerializer(serializers.ModelSerializer):
    lecons = LeconLightSerializer(many=True, read_only=True)

    class Meta:
        model = Module
        fields = [
            "id",
            "titre",
            "description",
            "ordre",
            "lecons",
        ]


class ModuleUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = ["titre", "description", "ordre"]
        extra_kwargs = {
            "titre": {"required": False},
            "description": {"required": False},
            "ordre": {"required": False},
        }

    def validate_ordre(self, value):
        if value < 1:
            raise serializers.ValidationError("L'ordre doit être supérieur ou égal à 1.")
        return value

    def update(self, instance, validated_data):
        nouvel_ordre = validated_data.get("ordre")
        if nouvel_ordre and nouvel_ordre != instance.ordre:
            conflit = (
                Module.objects.filter(cours=instance.cours, ordre=nouvel_ordre)
                .exclude(pk=instance.pk)
                .first()
            )
            if conflit:
                conflit.ordre = instance.ordre
                conflit.save(update_fields=["ordre"])
        return super().update(instance, validated_data)


class LeconUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lecon
        fields = [
            "titre",
            "description",
            "module",
            "fichier_pdf",
            "video",
        ]
        extra_kwargs = {
            "titre": {"required": False},
            "description": {"required": False},
            "module": {"required": False, "allow_null": True},
            "fichier_pdf": {"required": False, "allow_null": True},
            "video": {"required": False, "allow_null": True},
        }

    def validate_fichier_pdf(self, value):
        if value and not value.name.lower().endswith(".pdf"):
            raise serializers.ValidationError("Seuls les fichiers PDF sont autorisés.")
        return value

    def validate_video(self, value):
        ALLOWED = [".mp4", ".mov", ".avi", ".mkv", ".webm"]
        if value and not any(value.name.lower().endswith(ext) for ext in ALLOWED):
            raise serializers.ValidationError(
                f"Format vidéo non supporté. Formats acceptés : {', '.join(ALLOWED)}"
            )
        return value

    def validate_module(self, module):
        if module is None:
            return module
        lecon = self.instance
        if lecon and module.cours_id != lecon.cours_id:
            raise serializers.ValidationError(
                "Le module cible doit appartenir au même cours que cette leçon."
            )
        return module


class SupplementCoursSerializer(serializers.ModelSerializer):
    """P11.9 — `cours` est passé par la vue (URL), jamais par le corps de
    la requête : un enseignant principal ne doit pouvoir créer un
    supplément que sur SON cours, pas sur un cours arbitraire choisi côté
    client."""

    class Meta:
        model = SupplementCours
        fields = [
            "id",
            "cours",
            "lecon",
            "titre",
            "description",
            "type_contenu",
            "fichier",
            "url",
            "ordre",
            "created_at",
        ]
        read_only_fields = ["id", "cours", "created_at"]

    def validate(self, data):
        # `cours` est en lecture seule (voir docstring) : pas dans `data`
        # à la création, fourni par la vue via le contexte plutôt que le
        # corps de la requête.
        cours = getattr(self.instance, "cours", None) or self.context.get("cours")
        instance = SupplementCours(
            cours=cours,
            lecon=data.get("lecon", getattr(self.instance, "lecon", None)),
            type_contenu=data.get("type_contenu", getattr(self.instance, "type_contenu", None)),
            fichier=data.get("fichier", getattr(self.instance, "fichier", None)),
            url=data.get("url", getattr(self.instance, "url", None)),
        )
        instance.clean()
        return data

    def validate_lecon(self, lecon):
        if lecon is None:
            return lecon
        cours = self.context.get("cours")
        if cours is not None and lecon.cours_id != cours.id:
            raise serializers.ValidationError("Cette leçon n'appartient pas à ce cours.")
        return lecon
