import json
import shutil

import pytest
from pydantic import ValidationError

from app.core.config import PROJECT_ROOT
from scripts.seed_catalog import load_seed


@pytest.mark.parametrize(("case", "filename"), [
    ("duplicate", "coupons"), ("dangling", "orders"), ("NaN", "products"),
    ("Infinity", "products"), ("-0.01", "products"), ("0.001", "products"), ("zero", "coupons"),
])
def test_invalid_source_is_rejected_before_import(tmp_path, case, filename):
    src = PROJECT_ROOT / "data" / "seed"
    shutil.copytree(src / "original", tmp_path / "original")
    shutil.copyfile(src / "original_details.json", tmp_path / "original_details.json")
    path = tmp_path / "original" / f"{filename}.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    if case == "duplicate":
        rows.append(rows[0])
    elif case == "dangling":
        rows[0]["product_id"] = "P999"
    elif case == "zero":
        rows[0]["discount"] = 0
    else:
        rows[0]["price"] = case
    path.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises((ValueError, ValidationError)):
        load_seed("original", tmp_path)


def test_expanded_catalog_content_and_local_media():
    full = load_seed("full").products
    assert len(full) == len({p.name for p in full}) == len({p.review_summary for p in full}) == 120
    assert len({tuple(sorted(p.specifications.items())) for p in full}) >= 115
    assert len({p.selling_points[0].text for p in full}) == 120
    for p in full:
        assert len(p.description) >= 45 and len(p.specifications) >= 3
        image = PROJECT_ROOT / "data" / p.selling_points[0].image.lstrip("/")
        assert image.is_file()
