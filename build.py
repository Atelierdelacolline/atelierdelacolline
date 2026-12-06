#!/usr/bin/env python3
"""
Generateur de site statique multi-pages - Atelier de la Colline
Lit automatiquement les fichiers dans Texte/, Couleur/ et Typo/
et genere les pages HTML completes (SEO-ready) + sitemap.xml + 404.html.

Utilisation :
  python build.py                  -> genere le site a la racine (double-clic ou VS Code Live Server)
  python build.py --pause          -> genere le site puis attend Entree (ideal pour raccourci Windows)
  python build.py --output _site   -> genere un dossier publie propre sans exposer Texte/ ni Couleur/ (GitHub Actions)
"""

import argparse
import datetime
import html as html_lib
import json
import os
import re
import sys
import shutil
import unicodedata
import urllib.parse
from pathlib import Path

SITE_URL = "https://atelierdelacolline.fr"


def esc(text: str) -> str:
    return html_lib.escape(str(text or ""), quote=True)


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text or "").lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"[^\w\-]+", "", text)
    text = re.sub(r"\-\-+", "-", text)
    return text.strip("-")


def read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def normalize_key(text: str) -> str:
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text.lower().strip()


# ==================== PARSEURS DE CONFIGURATION ====================

def parse_colors(root: Path) -> dict:
    text = read_text(root / "Couleur" / "couleur.txt")
    vars_css = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        name, raw_val = line.split(":", 1)
        name = name.strip().lower()
        val = re.sub(r"\s+", "", raw_val.strip())
        if re.fullmatch(r"[0-9A-Fa-f]{3,6}", val):
            val = "#" + val
        if not val:
            continue
        if "cadre" in name:
            vars_css["--color-cadre"] = val
        elif "action" in name:
            vars_css["--color-action"] = val
        elif "fond" in name:
            vars_css["--color-fond"] = val
        elif "texte" in name:
            vars_css["--color-texte"] = val
        elif "titre" in name:
            vars_css["--color-titre"] = val
    return vars_css


def parse_typo(root: Path) -> dict:
    text = read_text(root / "Typo" / "recap_typo.txt")
    if not text:
        return {}

    fixed = re.sub(r"\r?\n\s*:", " :", text)
    fixed = re.sub(r":\s*\r?\n\s*", " : ", fixed)

    mappings = {
        "menu principal": "nav",
        "bloc contact": "contact",
        "reseaux sociaux": "social",
        "texte philosophie": "slogan-philo",
        "texte projets": "slogan-projets",
        "titre page": "page-title",
        "en-tetes de section": "section-header",
        "sous-titres de projet": "project-sub",
        "points cles": "key-points",
        "corps de texte": "body-text",
        "nom du membre": "team-name",
        "biographie": "cv",
        "copyright": "copyright",
        "categorie fiche": "card-label",
        "texte fiche": "card-value",
        "tri projets": "sort-bar",
        "trie projets": "sort-bar",
        "bouton retour": "btn-retour",
    }

    def parse_weight(val: str) -> str:
        low = val.lower()
        if "light" in low:
            return "300"
        if "bold" in low:
            return "700"
        if "black" in low:
            return "900"
        return "400"

    vars_css = {}
    current_prefix = None

    for line in fixed.splitlines():
        if not line.strip():
            continue
        clean = normalize_key(line)
        is_header = False
        is_prop = False

        for key, prefix in mappings.items():
            if key in clean:
                current_prefix = prefix
                is_header = True
                break

        if "en-tetes (n°, titre...)" in clean or "en-tetes (n, titre...)" in clean:
            current_prefix = "table-header"
            is_header = True
        elif "cellules classiques" in clean:
            current_prefix = "table-cell"
            is_header = True
        elif "titres du tableau" in clean:
            current_prefix = "table-title"
            is_header = True

        if clean.startswith(("-", "police", "taille", "style")):
            is_prop = True

        if not is_header and not is_prop:
            current_prefix = None

        if current_prefix and is_prop and ":" in line:
            if clean.startswith(("- police", "police")):
                val = line.split(":", 1)[1].strip()
                font_name = val.split()[0].replace("'", "").replace('"', "") if val else "Lato"
                weight = parse_weight(val)
                if current_prefix.startswith("table-"):
                    vars_css["--font-table"] = f"'{font_name}', sans-serif"
                    if current_prefix in ("table-header", "table-title"):
                        vars_css["--weight-table-bold"] = weight
                    else:
                        vars_css["--weight-table"] = weight
                else:
                    vars_css[f"--font-{current_prefix}"] = f"'{font_name}', sans-serif"
                    vars_css[f"--weight-{current_prefix}"] = weight
            elif clean.startswith(("- taille", "taille")):
                m = re.search(r"[\d.]+rem", clean)
                if m:
                    target = "table" if current_prefix.startswith("table-") else current_prefix
                    vars_css[f"--size-{target}"] = m.group(0)
            elif clean.startswith(("- style", "style")):
                target = "table" if current_prefix.startswith("table-") else current_prefix
                vars_css[f"--transform-{target}"] = "uppercase" if "majuscule" in clean else "none"
                vars_css[f"--style-{target}"] = "italic" if "italique" in clean else "normal"

    return vars_css


def parse_seo(root: Path) -> dict:
    defaults = {
        "general": {
            "title": "Atelier de la Colline | Agence d'architecture Paris 19e",
            "desc": "Atelier de la Colline, agence d'architecture à Paris 19e : rénovation d'appartement, extension, surélévation et copropriété.",
            "keys": "agence d'architecture paris 19e, architecte rénovation appartement paris, extension maison, surélévation, architecte copropriété, mission complète architecte, maîtrise d'œuvre travaux, architecte bordeaux, architecte normandie",
            "h1": "Atelier de la Colline – Agence d'architecture à Paris 19e",
            "ogTitle": "Atelier de la Colline | Agence d'architecture Paris 19e",
            "ogDesc": "Rénovation d'appartement, extension de maison, surélévation et copropriété à Paris 19e, Bordeaux et Normandie, de l'esquisse au chantier.",
            "ogImage": f"{SITE_URL}/Images/Couverture/1.webp",
        },
        "projets": {},
        "colline": {},
        "missions": {
            "title": "Missions | Atelier de la Colline – Architectes Paris 19e",
            "desc": "Découvrez nos missions d'architecture : visite-conseil, étude de faisabilité, permis de construire et suivi de chantier en mission complète à Paris 19e.",
            "keys": "",
            "h1": "Missions d'architecture – Atelier de la Colline",
            "ogTitle": "Missions | Atelier de la Colline – Architectes Paris 19e",
            "ogDesc": "De l'étude de faisabilité et de l'esquisse jusqu'au suivi de chantier en mission complète à Paris 19e, Bordeaux et en Normandie.",
            "ogImage": "",
        },
    }

    text = read_text(root / "Texte" / "seo.txt")
    if not text:
        return defaults

    for block in text.split("["):
        if not block.strip():
            continue
        m_page = re.match(r"^([^\]]+)\]", block)
        if not m_page:
            continue
        key = m_page.group(1).lower().strip()
        if key == "agence":
            key = "colline"
        defaults.setdefault(key, {})

        patterns = [
            ("title", r"(?m)^\s*Titre\s*:\s*(.+)"),
            ("desc", r"(?m)^\s*Description\s*:\s*(.+)"),
            ("keys", r"(?m)^\s*Keywords\s*:\s*(.+)"),
            ("h1", r"(?m)^\s*H1\s*:\s*(.+)"),
            ("ogTitle", r"(?m)^\s*OG-Titre\s*:\s*(.+)"),
            ("ogDesc", r"(?m)^\s*OG-Description\s*:\s*(.+)"),
            ("ogImage", r"(?m)^\s*OG-Image\s*:\s*(.+)"),
        ]
        for field, pat in patterns:
            m = re.search(pat, block, re.I)
            if m and m.group(1).strip():
                defaults[key][field] = m.group(1).strip()

    return defaults


def resolve_seo(seo_data: dict, page_key: str, overrides: dict = None) -> dict:
    gen = seo_data.get("general", {})
    spec = seo_data.get(page_key, {})
    ov = overrides or {}

    def pick(field):
        for source in (ov, spec, gen):
            if source.get(field):
                return source[field]
        return ""

    title = pick("title")
    desc = pick("desc")
    return {
        "title": title,
        "desc": desc,
        "keys": pick("keys"),
        "h1": pick("h1") or title,
        "ogTitle": pick("ogTitle") or title,
        "ogDesc": pick("ogDesc") or desc,
        "ogImage": pick("ogImage") or f"{SITE_URL}/Images/Couverture/1.webp",
    }


def parse_accueil(root: Path) -> dict:
    text = read_text(root / "Texte" / "accueil.txt")
    data = {
        "btn1": "PROJETS",
        "btn2": "AGENCE",
        "btn3": "MISSIONS",
        "copyright": "Atelier de la Colline | Architecture",
        "legal_label": "Mentions légales",
        "contact_fallback": "",
        "sommaire_left": "",
        "sommaire_right": "",
        "sommaire_text": "",
        "nb_couv": 1,
        "btn_retour": "RETOUR",
    }
    if not text:
        return data

    m_menu = re.search(
        r"(?:^|\r?\n)Menu Principal\s*:[ \t]*\r?\n([\s\S]*?)(?=\r?\n[ \t]*\r?\n|$)",
        text,
        re.I,
    )
    if m_menu:
        lines = [l.strip() for l in re.split(r"\r?\n", m_menu.group(1)) if l.strip() and ":" not in l]
        if len(lines) >= 1:
            data["btn1"] = lines[0]
        if len(lines) >= 2:
            data["btn2"] = lines[1]
        if len(lines) >= 3:
            data["btn3"] = lines[2]

    m_contact = re.search(
        r"(?:^|\r?\n)Sidebar\s*-\s*Informations de contact[^\r\n]*:[ \t]*\r?\n([\s\S]*?)(?=\r?\n[ \t]*\r?\n|$)",
        text,
        re.I,
    )
    if m_contact and m_contact.group(1).strip():
        data["contact_fallback"] = m_contact.group(1).strip()

    m_copy = re.search(r"(?:^|\r?\n)Sidebar\s*-\s*Copyright\s*:[ \t]*(?:\r?\n[ \t]*)?([^\r\n]+)", text, re.I)
    if m_copy and m_copy.group(1).strip():
        data["copyright"] = m_copy.group(1).strip()

    m_legal = re.search(r"(?:^|\r?\n)Mentions\s+l[ée]gales\s*:[ \t]*(?:\r?\n[ \t]*)?([^\r\n]+)", text, re.I)
    if m_legal and m_legal.group(1).strip():
        data["legal_label"] = m_legal.group(1).strip()

    m_som_head = re.search(r"Section Projets - 01 Sommaire[\s\S]*?En-tête\s*:\s*([^\r\n]+)", text, re.I)
    if m_som_head:
        parts = m_som_head.group(1).split("|")
        data["sommaire_left"] = parts[0].strip() if len(parts) > 0 else ""
        data["sommaire_right"] = parts[1].strip() if len(parts) > 1 else ""

    m_som_sec = re.search(r"Section Projets - 01 Sommaire[\s\S]*?(?=Section Projets - 02|$)", text, re.I)
    if m_som_sec:
        m_som_txt = re.search(r"Texte\s*:\s*([^\r\n]+)", m_som_sec.group(0), re.I)
        if m_som_txt:
            data["sommaire_text"] = m_som_txt.group(1).strip()

    m_couv = re.search(r"Nombre de couvertures\s*:\s*(\d+)", text, re.I)
    if m_couv:
        data["nb_couv"] = max(1, int(m_couv.group(1)))
    else:
        couv_dir = root / "Images" / "Couverture"
        if couv_dir.is_dir():
            nums = {
                int(m_f.group(1))
                for f in couv_dir.iterdir()
                if f.is_file()
                for m_f in [re.fullmatch(r"(\d+)\.(?:webp|jpg|jpeg|png)", f.name, re.I)]
                if m_f
            }
            if nums:
                data["nb_couv"] = max(1, len(nums))

    data["accroche"] = ""
    m_accroche = re.search(r"(?:^|\r?\n)Accroche\s+accueil\s*:[ \t]*(?:\r?\n[ \t]*)?([^\r\n]+)", text, re.I)
    if m_accroche and m_accroche.group(1).strip() and ":" not in m_accroche.group(1):
        data["accroche"] = m_accroche.group(1).strip()

    m_retour = re.search(r"(?:^|\r?\n)Bouton\s+retour\s+projet\s*:[ \t]*(?:\r?\n[ \t]*)?([^\r\n]+)", text, re.I)
    if m_retour and m_retour.group(1).strip():
        data["btn_retour"] = m_retour.group(1).strip()

    data["custom_filters"] = []
    m_filtres = re.search(
        r"(?:^|\r?\n)Filtres\s+Projets\s*:[ \t]*\r?\n([\s\S]*?)(?=\r?\n[ \t]*\r?\n|$)",
        text,
        re.I,
    )
    if m_filtres:
        data["custom_filters"] = [
            l.strip() for l in re.split(r"\r?\n", m_filtres.group(1)) if l.strip() and ":" not in l
        ]

    return data


