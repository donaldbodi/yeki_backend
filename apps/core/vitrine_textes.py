"""
Textes du site vitrine (yekigroupe.com), en français et en anglais.

Choix de la langue : paramètre `?lang=fr|en` (mémorisé dans un cookie),
sinon le cookie, sinon la langue du navigateur. Yéki vise une audience
internationale : aucun texte ne réserve l'application à un pays ou à une
langue.
"""

LANGUES = ("fr", "en")

TEXTES = {
    "fr": {
        "titre_page": "Yéki — Le réseau social éducatif · Yéki Groupe",
        "description": (
            "Yéki (Yéki Groupe) est le réseau social éducatif : cours, devoirs corrigés, prépa "
            "examens et concours, olympiades, forum d'entraide, répétiteurs et Yéki IA. "
            "Sur Android, iOS, ordinateur et le web."
        ),
        "og_titre": "Yéki — Le réseau social éducatif",
        "og_description": "Cours, devoirs corrigés, prépa concours, olympiades et entraide : apprenez avec Yéki, partout.",
        "saut": "Aller au contenu",
        "nav_entreprise": "L'entreprise",
        "nav_produits": "Nos produits",
        "nav_telecharger": "Télécharger",
        "nav_faq": "FAQ",
        "ouvrir_web": "Ouvrir Yéki Web",
        "telecharger": "Télécharger",
        "menu": "Ouvrir le menu",
        "langue": "Langue",
        "heros_pastille": "Yéki Groupe · La réussite, ensemble",
        "heros_titre_1": "Le",
        "heros_titre_degrade": "réseau social éducatif",
        "heros_titre_2": "qui fait réussir.",
        "heros_sous": (
            "Cours, devoirs corrigés, prépa concours, olympiades et entraide entre élèves et "
            "enseignants : avec <strong>Yéki</strong>, toute l'école tient dans votre poche."
        ),
        "heros_cta_defaut": "Télécharger Yéki",
        "heros_cta_android": "Télécharger pour Android",
        "heros_cta_ios": "Télécharger pour iPhone",
        "heros_cta_desktop": "Télécharger pour ordinateur",
        "heros_garanties": ["Inscription gratuite", "Android · iOS · Ordinateur · Web", "Un seul compte partout"],
        "defilant": [
            "Cours vidéo & PDF", "Devoirs corrigés", "Prépa examens & concours", "Olympiades",
            "Forum d'entraide", "PicVoice", "Répétiteurs", "Yéki IA", "Portefeuille Yéki",
        ],
        "ent_surtitre": "L'entreprise",
        "ent_titre": "Yéki Groupe : rendre la réussite accessible à tous.",
        "ent_texte": (
            "Yéki Groupe est une entreprise de technologies éducatives. Nous réunissons élèves, "
            "étudiants, enseignants et établissements dans un même espace — <strong>Yéki</strong>, "
            "le réseau social éducatif — pour apprendre mieux, ensemble, où que l'on soit."
        ),
        "valeurs": [
            ("Notre mission", "Offrir à chaque apprenant des cours de qualité, un suivi réel et des enseignants qui répondent."),
            ("Notre approche", "Apprendre est plus efficace à plusieurs : questions, corrections, défis et classements font progresser chacun."),
            ("Notre engagement", "Des contenus adaptés aux programmes de chaque pays, légers pour les connexions modestes, payables simplement."),
        ],
        "prod_surtitre": "Nos produits",
        "prod_titre": "Un écosystème complet pour apprendre, enseigner et réussir.",
        "produits_vitrine": [
            ("app_lecon.jpg", "Yéki Cours", "Des parcours structurés en modules et leçons — vidéos, PDF, exercices et devoirs corrigés par de vrais enseignants, avec un suivi de progression en temps réel.", ["Primaire, secondaire, supérieur", "Formations en ligne et en présentiel", "Forfaits mois, cycle ou année"]),
            ("app_forum_detail.jpg", "Yéki Forum & PicVoice", "Le cœur du réseau social éducatif : posez une question depuis votre leçon, expliquez une photo à voix haute avec PicVoice, un enseignant ou un camarade vous répond.", ["Questions avec photo, audio ou PicVoice", "Réponses des enseignants", "Notifications instantanées"]),
            ("app_olymp.jpg", "Yéki Olympiades", "Des compétitions académiques avec classement : mesurez-vous aux meilleurs, en toute équité grâce à l'anti-triche.", ["Épreuves chronométrées", "Classements en direct", "Anti-triche intégré"]),
            ("app_ia.jpg", "Yéki IA", "Un assistant intelligent dans chaque cours pour réexpliquer une notion, à toute heure, en s'appuyant sur le contenu du cours.", ["Disponible 24 h/24", "Basé sur vos leçons", "Payé à l'usage, selon la longueur"]),
        ],
        "produits_mini": [
            ("Yéki Prépa", "Examens nationaux, concours des grandes écoles : épreuves dans les conditions du jour J."),
            ("Yéki Répétiteurs", "Trouvez un répétiteur qualifié près de chez vous, par matière et par ville."),
            ("Yéki Enseignants", "Créez vos départements, publiez vos cours, corrigez et suivez vos classes."),
        ],
        "web_surtitre": "Yéki Web",
        "web_titre": "Pas envie d'installer ?",
        "web_titre_or": "Un clic suffit.",
        "web_texte": "Retrouvez Yéki directement dans votre navigateur, sur ordinateur, tablette ou téléphone, avec le même compte.",
        "web_cta": "Ouvrir Yéki Web →",
        "tel_surtitre": "Télécharger",
        "tel_titre": "Yéki sur tous vos appareils.",
        "tel_texte": "Votre appareil est détecté automatiquement. Un seul compte pour toutes les versions.",
        "tel_recommande": "Recommandé pour votre appareil",
        "tel_bientot": "Bientôt disponible",
        "tel_bientot_message": "Cette version arrive bientôt. En attendant, utilisez Yéki Web ou l'application Android.",
        "tel_version": "Version",
        "plateformes": {
            "android": ("Android", "Android 6.0 et plus", "Télécharger l'APK"),
            "ios": ("iPhone & iPad", "iOS", "Télécharger"),
            "desktop": ("Ordinateur", "Windows, macOS, Linux", "Télécharger"),
            "web": ("Web", "Tous les navigateurs", "Ouvrir Yéki Web"),
        },
        "etapes_surtitre": "Démarrer",
        "etapes_titre": "Prêt en trois étapes.",
        "etapes": [
            ("Installez ou ouvrez Yéki", "Téléchargez l'application pour votre appareil, ou ouvrez Yéki Web en un clic."),
            ("Créez votre compte", "Choisissez votre niveau, vos cours ou votre concours."),
            ("Apprenez et progressez", "Suivez vos leçons, rendez vos devoirs, posez vos questions."),
        ],
        "faq_surtitre": "Questions fréquentes",
        "faq_titre": "Tout savoir sur Yéki.",
        "faq": [
            ("Qu'est-ce que Yéki ?", "Yéki est le réseau social éducatif conçu par Yéki Groupe : on y suit des cours, on rend ses devoirs, on prépare ses examens et concours, on participe aux olympiades et on s'entraide sur le forum."),
            ("Yéki est-il gratuit ?", "L'inscription et l'application sont gratuites. Des forfaits (mois, cycle ou année) débloquent l'ensemble des cours d'un département."),
            ("Sur quels appareils utiliser Yéki ?", "Sur Android, sur le web depuis n'importe quel navigateur, et bientôt sur iPhone et sur ordinateur — toujours avec le même compte."),
            ("En quelles langues ?", "Le site et l'application sont disponibles en français et en anglais."),
        ],
        "appel_titre": "Rejoignez Yéki dès aujourd'hui.",
        "appel_texte": "Le réseau social éducatif qui fait réussir.",
        "pied_texte": "Yéki, le réseau social éducatif, est un produit de Yéki Groupe.",
        "pied_produits": "Produits",
        "pied_acces": "Accès",
        "pied_contact": "Contact",
        "pied_conditions": "Terms of use (French)",
        "pied_confidentialite": "Privacy policy (French)",
        "pied_conditions": "Conditions d'utilisation",
        "pied_confidentialite": "Confidentialité",
        "pied_bas": "Yéki Groupe · Apprendre ensemble, partout",
        "capture_alt": "Capture d'écran de l'application Yéki",
        "fermer": "Fermer",
    },
    "en": {
        "titre_page": "Yéki — The educational social network · Yéki Groupe",
        "description": (
            "Yéki (by Yéki Groupe) is the educational social network: courses, graded homework, "
            "exam and entrance-exam prep, olympiads, a help forum, tutors and Yéki AI. "
            "On Android, iOS, desktop and the web."
        ),
        "og_titre": "Yéki — The educational social network",
        "og_description": "Courses, graded homework, exam prep, olympiads and peer help: learn with Yéki, anywhere.",
        "saut": "Skip to content",
        "nav_entreprise": "Company",
        "nav_produits": "Products",
        "nav_telecharger": "Download",
        "nav_faq": "FAQ",
        "ouvrir_web": "Open Yéki Web",
        "telecharger": "Download",
        "menu": "Open menu",
        "langue": "Language",
        "heros_pastille": "Yéki Groupe · Succeed together",
        "heros_titre_1": "The",
        "heros_titre_degrade": "educational social network",
        "heros_titre_2": "that helps you succeed.",
        "heros_sous": (
            "Courses, graded homework, exam prep, olympiads and help between students and "
            "teachers: with <strong>Yéki</strong>, your whole school fits in your pocket."
        ),
        "heros_cta_defaut": "Download Yéki",
        "heros_cta_android": "Download for Android",
        "heros_cta_ios": "Download for iPhone",
        "heros_cta_desktop": "Download for desktop",
        "heros_garanties": ["Free sign-up", "Android · iOS · Desktop · Web", "One account everywhere"],
        "defilant": [
            "Video & PDF courses", "Graded homework", "Exam & entrance-exam prep", "Olympiads",
            "Help forum", "PicVoice", "Tutors", "Yéki AI", "Yéki Wallet",
        ],
        "ent_surtitre": "The company",
        "ent_titre": "Yéki Groupe: making success accessible to everyone.",
        "ent_texte": (
            "Yéki Groupe is an education technology company. We bring students, teachers and "
            "schools together in one place — <strong>Yéki</strong>, the educational social "
            "network — to learn better, together, wherever they are."
        ),
        "valeurs": [
            ("Our mission", "Give every learner quality courses, real follow-up and teachers who answer."),
            ("Our approach", "Learning works better together: questions, corrections, challenges and rankings help everyone progress."),
            ("Our commitment", "Content adapted to each country's curriculum, light on modest connections, easy to pay for."),
        ],
        "prod_surtitre": "Our products",
        "prod_titre": "A complete ecosystem to learn, teach and succeed.",
        "produits_vitrine": [
            ("app_lecon.jpg", "Yéki Courses", "Structured paths of modules and lessons — videos, PDFs, exercises and homework graded by real teachers, with real-time progress tracking.", ["Primary, secondary, higher education", "Online and in-person programmes", "Monthly, cycle or yearly plans"]),
            ("app_forum_detail.jpg", "Yéki Forum & PicVoice", "The heart of the educational social network: ask a question from your lesson, explain a photo out loud with PicVoice, and a teacher or classmate answers.", ["Questions with photo, audio or PicVoice", "Answers from teachers", "Instant notifications"]),
            ("app_olymp.jpg", "Yéki Olympiads", "Academic competitions with rankings: compete with the best, fairly, thanks to built-in anti-cheating.", ["Timed tests", "Live rankings", "Built-in anti-cheating"]),
            ("app_ia.jpg", "Yéki AI", "A smart assistant in every course to explain a concept again, at any time, based on the course content.", ["Available 24/7", "Based on your lessons", "Pay per use, by length"]),
        ],
        "produits_mini": [
            ("Yéki Prep", "National exams and entrance exams: tests in real exam conditions."),
            ("Yéki Tutors", "Find a qualified tutor near you, by subject and city."),
            ("Yéki for Teachers", "Create departments, publish courses, grade and follow your classes."),
        ],
        "web_surtitre": "Yéki Web",
        "web_titre": "Don't want to install anything?",
        "web_titre_or": "One click is enough.",
        "web_texte": "Use Yéki right in your browser, on a computer, tablet or phone, with the same account.",
        "web_cta": "Open Yéki Web →",
        "tel_surtitre": "Download",
        "tel_titre": "Yéki on all your devices.",
        "tel_texte": "Your device is detected automatically. One account for every version.",
        "tel_recommande": "Recommended for your device",
        "tel_bientot": "Coming soon",
        "tel_bientot_message": "This version is coming soon. Meanwhile, use Yéki Web or the Android app.",
        "tel_version": "Version",
        "plateformes": {
            "android": ("Android", "Android 6.0 and later", "Download the APK"),
            "ios": ("iPhone & iPad", "iOS", "Download"),
            "desktop": ("Desktop", "Windows, macOS, Linux", "Download"),
            "web": ("Web", "Any browser", "Open Yéki Web"),
        },
        "etapes_surtitre": "Get started",
        "etapes_titre": "Ready in three steps.",
        "etapes": [
            ("Install or open Yéki", "Download the app for your device, or open Yéki Web in one click."),
            ("Create your account", "Choose your level, your courses or your exam."),
            ("Learn and progress", "Follow your lessons, hand in homework, ask your questions."),
        ],
        "faq_surtitre": "FAQ",
        "faq_titre": "Everything about Yéki.",
        "faq": [
            ("What is Yéki?", "Yéki is the educational social network built by Yéki Groupe: follow courses, hand in homework, prepare for exams, take part in olympiads and help each other on the forum."),
            ("Is Yéki free?", "Sign-up and the app are free. Plans (monthly, cycle or yearly) unlock all the courses of a department."),
            ("Which devices can I use?", "Android, the web from any browser, and soon iPhone and desktop — always with the same account."),
            ("Which languages?", "The website and the app are available in English and French."),
        ],
        "appel_titre": "Join Yéki today.",
        "appel_texte": "The educational social network that helps you succeed.",
        "pied_texte": "Yéki, the educational social network, is a product of Yéki Groupe.",
        "pied_produits": "Products",
        "pied_acces": "Access",
        "pied_contact": "Contact",
        "pied_bas": "Yéki Groupe · Learn together, anywhere",
        "capture_alt": "Screenshot of the Yéki app",
        "fermer": "Close",
    },
}


def langue_de(request) -> str:
    demandee = (request.GET.get("lang") or "").lower()[:2]
    if demandee in LANGUES:
        return demandee
    cookie = (request.COOKIES.get("yeki_lang") or "").lower()[:2]
    if cookie in LANGUES:
        return cookie
    accepte = (request.META.get("HTTP_ACCEPT_LANGUAGE") or "").lower()
    return "en" if accepte.startswith("en") else "fr"
