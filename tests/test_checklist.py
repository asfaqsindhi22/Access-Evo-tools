from lca.cp.checklist import checklist_path, clients_dir, initials, load_checklist, save_checklist


def test_checklist_roundtrip_and_hashed_filename():
    contacts = [{"section": "nok", "name": "Bravo Son", "type": "Son", "details": "x", "emergency": True}]
    save_checklist("Alpha  Smith", {"name": "Alpha  Smith", "contacts": contacts})
    p = checklist_path("alpha smith")
    assert p.parent == clients_dir() and p.exists()
    assert "alpha" not in p.name.lower() and "smith" not in p.name.lower()
    assert load_checklist("ALPHA SMITH")["contacts"] == contacts


def test_load_missing_checklist():
    assert load_checklist("Nobody Here") == {"name": "Nobody Here", "contacts": []}


def test_initials():
    assert initials("alpha smith") == "A.S."
    assert initials("  zoë  o'brien-jones ") == "Z.O."
    assert initials("") == "?"