PHONE_RE = re.compile(r"(?:\+33|0033|0)\s*[1-9](?:[\s.\-]*\d{2}){4}")
EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9\-]+\.[a-zA-Z0-9\-.]+")
STREET_RE = re.compile(
    r"(?:\b(?:rue|avenue|av\.?|boulevard|bd\.?|place|impasse|passage|all[ée]e|quai|chemin|voie|villa|cit[ée]|cour)\b|^\d+\s*(?:bis|ter)?\b)",
    re.I,
)
POSTAL_RE = re.compile(r"\b\d{5}\b")


def normalize_phone_e164(raw_phone: str) -> str:
    digits = re.sub(r"[^\d+]", "", raw_phone)
    if digits.startswith("0033"):
        digits = "+33" + digits[4:]
    elif digits.startswith("0") and len(digits) == 10:
        digits = "+33" + digits[1:]
    elif not digits.startswith("+") and len(digits) == 9:
        digits = "+33" + digits
    return digits


def clean_contact_md_line(line: str) -> str:
    """Nettoie les sauts de ligne Markdown (\ final) et les liens Markdown explicites."""
    cleaned = re.sub(r"\\+$", "", line.strip()).strip()
    cleaned = re.sub(r"\[([^\]]+)\]\((?:mailto:|tel:|https?://)[^\s)]+\)", r"\1", cleaned)
    return cleaned


def strip_contact_md(text: str) -> str:
    """Retourne le texte brut d'une ligne de contact sans marqueurs Markdown (** / * / __)."""
    plain = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    plain = re.sub(r"__(.*?)__", r"\1", plain)
    plain = re.sub(r"\*(.*?)\*", r"\1", plain)
    return plain.strip()


def format_contact_inline_md(text: str) -> str:
    """Convertit **gras**, __gras__ et *italique* en HTML sans creer de liens imbriques."""
    safe = esc(text)
    safe = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", safe)
    safe = re.sub(r"__(.*?)__", r"<strong>\1</strong>", safe)
    safe = re.sub(r"\*(.*?)\*", r"<em>\1</em>", safe)
    return safe


def is_placeholder_contact_line(line: str) -> bool:
    cleaned = strip_contact_md(clean_contact_md_line(line))
    if not cleaned:
        return False
    if ":" in cleaned or "." in cleaned:
        after = re.split(r"[:.]", cleaned, maxsplit=1)[-1].strip()
        if after in ("_", "-", "—"):
            return True
    return cleaned in ("_", "-", "—")


def parse_contact_details(root: Path, fallback_text: str) -> tuple:
    """Retourne (contact_html_cliquable, contact_meta_dict) a partir de Texte/contact.md ou Texte/contact.txt."""
    txt = read_text(root / "Texte" / "contact.md").strip()
    if not txt:
        txt = read_text(root / "Texte" / "contact.txt").strip()
    if not txt:
        txt = fallback_text.strip()

    lines = [clean_contact_md_line(l) for l in txt.splitlines() if not is_placeholder_contact_line(l)]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()

    extracted_phone = None
    extracted_email = None

    addr_indices = set()
    for idx, line in enumerate(lines):
        plain = strip_contact_md(line)
        if not plain or EMAIL_RE.search(plain) or PHONE_RE.search(plain):
            continue
        if STREET_RE.search(plain) or POSTAL_RE.search(plain):
            addr_indices.add(idx)

    html_lines = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line:
            html_lines.append("")
            i += 1
            continue
        if i in addr_indices:
            group = [line]
            while (i + 1) in addr_indices:
                i += 1
                group.append(lines[i])
            plain_group = [strip_contact_md(g) for g in group]
            query = urllib.parse.quote_plus("Atelier de la Colline, " + ", ".join(plain_group))
            maps_url = f"https://www.google.com/maps/search/?api=1&query={query}"
            inner_html = "<br>".join(format_contact_inline_md(g) for g in group)
            html_lines.append(
                f'<a href="{esc(maps_url)}" target="_blank" rel="noopener noreferrer" class="contact-link">{inner_html}</a>'
            )
            i += 1
            continue

        plain_line = strip_contact_md(line)
        m_email = EMAIL_RE.search(plain_line)
        m_phone = PHONE_RE.search(plain_line)

        if m_email and not m_phone:
            email_val = m_email.group(0).strip()
            if not extracted_email:
                extracted_email = email_val
            html_lines.append(
                f'<a href="mailto:{esc(email_val)}" class="contact-link" data-copy="{esc(email_val.lower())}" title="Cliquer pour copier">{format_contact_inline_md(line)}</a>'
            )
        elif m_phone and not m_email:
            phone_clean = m_phone.group(0).strip()
            phone_e164 = normalize_phone_e164(phone_clean)
            if not extracted_phone:
                extracted_phone = phone_e164
            html_lines.append(
                f'<a href="tel:{esc(phone_e164)}" class="contact-link" data-copy="{esc(phone_clean)}" title="Cliquer pour copier">{format_contact_inline_md(line)}</a>'
            )
        elif m_phone and m_email:
            email_val = m_email.group(0).strip()
            phone_raw = m_phone.group(0).strip()
            phone_e164 = normalize_phone_e164(phone_raw)
            if not extracted_email:
                extracted_email = email_val
            if not extracted_phone:
                extracted_phone = phone_e164
            safe_line = format_contact_inline_md(line)
            safe_line = safe_line.replace(
                esc(phone_raw),
                f'<a href="tel:{esc(phone_e164)}" class="contact-link" data-copy="{esc(phone_raw)}" title="Cliquer pour copier">{esc(phone_raw)}</a>',
            )
            safe_line = safe_line.replace(
                esc(email_val),
                f'<a href="mailto:{esc(email_val)}" class="contact-link" data-copy="{esc(email_val.lower())}" title="Cliquer pour copier">{esc(email_val)}</a>',
            )
            html_lines.append(safe_line)
        else:
            html_lines.append(format_contact_inline_md(line))
        i += 1

    # Recherche d'un email dans mentions_legales.md si contact.md / contact.txt n'en contient pas encore
    if not extracted_email:
        legal_raw = read_text(root / "Texte" / "mentions_legales.md") or read_text(root / "mentions_legales.md")
        for m_em in EMAIL_RE.finditer(legal_raw):
            cand = m_em.group(0)
            if "atelierdelacolline" in cand.lower():
                extracted_email = cand
                break

    meta = {
        "telephone": extracted_phone or "+33750434725",
        "email": extracted_email or "ambroise@atelierdelacolline.fr",
    }
    return "<br>".join(html_lines), meta


def parse_reseaux(root: Path) -> tuple:
    text = read_text(root / "Texte" / "reseaux.txt")
    if not text:
        return "", []
    links = []
    urls = []
    pat = re.compile(r"([A-Z0-9\sÀ-ÿ]+)\r?\nLien\s*:\s*([^\r\n]+)\r?\nActivation\s*:\s*(oui|non)", re.I)
    for m in pat.finditer(text):
        name = m.group(1).strip()
        link = m.group(2).strip()
        active = m.group(3).strip().lower()
        if active == "oui" and name and name not in ("Lien", "Activation"):
            links.append(f'<a href="{esc(link)}" target="_blank" rel="noopener noreferrer">{esc(name)}</a>')
            if link.startswith("http"):
                urls.append(link)
    return "".join(links), urls


# ==================== FORMATAGE MARKDOWN ====================

def format_inline_md(text: str) -> str:
    safe = esc(text)
    safe = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
        safe,
    )
    safe = re.sub(
        r"\[([^\]]+)\]\(((?:mailto:|tel:)[^\s)]+)\)",
        r'<a href="\2">\1</a>',
        safe,
    )
    safe = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", safe)
    safe = re.sub(r"\*(.*?)\*", r"<em>\1</em>", safe)
    return safe


def render_md_blocks(blocks: list) -> str:
    out = []
    for block in blocks:
        if re.match(r"^[-*]\s+", block):
            items = []
            for line in block.splitlines():
                t = line.strip()
                if re.match(r"^[-*]\s+", t):
                    clean_li = re.sub(r'^[-*]\s+', '', t)
                    items.append(f'<li>{format_inline_md(clean_li)}</li>')
            out.append(f"<ul>{''.join(items)}</ul>")
        else:
            lines = "<br>".join(format_inline_md(l.strip()) for l in block.splitlines())
            out.append(f"<p>{lines}</p>")
    return "".join(out)


def format_column_paragraphs(raw_text: str) -> str:
    blocks = [b.strip() for b in re.split(r"\r?\n\s*\r?\n", raw_text.strip()) if b.strip()]
    return "".join(
        f"<p>{'<br>'.join(esc(line) for line in block.splitlines())}</p>"
        for block in blocks
    )


def parse_colline(root: Path) -> dict:
    text = read_text(root / "Texte" / "colline.txt")
    data = {
        "philo_left": "01 PHILOSOPHIE",
        "philo_right": "AGENCE",
        "philo_text": "",
        "approche_left": "02 NOTRE APPROCHE",
        "approche_right": "VISION",
        "approche_1": "",
        "approche_2": "",
        "team_left": "03 L'ÉQUIPE",
        "team_right": "ASSOCIÉS",
    }
    if not text:
        return data

    m = re.search(r"01 Philosophie[\s\S]*?Texte\s*:\s*([\s\S]*?)(?=Section La Colline - 02|$)", text, re.I)
    if m:
        data["philo_text"] = m.group(1).strip()

    m = re.search(r"01 Philosophie[\s\S]*?En-tête\s*:\s*([^\r\n]+)", text, re.I)
    if m:
        parts = m.group(1).split("|")
        data["philo_left"] = parts[0].strip() if len(parts) > 0 else data["philo_left"]
        data["philo_right"] = parts[1].strip() if len(parts) > 1 else data["philo_right"]

    m = re.search(r"Texte bloc 1\s*:\s*([\s\S]*?)(?=Texte bloc 2\s*:)", text, re.I)
    if m:
        data["approche_1"] = format_column_paragraphs(m.group(1))

    m = re.search(r"Texte bloc 2\s*:\s*([\s\S]*?)(?=Section La Colline - 03|$)", text, re.I)
    if m:
        data["approche_2"] = format_column_paragraphs(m.group(1))

    m = re.search(r"02 Notre approche[\s\S]*?En-tête\s*:\s*([^\r\n]+)", text, re.I)
    if m:
        parts = m.group(1).split("|")
        data["approche_left"] = parts[0].strip() if len(parts) > 0 else data["approche_left"]
        data["approche_right"] = parts[1].strip() if len(parts) > 1 else data["approche_right"]

    m = re.search(r"03 L'équipe[\s\S]*?En-tête\s*:\s*([^\r\n]+)", text, re.I)
    if m:
        parts = m.group(1).split("|")
        data["team_left"] = parts[0].strip() if len(parts) > 0 else data["team_left"]
        data["team_right"] = parts[1].strip() if len(parts) > 1 else data["team_right"]

    return data


