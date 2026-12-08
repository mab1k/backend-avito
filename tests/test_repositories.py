import pytest

from schemas.items import ItemCreate
from schemas.users import UserCreate


@pytest.mark.integration
def test_create_and_get_user(user_repository, db_loop):
    created = db_loop.run_until_complete(
        user_repository.create(
            UserCreate(
                first_name="Вера",
                last_name="Сидорова",
                is_verified=True,
                violations_qty=2,
            )
        )
    )

    assert created.id > 0
    assert created.first_name == "Вера"
    assert created.is_verified is True
    assert created.violations_qty == 2

    fetched = db_loop.run_until_complete(user_repository.get_by_id(created.id))
    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.last_name == "Сидорова"


@pytest.mark.integration
def test_get_user_not_found(user_repository, db_loop):
    fetched = db_loop.run_until_complete(user_repository.get_by_id(123_456))
    assert fetched is None


@pytest.mark.integration
def test_create_and_get_item(user_repository, item_repository, db_loop):
    user = db_loop.run_until_complete(
        user_repository.create(
            UserCreate(first_name="Глеб", last_name="Кузнецов", is_verified=False)
        )
    )
    item = db_loop.run_until_complete(
        item_repository.create(
            ItemCreate(
                user_id=user.id,
                name="Книга",
                description="Сборник рассказов",
                category=3,
                images_qty=1,
            )
        )
    )

    assert item.id > 0
    assert item.user_id == user.id
    assert item.name == "Книга"
    assert item.images_qty == 1

    fetched = db_loop.run_until_complete(item_repository.get_by_id(item.id))
    assert fetched is not None
    assert fetched.description == "Сборник рассказов"


@pytest.mark.integration
def test_get_for_predict_join(user_repository, item_repository, db_loop):
    user = db_loop.run_until_complete(
        user_repository.create(
            UserCreate(first_name="Даша", last_name="Орлова", is_verified=True)
        )
    )
    item = db_loop.run_until_complete(
        item_repository.create(
            ItemCreate(
                user_id=user.id,
                name="Лампа",
                description="Настольная лампа",
                category=5,
                images_qty=4,
            )
        )
    )

    data = db_loop.run_until_complete(item_repository.get_for_predict(item.id))
    assert data is not None
    assert data.item_id == item.id
    assert data.seller_id == user.id
    assert data.is_verified_seller is True
    assert data.name == "Лампа"
    assert data.images_qty == 4


@pytest.mark.integration
def test_get_for_predict_missing(item_repository, db_loop):
    data = db_loop.run_until_complete(item_repository.get_for_predict(42))
    assert data is None


@pytest.mark.integration
def test_create_item_requires_existing_user(item_repository, db_loop):
    with pytest.raises(Exception):
        db_loop.run_until_complete(
            item_repository.create(
                ItemCreate(
                    user_id=999_999,
                    name="Сирота",
                    description="Без продавца",
                    category=1,
                    images_qty=0,
                )
            )
        )
