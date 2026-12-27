# ruff: noqa
# Script hors application (non importé) : reproduit la construction de
# ecoles_cameroun.json ; gardé tel quel pour la traçabilité.
# Construit ecoles_cameroun.json à partir d’un extrait OpenStreetMap du Cameroun
# (Overpass : amenity=school|college|university avec un nom, régions et
# départements admin_level 4 et 6, localités place=*) + ecoles_officielles.json.
# Les fichiers d’entrée sont montés dans /b (exécution : python construire_ecoles.py).
# Les noms viennent tels quels d’OpenStreetMap : seul le tri secondaire /
# supérieur, le statut public/privé (déduit du nom) et la localité la plus
# proche sont calculés. Données © contributeurs OpenStreetMap, licence ODbL.
import json, re, unicodedata, math, collections, sys
def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii","ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+"," ",s).strip()
els = json.load(open('/b/osm_cm.json',encoding='utf-8'))['elements']
def zones(path):
    m = {}; cur=None
    for e in json.load(open(path,encoding='utf-8'))['elements']:
        if e['type']=='area': cur=e['tags'].get('name:fr') or e['tags'].get('name')
        else: m[(e['type'],e['id'])]=cur
    return m
reg, dep = zones('/b/zones4.json'), zones('/b/zones6.json')
places = [(p['lat'],p['lon'],p['tags']['name'],p['tags']['place']) for p in json.load(open('/b/places.json',encoding='utf-8'))['elements']]
# grille pour la recherche du lieu le plus proche
grille = collections.defaultdict(list)
for p in places: grille[(int(p[0]*10),int(p[1]*10))].append(p)
def proche(lat,lon):
    best=None; bd=1e9; bv=None; bdv=1e9
    for dx in (-2,-1,0,1,2):
        for dy in (-2,-1,0,1,2):
            for p in grille[(int(lat*10)+dx,int(lon*10)+dy)]:
                d=(p[0]-lat)**2+((p[1]-lon)*math.cos(math.radians(lat)))**2
                if p[3] in ("city","town"):
                    if d<bd: bd=d; best=p
                elif p[3]=="village" and d<bdv: bdv=d; bv=p
    if best and bd < 0.12**2: return best[2]
    return bv[2] if bv else (best[2] if best else "")
