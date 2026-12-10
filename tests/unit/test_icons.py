from scarab.ui.themes.icon_manager import IconManager


def test_carbon_icon_resources_load_in_all_expected_names(qapp):
    for name in ("home", "catalog", "category", "star", "chip", "document", "locked", "settings"):
        assert not IconManager.icon(name, color="#f4f4f4").isNull(), name
