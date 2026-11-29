import json
from urllib.parse import urlsplit

from p2_dice.modules import MODULES


def test_catalogue_has_unique_codes_and_serializable_dashboard_fields() -> None:
    rows = json.loads(json.dumps(MODULES))
    assert len({row["code"] for row in rows}) == len(rows)
    for module, row in zip(MODULES, rows, strict=True):
        assert set(row) == {
            "code",
            "name",
            "system",
            "reads",
            "controls",
            "source",
            "qualification",
        }
        assert all(row[key] for key in ("code", "name", "system", "qualification"))
        assert isinstance(module["reads"], tuple)
        assert isinstance(module["controls"], tuple)
        assert all(isinstance(value, str) and value for value in (*row["reads"], *row["controls"]))
        assert urlsplit(row["source"]).scheme == "https"
        assert urlsplit(row["source"]).netloc