def parse_team(root: Path) -> list:
    text = read_text(root / "Texte" / "equipe.txt")
    if not text:
        return []
    members = []
    blocks = [b for b in re.split(r"Profil \d+", text, flags=re.I) if b.strip()]
    for i, block in enumerate(blocks, start=1):
        m_name = re.search(r"prénom et nom\s*:\s*(.+)", block, re.I)
        m_bio = re.search(r"présentation\s*:\s*([\s\S]+)", block, re.I)
        name = m_name.group(1).strip() if m_name else f"MEMBRE {i}"
        bio = m_bio.group(1).strip() if m_bio else ""
        members.append({
            "index": i,
            "name": name,
            "bioHtml": format_column_paragraphs(bio),
        })
    return members


def parse_legal_md(root: Path) -> str:
    md = read_text(root / "Texte" / "mentions_legales.md") or read_text(root / "mentions_legales.md")
    if not md:
        return "<p>Les mentions légales sont en cours de mise à jour. Pour toute demande, contactez l’Atelier de la Colline au 2 bis rue Georges Lardennois, 75019 Paris.</p>"

    blocks = [b.strip() for b in re.split(r"\n\s*\n", md.replace("\r\n", "\n")) if b.strip()]
    out = []
    for block in blocks:
        if re.match(r"^#\s+", block):
            continue
        if re.match(r"^---+$", block):
            out.append("<hr>")
        elif re.match(r"^##\s+", block):
            h2_txt = re.sub(r'^##\s+', '', block)
            out.append(f'<h2>{format_inline_md(h2_txt)}</h2>')
        elif re.match(r"^###\s+", block):
            h3_txt = re.sub(r'^###\s+', '', block)
            out.append(f'<h3>{format_inline_md(h3_txt)}</h3>')
        else:
            out.append(render_md_blocks([block]))
    return "".join(out)


def parse_missions_md(root: Path):
    md = read_text(root / "Texte" / "missions.md") or read_text(root / "missions.md")
    if not md:
        return (
            '<section class="missions-section"><h2 class="section-header"><div>01 MISSIONS</div><div>AGENCE</div></h2>'
            '<p class="missions-section-lead">Le fichier Texte/missions.md est en cours de préparation.</p></section>',
            [],
        )

    lines = md.replace("\r\n", "\n").splitlines()
    sections = []
    current = None
    pre_blocks = []
    buf = []

    def flush(target):
        txt = "\n".join(buf).strip()
        if txt and not re.match(r"^---+$", txt):
            target.append(txt)
        buf.clear()

    def split_two_cols(items_html):
        split_idx = (len(items_html) + 1) // 2
        c1 = "".join(items_html[:split_idx])
        c2 = "".join(items_html[split_idx:])
        return f'<div class="missions-col">{c1}</div><div class="missions-col">{c2}</div>'

    for line in lines:
        trimmed = line.strip()
        if re.match(r"^#\s+", trimmed):
            continue
        if re.match(r"^---+$", trimmed):
            if current is not None:
                flush(current["current_item"]["blocks"] if current["current_item"] else current["intro"])
            else:
                flush(pre_blocks)
            continue
        if re.match(r"^##\s+", trimmed):
            if current is not None:
                flush(current["current_item"]["blocks"] if current["current_item"] else current["intro"])
                sections.append(current)
            else:
                flush(pre_blocks)
            current = {
                "raw_title": re.sub(r"^##\s+", "", trimmed).strip(),
                "intro": [],
                "items": [],
                "current_item": None,
            }
            continue
        if re.match(r"^###\s+", trimmed) and current is not None:
            flush(current["current_item"]["blocks"] if current["current_item"] else current["intro"])
            item = {"title": re.sub(r"^###\s+", "", trimmed).strip(), "blocks": []}
            current["items"].append(item)
            current["current_item"] = item
            continue
        if trimmed == "":
            if current is not None:
                flush(current["current_item"]["blocks"] if current["current_item"] else current["intro"])
            else:
                flush(pre_blocks)
        else:
            buf.append(line)

    if current is not None:
        flush(current["current_item"]["blocks"] if current["current_item"] else current["intro"])
        sections.append(current)
    else:
        flush(pre_blocks)

    html_parts = []
    faq_entries = []

    if pre_blocks:
        intro_plain = " ".join(pre_blocks).replace("*", "")
        first_is_02 = bool(sections and re.match(r"^0?2\b", sections[0]["raw_title"].strip()))
        intro_num = "01" if first_is_02 else "00"
        if len(pre_blocks) == 1 and len(intro_plain) <= 280:
            html_parts.append(
                f'<section class="missions-section">'
                f'<h2 class="section-header"><div>{intro_num} ACCOMPAGNEMENT</div><div>MISSIONS</div></h2>'
                f'<div class="missions-slogan">{format_inline_md(pre_blocks[0])}</div>'
                f'</section>'
            )
        else:
            html_parts.append(
                f'<section class="missions-section"><div class="text-block">{render_md_blocks(pre_blocks)}</div></section>'
            )

    for idx, sec in enumerate(sections):
        raw_title = sec["raw_title"]
        num_prefix = f"{idx + 1:02d}"
        if "|" in raw_title:
            parts = raw_title.split("|", 1)
            left_h = parts[0].strip()
            right_h = parts[1].strip() or "MISSIONS"
        else:
            clean_t = re.sub(r"^\d+\s*[—–\-.:]?\s*", "", raw_title).strip()
            tl = clean_t.lower()
            left_h = f"{num_prefix} {clean_t}"
            right_h = "MISSIONS"
            if "question" in tl or "faq" in tl:
                right_h = "FAQ"
            elif any(w in tl for w in ("complet", "étape", "etape", "phase", "mop")):
                right_h = "LOI MOP"
            elif any(w in tl for w in ("formule", "prestation", "mission")):
                right_h = "PRESTATIONS"
            elif any(w in tl for w in ("approche", "accompagnement", "philosophie")):
                right_h = "AGENCE"

        if not sec["items"] and len(sec["intro"]) > 2:
            step_pat = re.compile(r"^(?:\*\*)?(0?\d)\s*[—–\-.:)]\s*(.+?)(?:\*\*)?(?:\n([\s\S]+))?$")
            if sum(1 for b in sec["intro"] if step_pat.match(b)) >= 3:
                rem = []
                for b in sec["intro"]:
                    m = step_pat.match(b)
                    if m:
                        t_line = m.group(2).replace("**", "").strip()
                        b_rest = [m.group(3).strip()] if m.group(3) else []
                        sec["items"].append({"title": f"{m.group(1).zfill(2)} {t_line}", "blocks": b_rest})
                    else:
                        rem.append(b)
                sec["intro"] = rem

        inner = []
        sec_low = raw_title.lower()

        if not sec["items"]:
            total_len = len(" ".join(sec["intro"]))
            if len(sec["intro"]) == 1 and total_len <= 280:
                cleaned = re.sub(r"^\*(.*)\*$", r"\1", sec["intro"][0])
                inner.append(f'<div class="missions-slogan">{format_inline_md(cleaned)}</div>')
            elif sec["intro"]:
                inner.append(f'<div class="text-block">{render_md_blocks(sec["intro"])}</div>')
        else:
            if sec["intro"]:
                inner.append(f'<div class="missions-section-lead">{render_md_blocks(sec["intro"])}</div>')

            q_count = sum(1 for it in sec["items"] if it["title"].strip().endswith("?"))
            is_faq = ("question" in sec_low) or ("faq" in sec_low) or (q_count > len(sec["items"]) / 2)

            num_count = sum(1 for it in sec["items"] if re.match(r"^0?\d[\s—–\-.:)]", it["title"]))
            is_steps = (not is_faq) and (
                num_count >= 2
                or any(k in sec_low for k in ("étape", "etape", "déroulé", "deroule", "mission complète", "mop"))
            )

            if is_faq:
                split_faq = (len(sec["items"]) + 1) // 2
                faq_html = []
                for q_idx, it in enumerate(sec["items"]):
                    open_attr = " open" if q_idx in (0, split_faq) else ""
                    faq_html.append(
                        f'<details class="faq-item"{open_attr}>'
                        f'<summary>{format_inline_md(it["title"])}</summary>'
                        f'<div class="faq-answer">{render_md_blocks(it["blocks"])}</div>'
                        f'</details>'
                    )
                    plain_answer = " ".join(re.sub(r"[*_`]", "", b) for b in it["blocks"]).strip()
                    if it["title"] and plain_answer:
                        faq_entries.append((it["title"], plain_answer))
                inner.append(f'<div class="missions-faq-grid">{split_two_cols(faq_html)}</div>')
            elif is_steps:
                steps_html = []
                for s_idx, it in enumerate(sec["items"]):
                    m_num = re.match(r"^(0?\d)\s*[—–\-.:)]*\s*(.+)$", it["title"])
                    s_num = m_num.group(1).zfill(2) if m_num else f"{s_idx + 1:02d}"
                    s_title = m_num.group(2).strip() if m_num else it["title"]
                    steps_html.append(
                        f'<article class="mission-step">'
                        f'<div class="mission-step-num">{esc(s_num)}</div>'
                        f'<div><h3 class="mission-step-title">{format_inline_md(s_title)}</h3>'
                        f'<div class="mission-step-body">{render_md_blocks(it["blocks"])}</div></div>'
                        f'</article>'
                    )
                inner.append(f'<div class="missions-steps-grid">{split_two_cols(steps_html)}</div>')
            else:
                cards_html = []
                for c_idx, it in enumerate(sec["items"]):
                    c_num = f"{c_idx + 1:02d}"
                    c_title = re.sub(r"^0?\d\s*[—–\-.:)]\s*", "", it["title"]).strip()
                    cards_html.append(
                        f'<article class="mission-card">'
                        f'<div class="mission-card-head">'
                        f'<h3 class="mission-card-title">{format_inline_md(c_title)}</h3>'
                        f'<span class="mission-card-num">{c_num}</span>'
                        f'</div>'
                        f'<div class="mission-card-body">{render_md_blocks(it["blocks"])}</div>'
                        f'</article>'
                    )
                inner.append(f'<div class="missions-cards-grid">{split_two_cols(cards_html)}</div>')

        html_parts.append(
            f'<section class="missions-section">'
            f'<h2 class="section-header"><div>{esc(left_h)}</div><div>{esc(right_h)}</div></h2>'
            f'{"".join(inner)}'
            f'</section>'
        )

    return "".join(html_parts), faq_entries


DEFAULT_CLIENT_FILTERS = [
    ("Logement", r"appartement|logement|maison|studio|duplex|triplex|loft|haussmann|habitat|r[ée]sidentiel|copropri[ée]t[ée]"),
    ("Activités & Tiers-lieux", r"tiers-lieu|tiers\s+lieu|local\s+commercial|bureaux?|commerce|atelier|menuiserie|coworking|restaurant|erp"),
    ("Construction & Réemploi", r"construction|auto-construction|r[ée]emploi|extension|sur[ée]l[ée]vation|ossature\s+bois|terre\s+crue|sauna"),
]

FRENCH_EN_REGIONS = {
    "normandie", "bretagne", "ile-de-france", "île-de-france", "bourgogne",
    "provence", "sologne", "corse", "auvergne", "alsace", "picardie",
    "touraine", "charente", "dordogne", "gironde", "vendee", "vendée",
    "savoie", "haute-savoie", "loire-atlantique", "seine-saint-denis",
}


