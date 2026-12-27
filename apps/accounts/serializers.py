from rest_framework import serializers
from django.contrib.auth import authenticate, get_user_model

from apps.accounts.models import Profile
from apps.formation.models import Departement, Parcours

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
        ]


class ProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = Profile
        fields = [
            "id",
            "user",
            "user_type",
            "cursus",
            "sub_cursus",
            "niveau",
            "filiere",
            "licence",
            "is_active",
            "avatar",
            "bio",
            "phone",
            "date_naissance",
        ]


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    name = serializers.CharField(required=True)
    username = serializers.CharField(required=True)
    password = serializers.CharField(write_only=True)

    user_type = serializers.CharField(required=True)

    # CDC §13.2 (recette backend) : parcours/département/niveau obligatoires
    # à l'inscription — mais uniquement pour un APPRENANT (validate() plus
    # bas). Bug réel corrigé ici : ces 3 champs étaient `required=True` sans
    # condition de rôle, alors que `validate_user_type` autorise pourtant
    # explicitement l'auto-inscription "enseignant" — l'écran d'inscription
    # enseignant (2 étapes, sans ces 3 champs par design,
    # `register_page.dart._kLabelsEnseignant`) échouait donc TOUJOURS avec
    # "Ce champ est obligatoire", jamais détecté avant un vrai test en
    # conditions réelles (migration d'hébergement). `parcours` n'est pas
    # stocké (dérivé de `departement.parcours`) : il sert uniquement à
    # vérifier la cohérence avec le `departement` envoyé.
    parcours = serializers.PrimaryKeyRelatedField(queryset=Parcours.objects.all(), required=False)
    departement = serializers.PrimaryKeyRelatedField(
        queryset=Departement.objects.all(), required=False
    )
    niveau = serializers.CharField(required=False, allow_blank=False)

    # Ajoutés à la demande explicite du produit (aucune règle CDC ne les
    # rend obligatoires, mais aucune ne l'interdit non plus — voir
    # docs/ecarts/p2_inscription_cursus_root_cause.md).
    phone = serializers.CharField(required=True, max_length=20)
    date_naissance = serializers.DateField(required=True)

    cursus = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    sub_cursus = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    filiere = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    licence = serializers.CharField(required=False, allow_null=True, allow_blank=True)

    def validate(self, data):
        # Obligatoires pour un apprenant seulement — un enseignant n'a ni
        # parcours, ni département, ni niveau à l'inscription (assignés
        # plus tard par un admin, apps/accounts/views/admin_enseignants.py).
        if data.get("user_type") == "apprenant":
            manquants = [
                champ
                for champ in ("parcours", "departement", "niveau")
                if not data.get(champ)
            ]
            if manquants:
                raise serializers.ValidationError(
                    {champ: "Ce champ est obligatoire." for champ in manquants}
                )
        parcours = data.get("parcours")
        departement = data.get("departement")
        if parcours and departement and departement.parcours_id != parcours.id:
            raise serializers.ValidationError(
                {"parcours": "Ce département n'appartient pas au parcours sélectionné."}
            )
        return data

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Ce nom d'utilisateur est déjà pris.")
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Cette adresse email est déjà utilisée.")
        return value

    def validate_phone(self, value):
        # Le numéro sert aussi d'identifiant de connexion : enregistré
        # normalisé, et unique.
        numero = normaliser_telephone(value)
        if len(numero) < 8:
            raise serializers.ValidationError("Numéro de téléphone invalide.")
        if _username_par_telephone(numero) or Profile.objects.filter(phone=numero).exists():
            raise serializers.ValidationError("Ce numéro de téléphone est déjà utilisé.")
        return numero

    def validate_password(self, value):
        if len(value) < 6:
            raise serializers.ValidationError(
                "Le mot de passe doit contenir au moins 6 caractères."
            )
        return value

    def validate_user_type(self, value):
        # P5.4 : l'auto-inscription publique (AllowAny) ne doit JAMAIS
        # permettre de choisir un rôle privilégié — faille trouvée lors de
        # la refonte de l'écran d'inscription (n'importe qui pouvait
        # s'auto-créer admin/enseignant_admin/service_client et recevoir
        # un token immédiatement utilisable). La création des autres rôles
        # reste réservée à apps/accounts/views/admin_enseignants.py,
        # authentifié et réservé aux administrateurs.
        allowed = ["apprenant", "enseignant"]
        if value not in allowed:
            raise serializers.ValidationError(f"Type d'utilisateur invalide. Valeurs : {allowed}")
        return value

    def create(self, validated_data):
        email = validated_data.get("email")
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError({"email": "Cette adresse email est déjà utilisée."})

        user = User.objects.create(
            username=validated_data["username"],
            email=email,
        )
        # P5.4 : "name" était exigé mais jamais persisté nulle part (ni
        # User.first_name/last_name, ni Profile) — bug corrigé ici. Un seul
        # champ "nom complet" côté écran/API, scindé sur le premier espace.
        name = (validated_data.get("name") or "").strip()
        if name:
            first, *rest = name.split(" ", 1)
            user.first_name = first
            user.last_name = rest[0] if rest else ""
        user.set_password(validated_data["password"])
        user.save()

        # Bug corrigé : `cursus` n'était jamais envoyé par le frontend
        # (champ resté optionnel, toujours `None` en pratique) alors que
        # `ApprenantCursusAPIView` (apps/formation/views/cours.py) exige
        # `profile.cursus` non vide pour lister le moindre cours — un
        # nouvel apprenant ne voyait donc jamais aucun cours. `parcours`
        # est déjà obligatoire à l'inscription : dérivé directement de
        # l'objet réellement sélectionné plutôt que d'une chaîne
        # re-saisie, garantit par construction la correspondance avec
        # `Parcours.nom` attendue par cette vue.
        parcours = validated_data.get("parcours")
        cursus = parcours.nom if parcours else validated_data.get("cursus")

        profile = Profile.objects.create(
            user=user,
            user_type=validated_data.get("user_type"),
            departement=validated_data.get("departement"),
            cursus=cursus,
            sub_cursus=validated_data.get("sub_cursus"),
            niveau=validated_data.get("niveau"),
            filiere=validated_data.get("filiere"),
            licence=validated_data.get("licence"),
            phone=validated_data.get("phone", ""),
            date_naissance=validated_data.get("date_naissance"),
        )

        if profile.user_type == "apprenant":
            profile.is_active = True
            profile.save()

        return profile


