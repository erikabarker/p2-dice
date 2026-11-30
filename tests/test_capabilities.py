from p2_dice.capabilities import controller_capabilities
from p2_dice.modules import MODULES


def test_factory_inputs_are_distinct_from_app_reads() -> None:
    cards = {module["code"]: controller_capabilities(module["code"]) for module in MODULES}
    assert all(card["diagnostic_inputs"] and card["source"] for card in cards.values())
    assert {code for code, card in cards.items() if card["app_reads"]} == {"CEM", "ECM", "TCM"}
    assert cards["DEM"]["maintenance"]
    assert cards["TCM"]["owner_preferences"]
    assert cards["CCM"]["experiments"]


def test_candidates_link_to_their_source() -> None:
    for module in MODULES:
        card = controller_capabilities(module["code"])
        for candidate in (*card["maintenance"], *card["owner_preferences"], *card["experiments"]):
            assert candidate["source"].startswith("https://")