BODY_FALLBACK_FILTERS = [
    ("Logement", r"\b(?:appartement|logements?|maison|studio|duplex|haussmannien|habiter)\b"),
    ("Activités & Tiers-lieux", r"\b(?:tiers-lieu|bureaux?|local\s+commercial|coworking|atelier|menuiserie)\b"),
    ("Construction & Réemploi", r"\b(?:auto-construction|r[ée]emploi|r[ée]employ[ée]e?|ossature\s+bois|terre\s+crue|extension|sur[ée]l[ée]vation)\b"),
]


def classify_project_categories(titre: str, sous_titre: str, proj_type: str, body_md: str = "") -> list:
    combined = f"{proj_type} {sous_titre} {titre}".lower()
    matched = []
    for label, pattern in DEFAULT_CLIENT_FILTERS:
        if re.search(pattern, combined, re.I):
            matched.append(label)
    if not matched and body_md:
        for label, pattern in BODY_FALLBACK_FILTERS:
            if re.search(pattern, body_md, re.I):
                matched.append(label)
    if not matched:
        fallback = proj_type.strip() if proj_type and proj_type.strip() else "Réalisation"
        matched.append(fallback)
    return matched


def format_lieu_preposition(lieu: str) -> str:
    clean = lieu.strip()
    low = clean.lower()
    if re.match(r"^(à|a|en|au|aux|dans|près|pres)\b", low):
        return clean
    if low in FRENCH_EN_REGIONS:
        return f"en {clean}"
    return f"à {clean}"


def compose_project_seo(p: dict) -> tuple:
    """Construit (<title>, <h1>) descriptifs pour le SEO tout en gardant le nom court sur la grille."""
    titre = p["titre"].strip()
    if p.get("titre_seo"):
        raw_seo = p["titre_seo"].strip()
        core = raw_seo if raw_seo.lower().startswith(titre.lower()) else f"{titre} — {raw_seo}"
    else:
        desc_label = (p.get("sous_titre") or p.get("type") or "").strip()
        surf = (p.get("surface") or "").strip()
        lieu = (p.get("lieu") or "").strip()
        if desc_label and surf and ("m²" not in desc_label.lower() and "m2" not in desc_label.lower()):
            if re.search(
                r"\b(appartement|maison|studio|duplex|triplex|loft|pavillon|long[èe]re|grange|villa|local|commerce|atelier)\s*$",
                desc_label,
                re.I,
            ):
                desc_label = f"{desc_label} de {surf}"
            else:
                desc_label = f"{desc_label} ({surf})"
        if desc_label and lieu and (lieu.lower() not in desc_label.lower()):
            desc_label = f"{desc_label} {format_lieu_preposition(lieu)}"
        core = f"{titre} — {desc_label}" if desc_label else titre

    full_title = core if "atelier de la colline" in core.lower() else f"{core} | Atelier de la Colline"
    return full_title, core


def parse_project_md(proj_id: str, md_text: str, rel_root: str) -> dict:
    m_titre = re.search(r"^#\s+(.+)$", md_text, re.M)
    titre = m_titre.group(1).strip() if m_titre else f"Projet {proj_id}"

    h2s = re.findall(r"^##\s+(.+)$", md_text, re.M)
    sous_titre = next((h.strip() for h in h2s if not h.strip().lower().startswith("le projet")), "")

    def get_meta(key_pat: str) -> str:
        m = re.search(rf"^[-*]\s+\*\*(?:{key_pat})\s*:?\*\*\s*:?\s*(.+)$", md_text, re.I | re.M)
        return m.group(1).strip() if m else ""

    m_nb = re.search(r"Nombre\s*d['’]images\s*:\s*(\d+)", md_text, re.I)
    nb_images = int(m_nb.group(1)) if m_nb else 3

    paragraphs_html = ""
    m_sec = re.search(r"##\s+Le Projet\s*([\s\S]+)$", md_text, re.I)
    if m_sec:
        content = m_sec.group(1).strip()

        def render_text_block(b):
            if b["type"] == "ul":
                items = []
                for line_item in b["raw"].splitlines():
                    s_line = line_item.strip()
                    if re.match(r"^[-*]\s+", s_line):
                        clean_s = re.sub(r"^[-*]\s+", "", s_line)
                        items.append(f"<li>{format_inline_md(clean_s)}</li>")
                return f"<ul>{''.join(items)}</ul>"
            lines = "<br>".join(format_inline_md(l) for l in b["raw"].splitlines())
            return f"<p>{lines}</p>"

        def render_figure(b):
            wide_cls = " wide" if b["is_wide"] else ""
            cap_html = f'<figcaption>{esc(b["caption"])}</figcaption>' if b["caption"] else ""
            alt = esc(b["caption"] or titre)
            src = f"{rel_root}Images/Projet/Projet {proj_id}/{b['index']}.webp"
            return (
                f'<figure class="project-inline-media{wide_cls}" onclick="openLightbox({b["index"]})">'
                f'<img src="{src}" alt="{alt}" loading="lazy" width="800" height="600" '
                'onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}else{this.closest(\'figure\').remove();}">'
                f'{cap_html}</figure>'
            )

        raw_blocks = [b.strip() for b in re.split(r"\r?\n\s*\r?\n", content) if b.strip()]
        units = []
        current_sec = None

        def push_sec():
            nonlocal current_sec
            if current_sec and (current_sec["heading"] or current_sec["blocks"]):
                units.append(current_sec)
            current_sec = None

        for block in raw_blocks:
            if block.startswith("### "):
                push_sec()
                current_sec = {
                    "kind": "section",
                    "heading": f"<h3>{format_inline_md(block[4:].strip())}</h3>",
                    "blocks": [],
                    "has_inline_image": False,
                    "text_length": 0,
                }
            elif re.match(r"^Image(?:\s+large)?\s*:\s*\d+", block, re.I):
                m_img = re.match(r"^Image(\s+large)?\s*:\s*(\d+)(?:\s*\|\s*(.+))?", block, re.I)
                img_b = {
                    "type": "image",
                    "is_wide": bool(m_img.group(1)),
                    "index": int(m_img.group(2)),
                    "caption": m_img.group(3).strip() if m_img.group(3) else "",
                }
                if img_b["is_wide"]:
                    push_sec()
                    units.append({"kind": "wide-image", "block": img_b})
                else:
                    if current_sec is None:
                        current_sec = {"kind": "section", "heading": "", "blocks": [], "has_inline_image": False, "text_length": 0}
                    current_sec["blocks"].append(img_b)
                    current_sec["has_inline_image"] = True
            else:
                if current_sec is None:
                    current_sec = {"kind": "section", "heading": "", "blocks": [], "has_inline_image": False, "text_length": 0}
                b_type = "ul" if re.match(r"^[-*]\s+", block) else "p"
                current_sec["blocks"].append({"type": b_type, "raw": block})
                current_sec["text_length"] += len(block)

        push_sec()

        parts = []
        i = 0
        while i < len(units):
            unit = units[i]
            if unit["kind"] == "wide-image":
                parts.append(render_figure(unit["block"]))
                i += 1
                continue

            if unit["has_inline_image"]:
                wrap_imgs = "".join(render_figure(b) for b in unit["blocks"] if b["type"] == "image")
                wrap_txts = "".join(render_text_block(b) for b in unit["blocks"] if b["type"] != "image")
                acc_len = unit["text_length"]

                while (
                    i + 1 < len(units)
                    and units[i + 1]["kind"] == "section"
                    and not units[i + 1]["has_inline_image"]
                    and acc_len < 1150
                ):
                    i += 1
                    nxt = units[i]
                    if nxt["heading"]:
                        wrap_txts += nxt["heading"]
                        acc_len += 120
                    wrap_txts += "".join(render_text_block(b) for b in nxt["blocks"])
                    acc_len += nxt["text_length"]

                parts.append(f'<div class="project-text-wrap clearfix">{unit["heading"]}{wrap_imgs}{wrap_txts}</div>')
            else:
                inner_html = "".join(render_text_block(b) for b in unit["blocks"])
                if unit["heading"]:
                    parts.append(unit["heading"])
                if inner_html:
                    cls = "project-text-columns" if unit["text_length"] > 400 else "project-text-single"
                    parts.append(f'<div class="{cls}">{inner_html}</div>')
            i += 1

        paragraphs_html = "".join(parts)

    custom_slug = slugify(get_meta("Slug|URL"))
    raw_filtre = get_meta("Filtres?|Cat[ée]gories?")
    explicit_filters = [f.strip() for f in re.split(r"[,;|]", raw_filtre) if f.strip()] if raw_filtre else []
    proj_type = get_meta("Type")

    if explicit_filters:
        categories = explicit_filters
    else:
        categories = classify_project_categories(titre, sous_titre, proj_type, md_text)

    return {
        "id": proj_id,
        "slug": custom_slug or slugify(titre) or f"projet-{proj_id}",
        "titre": titre,
        "titre_seo": get_meta("Titre\s+SEO|SEO\s+Titre"),
        "desc_seo": get_meta("Description\s+SEO|SEO\s+Description"),
        "categories": categories,
        "type": proj_type,
        "annee": get_meta("Année|Annee"),
        "lieu": get_meta("Lieu"),
        "client": get_meta("Client"),
        "etat": get_meta("État|Etat"),
        "budget": get_meta("Budget"),
        "surface": get_meta("Surface"),
        "sous_titre": sous_titre,
        "nb_images": nb_images,
        "paragraphs_html": paragraphs_html,
    }


def load_all_projects(root: Path) -> list:
    proj_dir = root / "Texte" / "Projets"
    if not proj_dir.is_dir():
        return []
    files = []
    for p in proj_dir.iterdir():
        if p.is_file() and re.fullmatch(r"\d+\.md", p.name):
            files.append((int(p.stem), p))
    files.sort(key=lambda item: item[0])

    projects = []
    used_slugs = set()
    for pid, path in files:
        proj = parse_project_md(str(pid), read_text(path), "../../")
        base_slug = proj["slug"]
        if base_slug in used_slugs:
            proj["slug"] = f"{base_slug}-{pid}"
        used_slugs.add(proj["slug"])
        projects.append(proj)
    return projects


# ==================== GABARIT HTML COMMUN ====================

def build_org_jsonld(contact_meta: dict = None, extra_same_as: list = None) -> dict:
    meta = contact_meta or {}
    same_as = [
        "https://www.instagram.com/atelier.de.la.colline/",
        "https://www.architectes-pour-tous.fr/",
    ]
    for url in (extra_same_as or []):
        if url and url not in same_as:
            same_as.append(url)

    return {
        "@context": "https://schema.org",
        "@type": ["ArchitecturalFirm", "LocalBusiness"],
        "@id": f"{SITE_URL}/#organization",
        "name": "Atelier de la Colline",
        "alternateName": "Atelier de la Colline Architecture",
        "url": f"{SITE_URL}/",
        "logo": f"{SITE_URL}/Images/Icones/favicon.png",
        "image": f"{SITE_URL}/Images/Couverture/1.webp",
        "description": "Agence d'architecture à Paris 19e, Bordeaux et Normandie spécialisée en rénovation d'appartement, extension de maison, surélévation et intervention en copropriété, de l'étude de faisabilité et de l'esquisse jusqu'au suivi de chantier en mission complète.",
        "telephone": meta.get("telephone") or "+33750434725",
        "email": meta.get("email") or "ambroise@atelierdelacolline.fr",
        "address": {
            "@type": "PostalAddress",
            "streetAddress": "2 bis rue Georges Lardennois",
            "addressLocality": "Paris",
            "postalCode": "75019",
            "addressRegion": "Île-de-France",
            "addressCountry": "FR",
        },
        "geo": {
            "@type": "GeoCoordinates",
            "latitude": 48.8775,
            "longitude": 2.3756,
        },
        "founder": [
            {
                "@type": "Person",
                "name": "Marion Foucault",
                "jobTitle": "Architecte associée",
            },
            {
                "@type": "Person",
                "name": "Ambroise de Courtivron",
                "jobTitle": "Architecte associé",
            },
        ],
        "areaServed": ["Paris 19e", "Paris", "Île-de-France", "Bordeaux", "Normandie"],
        "knowsAbout": [
            "Rénovation d'appartement",
            "Extension de maison",
            "Surélévation",
            "Intervention en copropriété",
            "Étude de faisabilité architecturale",
            "Esquisse",
            "Suivi de chantier en mission complète",
        ],
        "sameAs": same_as,
    }


