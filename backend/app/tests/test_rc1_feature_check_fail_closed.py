"""REG-M32 : le contrôle par fonctionnalité est fail-closed.

Un modèle sans déclaration `features` (inconnu du catalogue) ne doit
jamais se voir accorder une fonctionnalité par omission.
"""

from app.services.ai_gateway.registry import (
    _VERIFIED_MODELS,
    model_allowed_for_feature,
    model_features,
)
from app.services.ai_gateway.contracts import FEATURE_TRANSCRIBE_AUDIO


def test_unknown_model_is_refused_for_any_feature():
    assert model_features("modele/inconnu") is None
    assert model_allowed_for_feature("modele/inconnu", FEATURE_TRANSCRIBE_AUDIO) is False
    assert model_allowed_for_feature("modele/inconnu", "nimporte-quoi") is False
    assert model_allowed_for_feature("", FEATURE_TRANSCRIBE_AUDIO) is False


def test_every_verified_model_declares_features():
    # Garde-fou : le fail-closed ne doit casser aucun modèle du catalogue.
    for model, info in _VERIFIED_MODELS.items():
        assert "features" in info, f"{model} sans déclaration features"


def test_declared_feature_still_allowed():
    assert (
        model_allowed_for_feature("google/gemini-3.5-transcribe", FEATURE_TRANSCRIBE_AUDIO)
        is True
    )
    assert (
        model_allowed_for_feature("google/gemini-3.5-transcribe", "extract_sale") is False
    )
