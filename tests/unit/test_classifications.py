from scarab.models.classifications import CATEGORIES, RISK_CLASSIFICATIONS, CategoryId, RiskLevel


def test_category_and_risk_catalogs_are_complete_and_independent():
    assert len(CATEGORIES) == 13
    assert len(RISK_CLASSIFICATIONS) == 6
    assert len({category.identifier for category in CATEGORIES}) == len(CATEGORIES)
    assert [int(risk.level) for risk in RISK_CLASSIFICATIONS] == list(range(6))
    assert CategoryId.PURE_MALICE != RiskLevel.PURE_MALICE


def test_restricted_classification_is_documentation_only():
    restricted = next(risk for risk in RISK_CLASSIFICATIONS if risk.level is RiskLevel.PURE_MALICE)
    category = next(
        category for category in CATEGORIES if category.identifier is CategoryId.PURE_MALICE
    )
    assert category.restricted is True
    assert "non-deployable" in restricted.research_restriction
    assert "metadata" in restricted.research_restriction.casefold()