UI_ENHANCEMENTS_CSS = """
/* Navigation laterale empilee a gauche avec trait vertical (bandeau de couverture conserve en ligne) */
.sidebar nav.main-nav {
    display: flex !important;
    flex-direction: column !important;
    flex-wrap: nowrap !important;
    align-self: flex-start !important;
    align-items: flex-start !important;
    justify-content: flex-start !important;
    gap: 14px !important;
    margin-left: 0 !important;
    margin-right: 0 !important;
    text-align: left !important;
}
.sidebar nav.main-nav a {
    position: relative !important;
    display: inline-flex !important;
    align-items: center !important;
    width: fit-content !important;
    padding: 0 !important;
    margin: 0 !important;
    line-height: 1 !important;
    border: none !important;
    border-bottom: none !important;
    box-shadow: none !important;
    text-decoration: none !important;
    transition: padding-left 0.2s ease, color 0.2s ease !important;
}
.sidebar nav.main-nav a::after {
    content: none !important;
    display: none !important;
}
.sidebar nav.main-nav a::before {
    content: "";
    position: absolute;
    left: 0;
    top: 50%;
    width: 4px;
    height: 0.74em;
    height: 1cap;
    background-color: currentColor;
    transform: translateY(-50%) scaleY(0);
    transform-origin: center;
    transition: transform 0.2s ease, background-color 0.2s ease;
}
.sidebar nav.main-nav a.active,
.sidebar nav.main-nav a:hover,
.sidebar nav.main-nav a:focus-visible {
    padding-left: 12px !important;
}
.sidebar nav.main-nav a.active::before,
.sidebar nav.main-nav a:hover::before,
.sidebar nav.main-nav a:focus-visible::before {
    transform: translateY(-50%) scaleY(1);
}

/* Pastille "Copie" (telephone & e-mail) */
.copy-toast-pill {
    position: fixed;
    z-index: 10000;
    pointer-events: none;
    padding: 4px 10px;
    border-radius: 999px;
    background-color: var(--color-texte, #134e46);
    color: var(--color-fond, #f8f7f5);
    font-family: var(--font-contact, 'Lato', sans-serif);
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    line-height: 1.2;
    white-space: nowrap;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14);
    opacity: 0;
    transform: translateY(-50%) scale(0.94);
    transition: opacity 0.18s ease, transform 0.18s ease;
}
.copy-toast-pill.is-visible {
    opacity: 1;
    transform: translateY(-50%) scale(1);
}
""".strip()

UI_ENHANCEMENTS_JS = """
(function () {
    if (window.__adcCopyContactBound) return;
    window.__adcCopyContactBound = true;

    var toastEl = null;
    var hideTimer = null;

    function getToast() {
        if (!toastEl) {
            toastEl = document.querySelector(".copy-toast-pill");
        }
        if (!toastEl) {
            toastEl = document.createElement("div");
            toastEl.className = "copy-toast-pill";
            toastEl.setAttribute("role", "status");
            toastEl.setAttribute("aria-live", "polite");
            toastEl.textContent = "Copié";
            document.body.appendChild(toastEl);
        }
        return toastEl;
    }

    function extractCleanContact(link) {
        var explicit = link.getAttribute("data-copy");
        if (explicit) {
            return explicit.trim();
        }
        var href = link.getAttribute("href") || "";
        if (/^mailto:/i.test(href)) {
            return decodeURIComponent(href.replace(/^mailto:/i, "").split("?")[0]).trim().toLowerCase();
        }
        if (/^tel:/i.test(href)) {
            var text = (link.textContent || "").trim();
            var match = text.match(/(?:\+33|0033|0)\s*[1-9](?:[\s.\-]*\d{2}){4}/);
            return match ? match[0].trim() : href.replace(/^tel:/i, "").trim();
        }
        return "";
    }

    function copyTextToClipboard(text) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(text);
        }
        return new Promise(function (resolve, reject) {
            try {
                var area = document.createElement("textarea");
                area.value = text;
                area.setAttribute("readonly", "");
                area.style.position = "fixed";
                area.style.opacity = "0";
                document.body.appendChild(area);
                area.select();
                document.execCommand("copy");
                document.body.removeChild(area);
                resolve();
            } catch (err) {
                reject(err);
            }
        });
    }

    function showCopyPill(event, link) {
        var pill = getToast();
        var rect = link.getBoundingClientRect();
        var hasPointer = event && (event.clientX > 0 || event.clientY > 0);
        var x = hasPointer ? event.clientX + 12 : rect.right + 10;
        var y = hasPointer ? event.clientY : rect.top + rect.height / 2;

        pill.classList.remove("is-visible");
        pill.style.left = "0px";
        pill.style.top = "0px";
        var pillWidth = pill.offsetWidth || 64;
        var clampedX = Math.max(12, Math.min(x, window.innerWidth - pillWidth - 12));
        var clampedY = Math.max(20, Math.min(y, window.innerHeight - 20));

        pill.style.left = clampedX + "px";
        pill.style.top = clampedY + "px";
        void pill.offsetWidth;
        pill.classList.add("is-visible");

        if (hideTimer) {
            clearTimeout(hideTimer);
        }
        hideTimer = setTimeout(function () {
            pill.classList.remove("is-visible");
        }, 1500);
    }

    document.addEventListener("click", function (event) {
        var link = event.target.closest('a[href^="tel:"], a[href^="mailto:"]');
        if (!link) return;

        var value = extractCleanContact(link);
        if (!value) return;

        event.preventDefault();
        copyTextToClipboard(value).then(function () {
            showCopyPill(event, link);
        }).catch(function () {
            showCopyPill(event, link);
        });
    });
})();
""".strip()


def render_layout(
    *,
    rel_root: str,
    canonical_path: str,
    seo: dict,
    accueil: dict,
    slugs: dict,
    contact_html: str,
    social_html: str,
    theme_css_vars: str,
    active_nav: str,
    show_contact: bool,
    main_html: str,
    extra_head: str = "",
    body_prefix: str = "",
    body_suffix: str = "",
    body_classes: str = "",
    robots_meta: str = "",
    jsonld_blocks: list = None,
    is_home: bool = False,
) -> str:
    canonical_url = f"{SITE_URL}{canonical_path}"
    home_href = rel_root if rel_root else "./"
    intro_href = "#top" if is_home else home_href
    projets_href = "#projets" if is_home else f"{home_href}#projets"
    agence_href = f"{rel_root}{slugs['agence']}/"
    missions_href = f"{rel_root}{slugs['missions']}/"
    mentions_href = f"{rel_root}{slugs['mentions']}/"

    nav_proj_cls = ' class="active"' if active_nav == "projets" else ""
    nav_ag_cls = ' class="active"' if active_nav == "agence" else ""
    nav_mis_cls = ' class="active"' if active_nav == "missions" else ""
    legal_desk_cls = "legal-link legal-link-desktop desktop-only" + (" active-legal" if active_nav == "mentions" else "")
    legal_mob_cls = "legal-link" + (" active-legal" if active_nav == "mentions" else "")

    contact_block = (
        f'<div class="info-block" id="dynamic-contact-info" data-nosnippet>{contact_html}</div>'
        if (show_contact and contact_html)
        else ""
    )

    robots_tag = f'\n    <meta name="robots" content="{esc(robots_meta)}">' if robots_meta else ""
    keywords_tag = f'\n    <meta name="keywords" content="{esc(seo["keys"])}">' if seo.get("keys") else ""
    theme_style = f"\n    <style>:root {{ {theme_css_vars} }}</style>" if theme_css_vars else ""

    jsonld_html = ""
    for block in (jsonld_blocks or []):
        jsonld_html += (
            '\n    <script type="application/ld+json">\n'
            + json.dumps(block, ensure_ascii=False, indent=2)
            + "\n    </script>"
        )

    body_cls_attr = f' class="{body_classes}"' if body_classes else ""
    logo_onclick = ' onclick="return scrollToHero(event)"' if is_home else ""
    projets_onclick = ' onclick="return scrollToProjects(event)"' if is_home else ""
    shell_open = '    <div class="home-shell" id="projets">\n' if is_home else ""
    shell_close = '    </div>\n\n' if is_home else ""

    return (
        '<!DOCTYPE html>\n'
        '<html lang="fr">\n'
        '<head>\n'
        '    <meta charset="UTF-8">\n'
        '    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n\n'
        f'    <title>{esc(seo["title"])}</title>\n'
        f'    <meta name="description" content="{esc(seo["desc"])}">{keywords_tag}{robots_tag}\n'
        f'    <link rel="canonical" href="{esc(canonical_url)}">\n\n'
        f'    <link rel="icon" type="image/png" sizes="96x96" href="{rel_root}Images/Icones/favicon.png">\n'
        f'    <link rel="apple-touch-icon" href="{rel_root}Images/Icones/favicon.png">\n\n'
        f'    <link rel="preload" href="{rel_root}Typo/Lato/Lato-Regular.ttf" as="font" type="font/ttf" crossorigin>\n'
        f'    <link rel="preload" href="{rel_root}Typo/Lato/Lato-Bold.ttf" as="font" type="font/ttf" crossorigin>\n'
        f'    <link rel="preload" href="{rel_root}Typo/Lato/Lato-Light.ttf" as="font" type="font/ttf" crossorigin>\n'
        f'    <link rel="preload" href="{rel_root}Typo/Lato/Lato-Black.ttf" as="font" type="font/ttf" crossorigin>{extra_head}\n\n'
        '    <meta property="og:type" content="website">\n'
        f'    <meta property="og:title" content="{esc(seo["ogTitle"])}">\n'
        f'    <meta property="og:description" content="{esc(seo["ogDesc"])}">\n'
        f'    <meta property="og:image" content="{esc(seo["ogImage"])}">\n'
        f'    <meta property="og:url" content="{esc(canonical_url)}">{jsonld_html}\n\n'
        f'    <link rel="stylesheet" href="{rel_root}assets/style.css">{theme_style}\n'
        f'    <style id="adc-ui-enhancements">\n{UI_ENHANCEMENTS_CSS}\n    </style>\n'
        '</head>\n'
        f'<body id="top"{body_cls_attr} data-root="{rel_root}">\n\n'
        f'    <h1 class="visually-hidden">{esc(seo["h1"])}</h1>\n'
        f'{body_prefix}\n'
        f'{shell_open}'
        '    <aside class="sidebar">\n'
        f'        <a id="sidebar-logo" href="{intro_href}" aria-label="Retour à l\'accueil"{logo_onclick}><div class="mask-logo"></div></a>\n\n'
        '        <nav class="main-nav" aria-label="Navigation principale">\n'
        f'            <a id="nav-projets" href="{projets_href}"{nav_proj_cls}{projets_onclick}>{esc(accueil["btn1"])}</a>\n'
        f'            <a id="nav-colline" href="{agence_href}"{nav_ag_cls}>{esc(accueil["btn2"])}</a>\n'
        f'            <a id="nav-missions" href="{missions_href}"{nav_mis_cls}>{esc(accueil["btn3"])}</a>\n'
        '        </nav>\n\n'
        f'        {contact_block}\n\n'
        '        <div class="desktop-only">\n'
        f'            <div class="social-links" id="social-links-desktop" style="margin-bottom: 20px;">{social_html}</div>\n'
        f'            <div class="copyright dynamic-copyright">{esc(accueil["copyright"])}</div>\n'
        '        </div>\n'
        '    </aside>\n\n'
        f'    <a id="legal-link-desktop" class="{legal_desk_cls}" href="{mentions_href}">{esc(accueil["legal_label"])}</a>\n\n'
        '    <main class="main-content">\n'
        f'{main_html}\n'
        '    </main>\n'
        f'{shell_close}\n'
        '    <footer class="mobile-footer mobile-only">\n'
        f'        <div class="social-links" id="social-links-mobile">{social_html}</div>\n'
        '        <div class="mobile-footer-bottom">\n'
        f'            <div class="copyright dynamic-copyright">{esc(accueil["copyright"])}</div>\n'
        f'            <a id="legal-link-mobile" class="{legal_mob_cls}" href="{mentions_href}">{esc(accueil["legal_label"])}</a>\n'
        '        </div>\n'
        '    </footer>\n'
        f'{body_suffix}\n'
        f'    <script src="{rel_root}assets/site.js" defer></script>\n'
        f'    <script id="adc-ui-script">\n{UI_ENHANCEMENTS_JS}\n    </script>\n'
        '</body>\n'
        '</html>\n'
    )


