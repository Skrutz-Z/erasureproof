import pytest

from erasureproof.config import Settings
from erasureproof.domain.models import Fact
from erasureproof.seed.seeder import Seeder
from erasureproof.service import ErasureService
from erasureproof.storage.database import Database
from erasureproof.storage.repository import Catalog


@pytest.fixture(scope="session")
def template() -> Database:
    db = Database()
    Seeder(db).run()
    return db


@pytest.fixture
def db(template: Database) -> Database:
    return template.clone()


@pytest.fixture
def catalog(db: Database) -> Catalog:
    return Catalog(db)


@pytest.fixture
def cardiology(catalog: Catalog) -> Fact:
    return catalog.fact("maya-cardiology")


@pytest.fixture
def hardship(catalog: Catalog) -> Fact:
    return catalog.fact("maya-hardship")


@pytest.fixture
def service(tmp_path) -> ErasureService:
    return ErasureService(Settings(data_dir=tmp_path, assistant_mode="mock", pace_ms=0))
