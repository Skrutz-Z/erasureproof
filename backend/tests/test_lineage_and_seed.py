from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import StoreType
from erasureproof.metrics.metrics import capture
from erasureproof.planner.discovery import Discovery, identifiers
from erasureproof.seed.seeder import Seeder
from erasureproof.storage.database import Database


def test_seed_has_enough_people_and_facts(catalog):
    facts = catalog.facts()
    assert len(catalog.users()) == 3
    assert len(facts) == 30
    assert len({c for f in facts for c in f.canaries}) == sum(len(f.canaries) for f in facts)


def test_every_fact_reaches_every_store(db, catalog):
    stores_of = {}
    records = {r.record_id: r for r in catalog.records()}
    for row in db.all("SELECT * FROM ground_truth"):
        stores_of.setdefault(row["fact_id"], set()).add(records[row["record_id"]].store)
    assert all(stores == set(StoreType) for stores in stores_of.values())


def test_seeding_is_deterministic(db):
    other = Database()
    Seeder(other).run()
    texts = [
        {k: (i.state, i.text) for k, i in capture(ConnectorRegistry.local(d)).items()}
        for d in (db, other)
    ]
    assert texts[0] == texts[1]


def test_lineage_walk_reaches_second_and_third_generation(catalog, db, cardiology):
    found = Discovery(catalog, ConnectorRegistry.local(db)).find(
        "maya", {cardiology.source_id: cardiology.statement}, sweep=False
    )
    by_id = {f.record.record_id: f for f in found}
    assert "ana_maya_cardiology" in by_id  # conversation, memory, profile, export
    assert by_id["sum_maya_1"].shared
    assert by_id["vec_sum_maya_1"].shared  # inherits from the shared summary
    assert not by_id["mem_maya_cardiology"].shared
    assert all(f.record.user_id == "maya" for f in found)


def test_sweep_finds_untracked_copy_without_touching_similar_facts(catalog, db, cardiology):
    found = Discovery(catalog, ConnectorRegistry.local(db)).find(
        "maya", {cardiology.source_id: cardiology.statement}
    )
    swept = {f.record.record_id for f in found if f.found_by == "sweep"}
    assert swept == {"orphan_maya_cardiology_analytics"}  # the dental records stay out


def test_discovery_never_reads_ground_truth_or_canaries(catalog, db, cardiology):
    discovery = Discovery(catalog, ConnectorRegistry.local(db))
    source = {cardiology.source_id: cardiology.statement}
    expected = [f.record.record_id for f in discovery.find("maya", source)]
    db.execute("DELETE FROM ground_truth")
    db.execute("DELETE FROM facts")
    assert [f.record.record_id for f in discovery.find("maya", source)] == expected


def test_identifiers_skip_common_words():
    found = identifiers("I fly to Halden Bay on 2 May on flight QX 7719, owing 2,340 dollars.")
    assert found == {"halden bay", "qx 7719", "2,340"}
