"""REG-C1 résidu générique — décimales nues jamais recollées en faux montants.

30000,5 -> 300005 (ancien) : la virgule décimale non suivie d'un groupe de
3 chiffres rend le montant ambigu -> aucun candidat (clarification), jamais
un montant inventé. Les milliers cohérents restent lus.
"""

from app.services.transaction_extraction import DeterministicTransactionExtractor, _parse_amount


def test_parse_amount_bare_decimal_is_none():
    assert _parse_amount("30000,5") is None
    assert _parse_amount("2500,75") is None
    assert _parse_amount("30000,500") is None  # 1er groupe >3 + groupe de 3 : ambigu
    assert _parse_amount("1.500,000") is None  # séparateurs mixtes


def test_parse_amount_thousands_still_read():
    assert _parse_amount("30,000") == 30000
    assert _parse_amount("25.500") == 25500
    assert _parse_amount("8500") == 8500
    assert _parse_amount("1,500,000") == 1500000


def _amounts(text):
    extractor = DeterministicTransactionExtractor()
    return [op.amount for op in extractor.extract(text).operations]


def test_generic_bare_decimal_never_books_glued_amount():
    amounts = _amounts("J'ai vendu pour 30000,5 cash")
    assert 300005 not in amounts
    assert 30000500 not in _amounts("J'ai vendu pour 30000,500 cash")


def test_generic_k_and_thousands_unchanged():
    assert _amounts("J'ai vendu pour 2,5k cash") == [2500]
    assert _amounts("J'ai vendu pour 25 500 cash") == [25500]
    assert _amounts("J'ai vendu pour 1,5 million cash") == [1500000]