# ==================== CONSTRUCTEURS DE PAGES ====================

def build_home_page(projects, accueil, slugs, seo_data, contact_html, social_html, theme_vars, org_jsonld) -> str:
    seo = resolve_seo(seo_data, "projets")

    sommaire_header = ""
    if accueil["sommaire_left"] or accueil["sommaire_right"]:
        sommaire_header = (
            '<h2 class="section-header" id="sommaire-header" style="margin-bottom: 20px;">'
            f'<div id="sommaire-header-left">{esc(accueil["sommaire_left"])}</div>'
            f'<div id="sommaire-header-right">{esc(accueil["sommaire_right"])}</div>'
            "</h2>"
        )
    sommaire_text = (
        f'<div id="sommaire-text">{esc(accueil["sommaire_text"])}</div>'
        if accueil["sommaire_text"]
        else ""
    )

    cards = []
    for idx, p in enumerate(projects):
        details = []
        if p["sous_titre"]:
            details.append(
                '<div class="card-line card-subtitle-line">'
                f'<span class="card-value card-value-subtitle" title="{esc(p["sous_titre"])}">{esc(p["sous_titre"])}</span>'
                "</div>"
            )
        for label, key in (("Type", "type"), ("Lieu", "lieu"), ("Année", "annee")):
            if p[key]:
                details.append(
                    f'<div class="card-line"><span class="card-label">{label}</span>'
                    f'<span class="card-value" title="{esc(p[key])}">{esc(p[key])}</span></div>'
                )

        loading_attr = "" if idx < 3 else ' loading="lazy"'
        prio_attr = ' fetchpriority="high"' if idx == 0 else ""

        cat_slugs = " ".join(slugify(c) for c in p.get("categories", []) if slugify(c))
        cards.append(
            f'<a class="project-card" href="projets/{esc(p["slug"])}/" '
            f'data-categories="{esc(cat_slugs)}" '
            f'data-id="{esc(p["id"])}" data-titre="{esc(p["titre"])}" data-type="{esc(p["type"])}" '
            f'data-lieu="{esc(p["lieu"])}" data-annee="{esc(p["annee"])}">'
            '<div class="card-img-wrapper">'
            f'<img src="Images/Projet/Projet {esc(p["id"])}/vignette_projet{esc(p["id"])}.webp" '
            f'class="blur-load" onload="this.classList.add(\'loaded\')" alt="Projet {esc(p["titre"])}"'
            f'{loading_attr}{prio_attr} width="800" height="800" '
            'onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}else{this.onerror=null;this.style.display=\'none\';}">'
            "</div>"
            '<div class="card-info">'
            '<div class="card-title-line">'
            f'<h3 class="card-title-text">{esc(p["titre"])}</h3><span class="card-id">{esc(p["id"])}</span>'
            "</div>"
            f'{"".join(details)}'
            "</div>"
            "</a>"
        )

    # Construction dynamique des filtres orientes besoin client (sans bouton vide)
    present_by_slug = {}
    for p in projects:
        for cat_label in p.get("categories", []):
            c_slug = slugify(cat_label)
            if c_slug and c_slug not in present_by_slug:
                present_by_slug[c_slug] = cat_label

    preferred_order = accueil.get("custom_filters") or [label for label, _ in DEFAULT_CLIENT_FILTERS]
    ordered_filters = []
    seen_slugs = set()
    for label in preferred_order:
        c_slug = slugify(label)
        if c_slug in present_by_slug and c_slug not in seen_slugs:
            ordered_filters.append((c_slug, label))
            seen_slugs.add(c_slug)
    for c_slug, label in present_by_slug.items():
        if c_slug not in seen_slugs:
            ordered_filters.append((c_slug, label))
            seen_slugs.add(c_slug)

    filter_buttons = [
        '<button type="button" class="sort-btn filter-btn active-sort" data-filter="all" aria-pressed="true" onclick="filterProjects(\'all\', this)">TOUS</button>'
    ]
    for c_slug, label in ordered_filters:
        filter_buttons.append('<span class="filter-sep" aria-hidden="true">|</span>')
        filter_buttons.append(
            f'<button type="button" class="sort-btn filter-btn" data-filter="{esc(c_slug)}" aria-pressed="false" onclick="filterProjects(\'{esc(c_slug)}\', this)">{esc(label.upper())}</button>'
        )

    filter_bar_html = (
        '            <div class="section-header sort-bar-container filter-bar-container" role="region" aria-label="Filtrer les réalisations">\n'
        f'                <div class="filter-bar-list">{"".join(filter_buttons)}</div>\n'
        '            </div>\n'
    ) if len(ordered_filters) >= 1 else ""

    tagline_html = (
        f'            <p id="home-tagline">{esc(accueil["accroche"])}</p>\n'
        if accueil.get("accroche")
        else ""
    )

    main_html = (
        '        <div id="section-projets" class="page-section active-page">\n'
        f'            {sommaire_header}\n'
        f'            {sommaire_text}\n'
        f'{tagline_html}'
        f'{filter_bar_html}'
        f'            <div class="projects-grid" id="projects-grid">{"".join(cards)}</div>\n'
        '        </div>'
    )

    hash_map = {
        slugs["agence"]: f"{slugs['agence']}/",
        "agence": f"{slugs['agence']}/",
        "colline": f"{slugs['agence']}/",
        "la-colline": f"{slugs['agence']}/",
        slugs["missions"]: f"{slugs['missions']}/",
        "missions": f"{slugs['missions']}/",
        slugs["mentions"]: f"{slugs['mentions']}/",
        "mentions-legales": f"{slugs['mentions']}/",
    }
    for p in projects:
        hash_map[p["slug"]] = f"projets/{p['slug']}/"

    agence_url = f"{slugs['agence']}/"
    missions_url = f"{slugs['missions']}/"

    body_prefix = (
        f'    <header id="hero-cover" data-nb-couv="{accueil["nb_couv"]}">\n'
        '        <img id="hero-bg" class="blur-load" onload="this.classList.add(\'loaded\')" src="Images/Couverture/1.webp" alt="Atelier de la Colline — Agence d\'architecture à Paris 19e" width="1647" height="1235" fetchpriority="high" onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=\'Images/Couverture/1.jpg\';}else{this.onerror=null;}">\n'
        '        <div id="hero-top-band">\n'
        '            <nav class="main-nav hero-nav" aria-label="Navigation d\'ouverture">\n'
        f'                <a href="#projets" onclick="return scrollToProjects(event)">{esc(accueil["btn1"])}</a>\n'
        f'                <a href="{agence_url}">{esc(accueil["btn2"])}</a>\n'
        f'                <a href="{missions_url}">{esc(accueil["btn3"])}</a>\n'
        '            </nav>\n'
        '            <a id="hero-logo-link" href="#projets" aria-label="Atelier de la Colline — Découvrir les projets" onclick="return scrollToProjects(event)">\n'
        '                <div class="mask-logo"></div>\n'
        '            </a>\n'
        '        </div>\n'
        '        <a id="hero-scroll-btn" href="#projets" aria-label="Défiler vers les projets" onclick="return scrollToProjects(event)">\n'
        f'            <span>{esc(accueil["btn1"])}</span>\n'
        '            <span class="arrow-icon icon-down hero-scroll-arrow" aria-hidden="true"></span>\n'
        '        </a>\n'
        '    </header>\n'
        '    <script>\n'
        '    (function() {\n'
        f'        var hashMap = {json.dumps(hash_map, ensure_ascii=False)};\n'
        '        var rawHash = window.location.hash.replace(/^#/, "");\n'
        '        if (rawHash && hashMap[rawHash]) {\n'
        '            window.location.replace(hashMap[rawHash]);\n'
        '        }\n'
        '    })();\n'
        '    </script>'
    )

    extra_head = '\n    <link rel="preload" as="image" href="Images/Couverture/1.webp" fetchpriority="high">'

    return render_layout(
        rel_root="",
        canonical_path="/",
        seo=seo,
        accueil=accueil,
        slugs=slugs,
        contact_html=contact_html,
        social_html=social_html,
        theme_css_vars=theme_vars,
        active_nav="projets",
        show_contact=False,
        main_html=main_html,
        extra_head=extra_head,
        body_prefix=body_prefix,
        body_classes="home-page",
        jsonld_blocks=[org_jsonld],
        is_home=True,
    )


