import asyncpg

from schemas.items import Item, ItemCreate, ItemForPredict


class ItemRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def create(self, payload: ItemCreate) -> Item:
        row = await self._pool.fetchrow(
            """
            INSERT INTO items (user_id, name, description, category, images_qty)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id, user_id, name, description, category, images_qty, is_closed
            """,
            payload.user_id,
            payload.name,
            payload.description,
            payload.category,
            payload.images_qty,
        )
        return Item.model_validate(dict(row))

    async def get_by_id(self, item_id: int) -> Item | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, user_id, name, description, category, images_qty, is_closed
            FROM items
            WHERE id = $1
            """,
            item_id,
        )
        return Item.model_validate(dict(row)) if row else None

    async def close(self, item_id: int) -> Item | None:
        row = await self._pool.fetchrow(
            """
            UPDATE items
            SET is_closed = TRUE
            WHERE id = $1
            RETURNING id, user_id, name, description, category, images_qty, is_closed
            """,
            item_id,
        )
        return Item.model_validate(dict(row)) if row else None

    async def get_for_predict(self, item_id: int) -> ItemForPredict | None:
        async with self._pool.acquire() as connection:
            return await self.get_for_predict_on_connection(connection, item_id)

    @staticmethod
    async def get_for_predict_on_connection(
        connection: asyncpg.Connection,
        item_id: int,
    ) -> ItemForPredict | None:
        row = await connection.fetchrow(
            """
            SELECT
                i.id AS item_id,
                u.id AS seller_id,
                u.is_verified AS is_verified_seller,
                i.name,
                i.description,
                i.category,
                i.images_qty
            FROM items AS i
            JOIN users AS u ON u.id = i.user_id
            WHERE i.id = $1
              AND i.is_closed = FALSE
            """,
            item_id,
        )
        return ItemForPredict.model_validate(dict(row)) if row else None