def normaliser_telephone(numero: str) -> str:
    """Chiffres seuls, sans indicatif camerounais (+237 / 00237)."""
    chiffres = "".join(c for c in (numero or "") if c.isdigit())
    for prefixe in ("00237", "237"):
        if chiffres.startswith(prefixe) and len(chiffres) > 9:
            return chiffres[len(prefixe) :]
    return chiffres


def _username_par_email(identifiant: str):
    if "@" not in identifiant:
        return None
    noms = list(User.objects.filter(email__iexact=identifiant).values_list("username", flat=True)[:2])
    return noms[0] if len(noms) == 1 else None


def _username_par_telephone(identifiant: str):
    numero = normaliser_telephone(identifiant)
    if len(numero) < 8:
        return None
    # Les numéros sont enregistrés normalisés (inscription, modification
    # du profil) ; les variantes couvrent les saisies plus anciennes.
    variantes = [numero, f"237{numero}", f"+237{numero}", f"00237{numero}"]
    candidats = Profile.objects.filter(phone__in=variantes).select_related("user")
    noms = {p.user.username for p in candidats}
    return noms.pop() if len(noms) == 1 else None


def _comptes_par_identifiant(identifiant: str) -> list:
    """Comptes désignés par un e-mail ou un numéro de téléphone."""
    if "@" in identifiant:
        return list(User.objects.filter(email__iexact=identifiant).select_related("profile").order_by("id"))
    numero = normaliser_telephone(identifiant)
    if len(numero) < 8:
        return []
    variantes = [numero, f"237{numero}", f"+237{numero}", f"00237{numero}"]
    return list(User.objects.filter(profile__phone__in=variantes).select_related("profile").order_by("id"))


class LoginSerializer(serializers.Serializer):
    """Connexion par nom d'utilisateur, e-mail ou téléphone.

    Un e-mail ou un téléphone partagé par des comptes liés (changement de
    niveau) donne `comptes` : la liste à proposer. Le client renvoie alors la
    même requête avec `compte_id` pour se connecter au compte choisi.
    """

    identifier = serializers.CharField()
    password = serializers.CharField(write_only=True)
    compte_id = serializers.IntegerField(required=False)

    def validate(self, data):
        identifier = (data.get("identifier") or "").strip()
        password = data.get("password")
        compte_id = data.get("compte_id")

        user = authenticate(username=identifier, password=password)
        if user is None:
            candidats = [
                u for u in _comptes_par_identifiant(identifier) if u.is_active and u.check_password(password)
            ]
            # Un profil enseignant encore en attente n'est proposé que s'il est
            # le seul : sinon la connexion choisit parmi les profils actifs.
            actifs = [u for u in candidats if getattr(u, "profile", None) and u.profile.is_active]
            if actifs and compte_id is None:
                candidats = actifs
            if compte_id is not None:
                user = next((u for u in candidats if u.pk == compte_id), None)
            elif len(candidats) == 1:
                user = candidats[0]
            elif len(candidats) > 1:
                from apps.accounts.comptes_lies import resume_compte

                data["comptes"] = [resume_compte(u) for u in candidats]
                return data

        if user is None:
            raise serializers.ValidationError("Identifiants incorrects.")

        if not user.profile.is_active:
            raise serializers.ValidationError("Compte non activé.")

        data["user"] = user
        return data


class EnseignantSerializer(serializers.ModelSerializer):
    user = UserSerializer()
    avatar = serializers.SerializerMethodField()

    class Meta:
        model = Profile
        fields = ["id", "user", "user_type", "avatar"]

    def get_avatar(self, obj):
        # Même motif que `ProfilDetailSerializer.get_avatar` (règle 1) —
        # utilisé notamment par `CoursSerializer.enseignant_principal`
        # (carte enseignant d'un cours, jamais de photo réelle avant ce
        # ticket, initiales seules).
        if obj.avatar:
            request = self.context.get("request")
            return request.build_absolute_uri(obj.avatar.url) if request else obj.avatar.url
        return None


class EnseignantCadreLightSerializer(serializers.ModelSerializer):
    user = UserSerializer()

    class Meta:
        model = Profile
        fields = ["id", "user", "user_type"]


class ProfilDetailSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    avatar = serializers.SerializerMethodField()

    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Profile
        fields = [
            "id",
            "user",
            "user_type",
            "first_name",
            "last_name",
            "email",
            "username",
            "phone",
            "date_naissance",
            "bio",
            "ville",
            "ecole",
            "cursus",
            "sub_cursus",
            "niveau",
            "filiere",
            "licence",
            "is_active",
            "avatar",
        ]

    def get_avatar(self, obj):
        if obj.avatar:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.avatar.url)
            return obj.avatar.url
        return None