def build_agence_page(colline, team, accueil, slugs, seo_data, contact_html, social_html, theme_vars, org_jsonld) -> str:
    seo = resolve_seo(seo_data, "colline")

    team_cards = []
    for idx, m in enumerate(team):
        team_cards.append(
            f'<div class="team-member" id="team-member-{m["index"]}" role="button" tabindex="0" '
            f'onclick="openTeamLightbox({idx})" onkeydown="if(event.key === \'Enter\' || event.key === \' \') openTeamLightbox({idx})">'
            '<div class="blue-frame"><div class="portrait-placeholder">'
            f'<img src="../Images/Equipe/Profil_{m["index"]}.webp" class="blur-load" onload="this.classList.add(\'loaded\')" '
            f'alt="Portrait de {esc(m["name"])}" loading="lazy" width="800" height="800" '
            f'onerror="if(!this.dataset.tried){{this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}}else{{this.onerror=null;this.style.display=\'none\';this.parentNode.innerHTML=\'PHOTO {m["index"]}\';}}">'
            "</div></div>"
            f'<div class="member-name">{esc(m["name"])}</div>'
            '<div class="expandable-wrapper">'
            f'<div class="expandable-content cv-content"><div class="member-cv">{m["bioHtml"]}</div></div>'
            '<div class="expand-overlay mobile-only" role="button" tabindex="0" aria-label="Développer la section" '
            'onclick="toggleSection(this); event.stopPropagation();" onkeydown="if(event.key === \'Enter\') { toggleSection(this); event.stopPropagation(); }">'
            '<div class="expand-gradient"></div><div class="expand-btn"><div class="arrow-icon icon-down"></div></div>'
            "</div></div></div>"
        )

    main_html = (
        '        <div id="section-colline" class="page-section active-page">\n'
        '            <section class="about-section">\n'
        f'                <h2 class="section-header" id="philo-header"><div>{esc(colline["philo_left"])}</div><div>{esc(colline["philo_right"])}</div></h2>\n'
        f'                <div id="colline-philo">{esc(colline["philo_text"])}</div>\n'
        '            </section>\n'
        '            <section class="about-section" id="approche-1">\n'
        f'                <h2 class="section-header" id="approche-header"><div>{esc(colline["approche_left"])}</div><div>{esc(colline["approche_right"])}</div></h2>\n'
        f'                <div class="text-block" id="colline-approche-1">{colline["approche_1"]}</div>\n'
        '                <div id="photo-approche">\n'
        '                    <div class="blue-frame image-placeholder">\n'
        '                        <img src="../Images/Approche/photo_approche.webp" class="blur-load" onload="this.classList.add(\'loaded\')" alt="Atelier de la Colline - Notre approche et vision de l\'architecture" loading="lazy" width="800" height="800" onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}else{this.onerror=null;this.style.display=\'none\';}">\n'
        '                    </div>\n'
        '                </div>\n'
        '                <div class="expandable-wrapper">\n'
        '                    <div class="expandable-content text-expandable-content">\n'
        f'                        <div class="text-block" style="margin-top: 24px;" id="colline-approche-2">{colline["approche_2"]}</div>\n'
        '                    </div>\n'
        '                    <div class="expand-overlay mobile-only" role="button" tabindex="0" aria-label="Développer la section" onclick="toggleSection(this)" onkeydown="if(event.key === \'Enter\') toggleSection(this)">\n'
        '                        <div class="expand-gradient"></div>\n'
        '                        <div class="expand-btn solid-bg">\n'
        '                            <div class="arrow-icon icon-down"></div>\n'
        '                            <div class="arrow-icon icon-up"></div>\n'
        '                        </div>\n'
        '                    </div>\n'
        '                </div>\n'
        '            </section>\n'
        '            <section class="about-section">\n'
        f'                <h2 class="section-header" id="team-header"><div>{esc(colline["team_left"])}</div><div>{esc(colline["team_right"])}</div></h2>\n'
        f'                <div class="team-grid" id="team-grid-container" data-nosnippet>{"".join(team_cards)}</div>\n'
        '            </section>\n'
        '        </div>'
    )

    body_suffix = (
        '    <div id="team-lightbox" class="lightbox" aria-hidden="true" data-nosnippet>\n'
        '        <div class="lightbox-overlay" onclick="closeTeamLightbox()"></div>\n'
        '        <div class="team-lightbox-content">\n'
        '            <div class="close-btn" role="button" tabindex="-1" aria-label="Fermer" onclick="closeTeamLightbox()" onkeydown="if(event.key === \'Enter\') closeTeamLightbox()">\n'
        '                <div class="icon-close"></div>\n'
        '            </div>\n'
        '            <div class="team-lightbox-card" id="team-lightbox-card"></div>\n'
        '        </div>\n'
        '    </div>\n'
        f'    <script id="team-data" type="application/json">{json.dumps(team, ensure_ascii=False)}</script>'
    )

    return render_layout(
        rel_root="../",
        canonical_path=f"/{slugs['agence']}/",
        seo=seo,
        accueil=accueil,
        slugs=slugs,
        contact_html=contact_html,
        social_html=social_html,
        theme_css_vars=theme_vars,
        active_nav="agence",
        show_contact=True,
        main_html=main_html,
        body_suffix=body_suffix,
        jsonld_blocks=[org_jsonld],
    )


def build_missions_page(missions_html, faq_entries, accueil, slugs, seo_data, contact_html, social_html, theme_vars) -> str:
    seo = resolve_seo(seo_data, "missions")

    jsonld = []
    if faq_entries:
        jsonld.append({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": q,
                    "acceptedAnswer": {"@type": "Answer", "text": a},
                }
                for q, a in faq_entries
            ],
        })

    main_html = (
        '        <div id="section-missions" class="page-section active-page">\n'
        f'            <div id="missions-content">{missions_html}</div>\n'
        '        </div>'
    )

    return render_layout(
        rel_root="../",
        canonical_path=f"/{slugs['missions']}/",
        seo=seo,
        accueil=accueil,
        slugs=slugs,
        contact_html=contact_html,
        social_html=social_html,
        theme_css_vars=theme_vars,
        active_nav="missions",
        show_contact=True,
        main_html=main_html,
        jsonld_blocks=jsonld,
    )


def build_mentions_page(legal_html, accueil, slugs, seo_data, contact_html, social_html, theme_vars) -> str:
    seo = resolve_seo(
        seo_data,
        "general",
        overrides={
            "title": f"{accueil['legal_label']} | Atelier de la Colline",
            "h1": f"{accueil['legal_label']} – Atelier de la Colline",
            "ogTitle": f"{accueil['legal_label']} | Atelier de la Colline",
        },
    )

    main_html = (
        '        <div id="section-mentions" class="page-section active-page" data-nosnippet>\n'
        '            <h2 class="section-header">\n'
        f'                <div id="mentions-header-left">{esc(accueil["legal_label"].upper())}</div>\n'
        '                <div>ATELIER DE LA COLLINE</div>\n'
        '            </h2>\n'
        f'            <div id="mentions-legales-content" class="legal-content">{legal_html}</div>\n'
        '            <div class="back-btn-container">\n'
        f'                <a id="mentions-back-btn" class="back-btn" href="../#projets">{esc(accueil["btn_retour"])}</a>\n'
        '            </div>\n'
        '        </div>'
    )

    return render_layout(
        rel_root="../",
        canonical_path=f"/{slugs['mentions']}/",
        seo=seo,
        accueil=accueil,
        slugs=slugs,
        contact_html=contact_html,
        social_html=social_html,
        theme_css_vars=theme_vars,
        active_nav="mentions",
        show_contact=False,
        main_html=main_html,
        robots_meta="noindex, follow",
    )


def build_project_page(p, all_projects, accueil, slugs, seo_data, contact_html, social_html, theme_vars) -> str:
    page_title, page_h1 = compose_project_seo(p)
    if p.get("desc_seo"):
        page_desc = p["desc_seo"].strip()
    else:
        desc_bits = [x for x in (p["sous_titre"], p["type"], p["surface"], p["lieu"], p["annee"]) if x]
        page_desc = " — ".join(desc_bits) if desc_bits else f"{page_h1} par l'Atelier de la Colline."
    og_img = f"{SITE_URL}/Images/Projet/Projet {p['id']}/0.webp"

    seo = resolve_seo(
        seo_data,
        "projets",
        overrides={
            "title": page_title,
            "desc": page_desc[:160],
            "h1": page_h1,
            "ogTitle": page_title,
            "ogDesc": page_desc[:200],
            "ogImage": og_img,
        },
    )

    is_inf = p["nb_images"] > 1
    copies = 3 if is_inf else 1
    slides = []
    for copy in range(copies):
        for i in range(p["nb_images"]):
            is_eager = i == 0 and copy in (0, 1)
            loading_attr = "" if is_eager else ' loading="lazy"'
            prio_attr = ' fetchpriority="high"' if (i == 0 and copy == 0) else ""
            slides.append(
                '<div class="slide">'
                f'<img src="../../Images/Projet/Projet {esc(p["id"])}/{i}.webp" class="blur-load" '
                f'onload="this.classList.add(\'loaded\')" alt="Architecture {esc(p["titre"])} - Photo {i + 1}"'
                f'{loading_attr}{prio_attr} width="1920" height="1080" '
                'onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}else{this.onerror=null;this.parentElement.remove();}" '
                f'onclick="openLightbox({i})" style="cursor: zoom-in;" role="button" tabindex="0" '
                f'onkeydown="if(event.key === \'Enter\' || event.key === \' \') openLightbox({i})">'
                "</div>"
            )

    arrows_left = (
        '<div class="click-zone zone-left" role="button" tabindex="0" aria-label="Image précédente" '
        'onclick="moveCarousel(this, -1)" onkeydown="if(event.key === \'Enter\' || event.key === \' \') { moveCarousel(this, -1); event.preventDefault(); }">'
        '<div class="arrow-icon icon-left"></div></div>'
        if is_inf
        else ""
    )
    arrows_right = (
        '<div class="click-zone zone-right" role="button" tabindex="0" aria-label="Image suivante" '
        'onclick="moveCarousel(this, 1)" onkeydown="if(event.key === \'Enter\' || event.key === \' \') { moveCarousel(this, 1); event.preventDefault(); }">'
        '<div class="arrow-icon icon-right"></div></div>'
        if is_inf
        else ""
    )

    meta_items = []
    for label, key in (("CLIENT", "client"), ("ÉTAT", "etat"), ("BUDGET", "budget"), ("SURFACE", "surface")):
        if p[key]:
            meta_items.append(f'<div class="key-item"><div class="dot"></div> {label} : {esc(p[key])}</div>')

    others = [o for o in all_projects if o["id"] != p["id"]]
    vignettes_section = ""
    if others:
        v_inf = len(others) > 1
        v_items = (others * 3) if v_inf else others
        v_slides = []
        for o in v_items:
            v_slides.append(
                f'<a class="vignette-slide" href="../{esc(o["slug"])}/">'
                '<div class="vignette-img-container">'
                f'<img src="../../Images/Projet/Projet {esc(o["id"])}/vignette_projet{esc(o["id"])}.webp" '
                f'class="blur-load" onload="this.classList.add(\'loaded\')" alt="Parcourir le projet {esc(o["titre"])}" '
                'loading="lazy" width="800" height="800" '
                'onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}else{this.onerror=null;this.closest(\'.vignette-slide\').remove();}">'
                "</div></a>"
            )
        v_inf_str = "true" if v_inf else "false"
        vignettes_section = (
            '            <div class="project-desc" id="vignettes-outer-container" style="display: grid; align-items: center;">\n'
            '                <div class="project-meta-col desktop-only" style="border: none; position: static;"></div>\n'
            '                <div class="project-body-col">\n'
            '                    <div id="vignettes-section-header">\n'
            '                        <hr style="border: none; border-top: 1px solid var(--color-texte); margin: 0 0 40px 0;">\n'
            '                        <div id="nos-autres-projets-title" style="text-align: center; margin-bottom: 40px; font-family: var(--font-nav); font-size: var(--size-nav); font-weight: var(--weight-nav); text-transform: var(--transform-nav); font-style: var(--style-nav); color: var(--color-texte);">NOS AUTRES PROJETS</div>\n'
            '                    </div>\n'
            '                    <div class="vignettes-wrapper" id="bottom-carousel-wrapper">\n'
            '                        <div class="click-zone" role="button" tabindex="0" aria-label="Projets précédents" onclick="moveVignettes(-1)" onkeydown="if(event.key === \'Enter\' || event.key === \' \') { moveVignettes(-1); event.preventDefault(); }" style="position:relative; width:auto;"><div class="arrow-icon icon-left"></div></div>\n'
            '                        <div class="vignettes-viewport" data-is-animating="false">\n'
            f'                            <div class="vignettes-track" id="vignettes-track" data-infinite="{v_inf_str}">{"".join(v_slides)}</div>\n'
            '                        </div>\n'
            '                        <div class="click-zone" role="button" tabindex="0" aria-label="Projets suivants" onclick="moveVignettes(1)" onkeydown="if(event.key === \'Enter\' || event.key === \' \') { moveVignettes(1); event.preventDefault(); }" style="position:relative; width:auto;"><div class="arrow-icon icon-right"></div></div>\n'
            '                    </div>\n'
            '                </div>\n'
            '                <div class="desktop-only"></div>\n'
            '            </div>'
        )

    inf_str = "true" if is_inf else "false"
    main_html = (
        '        <div id="section-projet-detail" class="page-section active-page">\n'
        f'            <article class="project" id="project-{esc(p["id"])}" data-project-id="{esc(p["id"])}" data-nb-images="{p["nb_images"]}">\n'
        '                <h2 class="project-header">\n'
        f'                    <div>{esc(p["id"])}</div>\n'
        f'                    <div>{esc(p["titre"])}</div>\n'
        f'                    <div>{esc(p["type"])}</div>\n'
        f'                    <div>{esc(p["lieu"])}</div>\n'
        f'                    <div>{esc(p["annee"])}</div>\n'
        '                </h2>\n'
        '                <div class="carousel-outer">\n'
        f'                    {arrows_left}\n'
        '                    <div class="carousel-viewport" data-current-index="0" data-is-animating="false">\n'
        f'                        <div class="carousel-track" data-infinite="{inf_str}">{"".join(slides)}</div>\n'
        '                    </div>\n'
        f'                    {arrows_right}\n'
        '                </div>\n'
        '                <div class="project-desc">\n'
        '                    <div class="project-meta-col">\n'
        f'                        <div class="project-desc-id">{esc(p["sous_titre"])}</div>\n'
        f'                        <div class="key-points">{"".join(meta_items)}</div>\n'
        '                    </div>\n'
        '                    <div class="project-body-col">\n'
        f'                        <div class="project-text">{p["paragraphs_html"]}</div>\n'
        '                        <div class="back-btn-container">\n'
        f'                            <a class="back-btn" href="../../#projets">{esc(accueil["btn_retour"])}</a>\n'
        '                        </div>\n'
        '                    </div>\n'
        '                </div>\n'
        '            </article>\n'
        f'{vignettes_section}\n'
        '        </div>'
    )

    body_suffix = (
        '    <div id="lightbox" class="lightbox" aria-hidden="true">\n'
        '        <div class="lightbox-overlay" onclick="closeLightbox()"></div>\n'
        '        <div class="lightbox-content">\n'
        '            <div class="close-btn" role="button" tabindex="-1" aria-label="Fermer" onclick="closeLightbox()" onkeydown="if(event.key === \'Enter\') closeLightbox()">\n'
        '                <div class="icon-close"></div>\n'
        '            </div>\n'
        '            <div class="click-zone zone-left" role="button" tabindex="-1" aria-label="Image précédente" onclick="moveLightbox(-1)" onkeydown="if(event.key === \'Enter\') moveLightbox(-1)">\n'
        '                <div class="arrow-icon icon-left"></div>\n'
        '            </div>\n'
        '            <div class="click-zone zone-right" role="button" tabindex="-1" aria-label="Image suivante" onclick="moveLightbox(1)" onkeydown="if(event.key === \'Enter\') moveLightbox(1)">\n'
        '                <div class="arrow-icon icon-right"></div>\n'
        '            </div>\n'
        '            <img id="lightbox-img" class="blur-load" onload="this.classList.add(\'loaded\')" src="" alt="Image plein écran" style="max-width:100%; max-height:100%; object-fit:contain;" width="1920" height="1080" onerror="if(!this.dataset.tried){this.dataset.tried=\'1\';this.src=this.src.replace(\'.webp\',\'.jpg\');}else{this.onerror=null;}">\n'
        '        </div>\n'
        '    </div>'
    )

    extra_head = f'\n    <link rel="preload" as="image" href="../../Images/Projet/Projet {esc(p["id"])}/0.webp" fetchpriority="high">'

    canonical_path = f"/projets/{p['slug']}/"
    jsonld = [
        {
            "@context": "https://schema.org",
            "@type": "CreativeWork",
            "name": p["titre"],
            "description": page_desc,
            "image": og_img,
            "url": f"{SITE_URL}{canonical_path}",
            "headline": page_h1,
            "creator": {
                "@type": "ArchitecturalFirm",
                "@id": f"{SITE_URL}/#organization",
                "name": "Atelier de la Colline",
                "url": f"{SITE_URL}/",
            },
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": accueil["btn1"], "item": f"{SITE_URL}/"},
                {"@type": "ListItem", "position": 2, "name": p["titre"], "item": f"{SITE_URL}{canonical_path}"},
            ],
        },
    ]

    return render_layout(
        rel_root="../../",
        canonical_path=canonical_path,
        seo=seo,
        accueil=accueil,
        slugs=slugs,
        contact_html=contact_html,
        social_html=social_html,
        theme_css_vars=theme_vars,
        active_nav="projets",
        show_contact=False,
        main_html=main_html,
        extra_head=extra_head,
        body_suffix=body_suffix,
        jsonld_blocks=jsonld,
    )


