"""Canonicalisation téléphone pour l'identité BizSense.

Règles Phase 1:
- Produire un E.164 quand le numéro est clairement identifiable.
- Appliquer le défaut +228 uniquement pour des numéros locaux togolais clairement identifiables.
- Ne jamais deviner en cas d'ambiguïté: retourner un résultat ambigu.
- Ne jamais associer automatiquement des comptes sur simple correspondance.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


TOGO_COUNTRY_CODE = "228"
_TOGO_LOCAL_PREFIXES = ("2", "7", "9")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


@dataclass(frozen=True)
class PhoneCanonicalization:
    raw: str | None
    normalized_input: str | None
    e164: str | None
    is_valid_e164: bool
    is_ambiguous: bool
    reason: str
    assumed_country: str | None = None

    @property
    def key(self) -> str | None:
        """Clé stable pour comparaison/indexation; None si ambigu/invalide."""
        return self.e164


def _clean_raw(raw: str | None) -> str:
    if raw is None:
        return ""
    # Garder + et chiffres pour la trace normalisée, mais ignorer espaces/séparateurs courants.
    return "".join(ch for ch in str(raw).strip() if ch.isdigit() or ch == "+")


def _digits_only(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def is_valid_e164(value: str | None) -> bool:
    return bool(value and _E164_RE.match(value))


def canonicalize_phone_number(
    raw: str | None,
    *,
    default_region: str = "TG",
) -> PhoneCanonicalization:
    """Canonicalise un numéro vers E.164.

    Le défaut +228 n'est appliqué que pour des numéros togolais locaux clairement
    identifiables (8 chiffres, préfixe mobile local connu) ou pour des formes
    internationales togolaises explicites (228XXXXXXXX, +228XXXXXXXX, 00228XXXXXXXX).
    Toute autre forme incomplète/étrangère ambiguë est marquée ambiguë.
    """
    cleaned = _clean_raw(raw)
    if not cleaned:
        return PhoneCanonicalization(raw, None, None, False, True, "empty")

    # Forme déjà E.164 explicite.
    if cleaned.startswith("+"):
        digits = _digits_only(cleaned)
        candidate = f"+{digits}"
        if is_valid_e164(candidate):
            return PhoneCanonicalization(
                raw,
                cleaned,
                candidate,
                True,
                False,
                "already_e164",
                assumed_country="TG" if candidate.startswith("+228") else None,
            )
        return PhoneCanonicalization(raw, cleaned, None, False, True, "invalid_e164")

    digits = _digits_only(cleaned)
    if not digits:
        return PhoneCanonicalization(raw, cleaned, None, False, True, "no_digits")

    # 00228XXXXXXXX -> +228XXXXXXXX
    if digits.startswith("00228") and len(digits) == 13:
        candidate = f"+{digits[2:]}"
        if is_valid_e164(candidate):
            return PhoneCanonicalization(raw, cleaned, candidate, True, False, "intl_00_tg", assumed_country="TG")

    # 228XXXXXXXX -> +228XXXXXXXX (forme Meta/téléphonique togolaise explicite)
    if digits.startswith(TOGO_COUNTRY_CODE) and len(digits) == 11:
        candidate = f"+{digits}"
        if is_valid_e164(candidate):
            return PhoneCanonicalization(raw, cleaned, candidate, True, False, "intl_tg", assumed_country="TG")

    # Numéro local togolais clairement identifiable: 8 chiffres commençant par 2/7/9.
    if default_region.upper() == "TG" and len(digits) == 8 and digits.startswith(_TOGO_LOCAL_PREFIXES):
        candidate = f"+{TOGO_COUNTRY_CODE}{digits}"
        if is_valid_e164(candidate):
            return PhoneCanonicalization(raw, cleaned, candidate, True, False, "local_tg_default", assumed_country="TG")

    # Tout le reste: ne pas deviner le pays.
    return PhoneCanonicalization(raw, cleaned, None, False, True, "ambiguous_or_unknown_country")


def canonicalize_phone_number_or_none(raw: str | None, *, default_region: str = "TG") -> str | None:
    result = canonicalize_phone_number(raw, default_region=default_region)
    return result.e164


def display_phone_e164(e164: str | None) -> str | None:
    """Format lisible stable; n'invente rien si absent/invalide."""
    if not is_valid_e164(e164):
        return None
    return e164


def legacy_normalize_phone_number(value: str | None) -> str:
    """Ancien comportement (compatibilité lecture/lookup).

    Conserve chiffres et +, sans canonicalisation. Utilisé uniquement pour
    retrouver des enregistrements historiques écrits avant la Phase 1.
    """
    if value is None:
        return ""
    return "".join(ch for ch in str(value) if ch.isdigit() or ch == "+").strip()


def phone_lookup_candidates(raw: str | None, *, default_region: str = "TG") -> list[str]:
    """Candidats de lookup du plus fiable au plus permissif.

    N'inclut jamais de forme ambiguë inventée. Sert à retrouver des données
    historiques sans créer de nouvelle association.
    """
    candidates: list[str] = []
    seen: set[str] = set()

    def add(value: str | None) -> None:
        if not value:
            return
        v = value.strip()
        if not v or v in seen:
            return
        seen.add(v)
        candidates.append(v)

    canon = canonicalize_phone_number(raw, default_region=default_region)
    add(canon.e164)
    legacy = legacy_normalize_phone_number(raw)
    add(legacy)
    # Variante digits-only utile pour anciens wa_id Meta sans +
    digits = _digits_only(legacy)
    add(digits)
    if canon.e164 and canon.e164.startswith("+"):
        add(canon.e164[1:])  # 228...
    return candidates
