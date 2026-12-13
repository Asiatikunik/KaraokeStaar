"""Génération des sous-titres karaoké au format ASS (rendus par libass dans FFmpeg).

Principe d'affichage (classique des karaokés) :
- deux emplacements (haut / bas) utilisés en alternance ;
- pendant qu'on chante la ligne du haut, la suivante est déjà affichée en bas ;
- la balise \\kf remplit chaque mot progressivement (couleur « chantée ») ;
- après un long silence, un décompte ● ● ● annonce la reprise.
"""
from __future__ import annotations

HAUT, BAS = 0, 1


def couleur_ass(hexa: str, alpha: int = 0) -> str:
    h = hexa.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def temps_ass(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def echapper(texte: str) -> str:
    return texte.replace("\\", "/").replace("{", "(").replace("}", ")")


def _longueur(mots: list[dict]) -> int:
    return len(" ".join(m["texte"] for m in mots))


def couper(mots: list[dict], max_car: int) -> list[list[dict]]:
    """Coupe une ligne trop longue en morceaux équilibrés, à une frontière de mot."""
    if len(mots) <= 1 or _longueur(mots) <= max_car:
        return [mots]
    k = min(range(1, len(mots)), key=lambda i: max(_longueur(mots[:i]), _longueur(mots[i:])))
    return couper(mots[:k], max_car) + couper(mots[k:], max_car)


def lignes_affichage(doc: dict, max_car: int) -> list[list[dict]]:
    dec = float(doc.get("decalage", 0.0) or 0.0)
    res = []
    for ligne in doc["lignes"]:
        mots = [{"texte": m["texte"], "debut": float(m["debut"]) + dec, "fin": float(m["fin"]) + dec}
                for m in ligne["mots"]]
        res.extend(couper(mots, max_car))
    return res


def calendrier(lignes: list[list[dict]], st: dict, titre_affiche: bool) -> list[dict]:
    """Calcule, pour chaque ligne, son emplacement et ses instants d'apparition/disparition."""
    seuil, anticip, maintien = st["seuil_decompte"], st["anticipation_max"], st["maintien"]
    plan = []
    for i, mots in enumerate(lignes):
        debut, fin = mots[0]["debut"], mots[-1]["fin"]
        pause = debut - (lignes[i - 1][-1]["fin"] if i else 0.0)
        nouveau_bloc = i == 0 or pause >= seuil
        if nouveau_bloc:
            slot = HAUT
            marge = min(anticip, 3.5 if (i == 0 and titre_affiche) else 4.0,
                        max(0.5, pause - (maintien if i else 0) - 0.1))
            app = max(0.0, debut - marge)
        else:
            slot = 1 - plan[i - 1]["slot"]
            app = max(debut - anticip, plan[i - 1]["app"])
            if i >= 2 and plan[i - 2]["slot"] == slot:
                # L'emplacement se libère dès que la ligne i-2 est chantée
                app = max(app, plan[i - 2]["fin"] + 0.1)
        app = min(app, debut)
        plan.append({"slot": slot, "app": app, "debut": debut, "fin": fin,
                     "disp": fin + maintien, "nouveau_bloc": nouveau_bloc, "pause": pause})
    # Une ligne disparaît au plus tard quand la ligne suivante du même emplacement apparaît
    # (après un long silence, la marge d'apparition garantit déjà l'absence de chevauchement)
    for i in range(len(plan) - 2):
        if plan[i + 2]["slot"] == plan[i]["slot"]:
            plan[i]["disp"] = max(plan[i]["fin"], min(plan[i]["disp"], plan[i + 2]["app"]))
    return plan


def texte_karaoke(mots: list[dict], app: float) -> str:
    """Construit « {\\k..}{\\kf..}mot{\\k..} {\\kf..}mot ... » en centisecondes cumulées."""
    def c(t):
        return int(round((t - app) * 100))
    morceaux = []
    curseur = 0
    for j, m in enumerate(mots):
        d, f = max(c(m["debut"]), curseur), max(c(m["fin"]), curseur)
        if d > curseur:
            morceaux.append(f"{{\\k{d - curseur}}}" + (" " if j else ""))
        elif j:
            morceaux.append(" ")
        morceaux.append(f"{{\\kf{max(1, f - d)}}}{echapper(m['texte'])}")
        curseur = d + max(1, f - d)
    return "".join(morceaux)


def generer(doc: dict, st: dict, video: dict, titre: str, etiquette_ton: str = "") -> str:
    W, H = video["largeur"], video["hauteur"]
    lignes = lignes_affichage(doc, st["max_caracteres"])
    titre_affiche = bool(st.get("afficher_titre")) and lignes and lignes[0][0]["debut"] >= 6.0
    plan = calendrier(lignes, st, bool(titre_affiche))
    gras = -1 if st.get("gras", True) else 0
    t = st["taille"]
    y_slot = {HAUT: int(H * 0.44), BAS: int(H * 0.44) + int(t * 1.6)}
    y_decompte = y_slot[HAUT] - int(t * 1.3)

    def style(nom, taille, prim, sec):
        return (f"Style: {nom},{st['police']},{taille},{prim},{sec},{couleur_ass(st['couleur_contour'])},"
                f"{couleur_ass('#000000', 0x80)},{gras},0,0,0,100,100,0,0,1,{st['contour']},{st['ombre']},"
                f"5,40,40,40,1")

    chantee, texte = couleur_ass(st["couleur_chantee"]), couleur_ass(st["couleur_texte"])
    sortie = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        # PrimaryColour = partie chantée, SecondaryColour = partie pas encore chantée
        style("Paroles", t, chantee, texte),
        style("Info", int(t * 0.55), texte, texte),
        style("Titre", int(t * 1.15), chantee, chantee),
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def ev(debut, fin, style_, txt, couche=0):
        sortie.append(f"Dialogue: {couche},{temps_ass(debut)},{temps_ass(fin)},{style_},,0,0,0,,{txt}")

    if titre_affiche:
        fin_titre = lignes[0][0]["debut"] - 4.0
        if fin_titre - 0.5 >= 1.5:
            ev(0.5, fin_titre, "Titre", f"{{\\an5\\pos({W // 2},{H // 2})\\fad(400,400)}}{echapper(titre)}")

    for mots, p in zip(lignes, plan):
        pos = f"{{\\an5\\pos({W // 2},{y_slot[p['slot']]})}}"
        ev(p["app"], p["disp"], "Paroles", pos + texte_karaoke(mots, p["app"]), couche=1)
        if p["nouveau_bloc"] and p["debut"] >= 3.2 and p["pause"] >= st["seuil_decompte"]:
            for k, points in ((3, "● ● ●"), (2, "● ●"), (1, "●")):
                ev(p["debut"] - k, p["debut"] - k + 1, "Info",
                   f"{{\\an5\\pos({W // 2},{y_decompte})\\c{chantee}}}{points}")

    if etiquette_ton and st.get("afficher_ton", True):
        duree = doc.get("duree") or (lignes[-1][-1]["fin"] + 5 if lignes else 5)
        ev(0, duree, "Info", f"{{\\an9\\pos({W - 40},30)\\alpha&H40&}}{echapper(etiquette_ton)}")
    return "\n".join(sortie) + "\n"
