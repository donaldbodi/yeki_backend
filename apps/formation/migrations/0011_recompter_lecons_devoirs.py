"""Recalcule les compteurs de leçons et de devoirs de chaque cours : ils
étaient tenus à la main (leçons) ou jamais (devoirs). Ils sont désormais
recalculés par des signaux (apps/formation/signals.py)."""

from django.db import migrations
from django.db.models import Count


def recompter(apps, schema_editor):
    Cours = apps.get_model("formation", "Cours")
    Lecon = apps.get_model("formation", "Lecon")
    Devoir = apps.get_model("evaluation", "Devoir")
    lecons = dict(Lecon.objects.values("cours_id").annotate(n=Count("pk")).values_list("cours_id", "n"))
    devoirs = dict(Devoir.objects.values("cours_lie_id").annotate(n=Count("pk")).values_list("cours_lie_id", "n"))
    for cours in Cours.objects.all().only("pk", "nb_lecons", "nb_devoirs"):
        nb_l, nb_d = lecons.get(cours.pk, 0), devoirs.get(cours.pk, 0)
        if (cours.nb_lecons, cours.nb_devoirs) != (nb_l, nb_d):
            Cours.objects.filter(pk=cours.pk).update(nb_lecons=nb_l, nb_devoirs=nb_d)


class Migration(migrations.Migration):

    dependencies = [
        ("formation", "0010_palette_20_couleurs"),
        ("evaluation", "0015_alter_choix_texte_alter_choixreponse_texte"),
    ]

    operations = [migrations.RunPython(recompter, migrations.RunPython.noop)]