EXCLU = re.compile(r"\b(primaire|primary|maternelle|maternel|nursery|creche|kindergarten|jardin d enfants|ecole publique|ecoles publiques|ep|epm|epb|epl|eplb|empb|epmb|epc|gs|gps|gbps|government school|govt school|gov t school|governement school|government bilingual school|gbs|gsb|preschool|pre school|garderie|auto ecole|driving|coranique|koranique|ecole coranique|alphabetisation|cours du soir|primary school)\b")
SUP = re.compile(r"\b(universite|university|ecole normale superieure|ens|ensp|enset|enstp|iut|institut universitaire|institut superieur|institut superieure|superieure|higher institute|higher teacher|ecole superieure|ecole nationale superieure|ecole nationale|polytechnique|polytechnic|enieg|eniet|enam|iric|issea|essec|esstic|fmsb|institut africain d informatique|iai|ists|siantou|ndi samba|isma|iug|istama|cenajes|mines)\b")
SEC = re.compile(r"\b(lycee|lyce|college|colleges|collge|polyvalent|1er et 2nd cycle|second cycle|ces|c e s|cetic|setic|ceti|ceg|ceget|cet|high school|ghs|gbhs|gths|gtc|gss|bhs|secondary|comprehensive|grammar|seminaire|seminary|petit seminaire|institut polyvalent|enseignement secondaire|secondaire)\b")
PUB = re.compile(r"^(lycee|lyce|ces|c e s|cetic|ceti|ceg|cet|government|governement|govt|gov t|ghs|gbhs|gths|gtc|gss|ens|ensp|enset|iut|enieg|eniet|enam|faculte|faculty|ecole normale|ecole nationale|universite de|universite d|university of)\b")
PRIV = re.compile(r"\b(prive|privee|private|catholique|catholic|protestant|presbyterian|presbytarian|baptist|cbc|islamique|islamic|adventiste|evangelique|saint|st|sainte|complexe|groupe scolaire|institut|institute|fondation|foundation|bilingual college|comprehensive college)\b")
sortie={}; ignores=collections.Counter()
for e in els:
    t=e['tags']; nom=re.sub(r"\s+"," ",t['name']).strip(); n=norm(nom)
    if len(n)<5 or len(n.split())<2: ignores['court']+=1; continue
    if t.get('isced:level') in ('0','1'): ignores['isced']+=1; continue
    cat=None
    if SUP.search(n) or t['amenity']=='university': cat='superieur'
    elif SEC.search(n): cat='secondaire'
    if re.search(r"\b(block|bloc|salle|amphi|amphitheatre|batiment|building|association|restaurant|bibliotheque|library|hall|laboratoire|labo|lab|toilettes?|parking|cite|residence|hostel|student|students|etudiants?|rectorat|administration|annexe|department|departement|faculte|faculty|facultes|faculties|chapelle|clinic|clinique|hopital|hospital|stade|terrain|cantine|dortoir|guichet)\b", n): ignores["batiment"]+=1; continue
    if cat is None or (EXCLU.search(n) and not SEC.search(n) and cat!='superieur'):
        ignores['non classe' if cat is None else 'primaire']+=1; continue
    if cat=='secondaire' and re.search(r"\b(primaire|primary|nursery|maternelle)\b",n) and not re.search(r"\b(lycee|college|ces|secondary|high)\b",n):
        ignores['primaire']+=1; continue
    op=t.get('operator:type','')
    statut = 'public' if op in ('public','government') else 'prive' if op in ('private','religious','community','ngo') else ('public' if PUB.search(n) and not PRIV.search(n) or PUB.search(n) and n.startswith(('lycee','government','ces ','cetic','universite de','university of')) else 'prive' if PRIV.search(n) or n.startswith(('college','collge')) else '')
    lat = e.get('lat') or e.get('center',{}).get('lat'); lon = e.get('lon') or e.get('center',{}).get('lon')
    ville = t.get('addr:city') or (proche(lat,lon) if lat else '')
    k=(e['type'],e['id'])
    cle=(n, norm(dep.get(k) or ville))
    if cle in sortie: ignores['doublon']+=1; continue
    sortie[cle]=dict(nom=nom, categorie=cat, statut=statut, ville=ville, departement=dep.get(k) or '', region=reg.get(k) or '', osm=f"{e['type'][0]}{e['id']}")
EXCL=set(l.strip() for l in open("/b/exclus.txt",encoding="utf-8") if l.strip())
sortie={k:v for k,v in sortie.items() if v["nom"] not in EXCL}
def region(r): return re.sub(r"^R[ée]gion (du |de l'|de la |des )", "", r).strip()
for v in sortie.values(): v["region"]=region(v["region"]); v["source"]="osm"; v["ville"]=v["ville"].replace("_"," ").strip()
OFF=json.load(open("/b/officiel.json",encoding="utf-8"))
for o in OFF:
    cle=(norm(o["nom"]), norm(o["departement"]))
    o.setdefault("osm",""); o["source"]="officiel"
    sortie[cle]=o
res=sorted(sortie.values(), key=lambda x:(x['categorie'],norm(x['nom'])))
print(len(res), collections.Counter(r['categorie'] for r in res), collections.Counter((r['categorie'],r['statut']) for r in res), ignores, file=sys.stderr)
print(collections.Counter(r['region'] for r in res), file=sys.stderr)
json.dump([{k:r[k] for k in ("nom","categorie","statut","ville","departement","region","source","osm")} for r in res], open('/b/ecoles.json','w',encoding='utf-8'), ensure_ascii=False, separators=(",",":"))
if len(sys.argv)>1:
    import random; random.seed(int(sys.argv[1]))
    for r in random.sample(res,60): print(r['categorie'][:3], r['statut'] or '-', '|', r['nom'],'|',r['ville'],'|',r['departement'],'|',r['region'])
if len(sys.argv)>2:
    for e in els:
        n=norm(e['tags']['name'])
        if not EXCLU.search(n) and not SEC.search(n) and not SUP.search(n) and not n.startswith('ecole') and len(n.split())>1: print('NC|',e['tags']['amenity'],'|',e['tags']['name'])