def build_404_page(accueil, slugs, seo_data, contact_html, social_html, theme_vars) -> str:
    seo = resolve_seo(
        seo_data,
        "general",
        overrides={
            "title": "Page introuvable | Atelier de la Colline",
            "h1": "Page introuvable – Atelier de la Colline",
        },
    )
    main_html = (
        '        <div class="page-section active-page">\n'
        '            <h2 class="section-header"><div>404</div><div>PAGE INTROUVABLE</div></h2>\n'
        '            <div class="not-found-box">\n'
        "                <p>La page demandée n'existe pas ou a été déplacée.</p>\n"
        f'                <a class="back-btn" href="/">{esc(accueil["btn_retour"])}</a>\n'
        '            </div>\n'
        '        </div>'
    )
    return render_layout(
        rel_root="/",
        canonical_path="/",
        seo=seo,
        accueil=accueil,
        slugs=slugs,
        contact_html=contact_html,
        social_html=social_html,
        theme_css_vars=theme_vars,
        active_nav="",
        show_contact=False,
        main_html=main_html,
        robots_meta="noindex, nofollow",
    )


def build_sitemap(urls: list) -> str:
    today = datetime.date.today().isoformat()
    entries = []
    for path, priority in urls:
        entries.append(
            "  <url>\n"
            f"    <loc>{esc(SITE_URL + path)}</loc>\n"
            f"    <lastmod>{today}</lastmod>\n"
            f"    <priority>{priority}</priority>\n"
            "  </url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


# ==================== COPIE DES FICHIERS STATIQUES (--output) ====================

FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}
ALLOWED_ROOT_FILES = {
    "CNAME",
    "robots.txt",
    "llms.txt",
    "favicon.ico",
    "favicon.png",
    "site.webmanifest",
    "manifest.json",
    "browserconfig.xml",
    "BingSiteAuth.xml",
}


def is_allowed_root_file(filename: str) -> bool:
    if filename in ALLOWED_ROOT_FILES:
        return True
    # Cle IndexNow (ex: 32 caracteres hexadecimaux + .txt)
    if re.fullmatch(r"[0-9a-fA-F]{16,128}\.txt", filename):
        return True
    # Fichiers de verification Google Search Console
    if re.fullmatch(r"google[0-9a-fA-F]+\.html", filename):
        return True
    return False


def copy_static_to_output(src_root: Path, out_root: Path):
    """Copie uniquement les ressources publiques necessaires au rendu web.
    Exclut volontairement Texte/, Couleur/, Typo/recap_typo.txt et les fichiers sources (.py, .md, .bat)."""
    if out_root.resolve() == src_root.resolve():
        return
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    # 1. Images et assets (CSS/JS)
    for d in ("Images", "assets"):
        src_d = src_root / d
        if src_d.is_dir():
            shutil.copytree(src_d, out_root / d)

    # 2. Polices uniquement dans Typo/ (exclut recap_typo.txt et notes)
    typo_dir = src_root / "Typo"
    if typo_dir.is_dir():
        for font_file in typo_dir.rglob("*"):
            if font_file.is_file() and font_file.suffix.lower() in FONT_EXTENSIONS:
                rel = font_file.relative_to(src_root)
                dest = out_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(font_file, dest)

    # 3. Fichiers techniques autorises a la racine (CNAME, robots.txt, llms.txt, IndexNow, verifications)
    for item in src_root.iterdir():
        if item.is_file() and is_allowed_root_file(item.name):
            shutil.copy2(item, out_root / item.name)


def write_page(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def should_pause_on_exit(args) -> bool:
    if args.pause:
        return True
    if args.no_pause or args.output:
        return False
    if os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI"):
        return False
    # Sur Windows, si lance par double-clic hors terminal VS Code / Windows Terminal / cmd existant
    if os.name == "nt":
        if os.environ.get("TERM_PROGRAM") or os.environ.get("WT_SESSION") or os.environ.get("PROMPT"):
            return False
        return True
    return False


def main():
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Génère les pages HTML statiques d'Atelier de la Colline.")
    parser.add_argument(
        "--source",
        default=str(script_dir),
        help="Dossier source du site (par défaut : dossier contenant build.py)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Dossier de sortie séparé (ex: _site pour GitHub Actions, sans exposer Texte/ ni Couleur/)",
    )
    parser.add_argument("--pause", action="store_true", help="Garde la fenêtre ouverte à la fin (raccourci Windows)")
    parser.add_argument("--no-pause", action="store_true", help="Ne met jamais en pause à la fin")
    args = parser.parse_args()

    pause_end = should_pause_on_exit(args)

    try:
        src_root = Path(args.source).resolve()
        out_root = Path(args.output).resolve() if args.output else src_root

        if out_root != src_root:
            copy_static_to_output(src_root, out_root)

        accueil = parse_accueil(src_root)
        slugs = {
            "agence": slugify(accueil["btn2"]) or "agence",
            "missions": slugify(accueil["btn3"]) or "missions",
            "mentions": slugify(accueil["legal_label"]) or "mentions-legales",
        }
        seo_data = parse_seo(src_root)
        contact_html, contact_meta = parse_contact_details(src_root, accueil["contact_fallback"])
        social_html, social_urls = parse_reseaux(src_root)
        org_jsonld = build_org_jsonld(contact_meta, social_urls)
        colline = parse_colline(src_root)
        team = parse_team(src_root)
        missions_html, faq_entries = parse_missions_md(src_root)
        legal_html = parse_legal_md(src_root)
        projects = load_all_projects(src_root)

        theme_vars_dict = {}
        theme_vars_dict.update(parse_colors(src_root))
        theme_vars_dict.update(parse_typo(src_root))
        theme_vars = " ".join(f"{k}: {v};" for k, v in theme_vars_dict.items())

        generated = []

        write_page(
            out_root / "index.html",
            build_home_page(projects, accueil, slugs, seo_data, contact_html, social_html, theme_vars, org_jsonld),
        )
        generated.append("/")

        write_page(
            out_root / slugs["agence"] / "index.html",
            build_agence_page(colline, team, accueil, slugs, seo_data, contact_html, social_html, theme_vars, org_jsonld),
        )
        generated.append(f"/{slugs['agence']}/")

        write_page(
            out_root / slugs["missions"] / "index.html",
            build_missions_page(missions_html, faq_entries, accueil, slugs, seo_data, contact_html, social_html, theme_vars),
        )
        generated.append(f"/{slugs['missions']}/")

        write_page(
            out_root / slugs["mentions"] / "index.html",
            build_mentions_page(legal_html, accueil, slugs, seo_data, contact_html, social_html, theme_vars),
        )
        generated.append(f"/{slugs['mentions']}/")

        sitemap_urls = [
            ("/", "1.0"),
            (f"/{slugs['agence']}/", "0.8"),
            (f"/{slugs['missions']}/", "0.8"),
        ]

        for p in projects:
            write_page(
                out_root / "projets" / p["slug"] / "index.html",
                build_project_page(p, projects, accueil, slugs, seo_data, contact_html, social_html, theme_vars),
            )
            p_path = f"/projets/{p['slug']}/"
            generated.append(p_path)
            sitemap_urls.append((p_path, "0.9"))

        write_page(
            out_root / "404.html",
            build_404_page(accueil, slugs, seo_data, contact_html, social_html, theme_vars),
        )

        write_page(out_root / "sitemap.xml", build_sitemap(sitemap_urls))

        print(f"Site genere avec succes dans : {out_root}")
        print(f"Pages generees ({len(generated)}) : {', '.join(generated)}")
        print(f"Sitemap mis a jour ({len(sitemap_urls)} URLs indexables).")
        if out_root != src_root:
            print("Publication securisee : Texte/, Couleur/ et recap_typo.txt exclus de _site.")
    except Exception as exc:
        print(f"\nERREUR lors de la generation du site : {exc}", file=sys.stderr)
        if pause_end:
            try:
                input("\nAppuyez sur Entree pour fermer...")
            except EOFError:
                pass
        sys.exit(1)

    if pause_end:
        try:
            input("\nTermine ! Appuyez sur Entree pour fermer...")
        except EOFError:
            pass


if __name__ == "__main__":
    main()
