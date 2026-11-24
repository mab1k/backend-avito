import asyncpg

from schemas.users import User, UserCreate


class UserRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def create(self, payload: UserCreate) -> User:
        row = await self._pool.fetchrow(
            """
            INSERT INTO users (first_name, last_name, is_verified, violations_qty)
            VALUES ($1, $2, $3, $4)
            RETURNING id, first_name, last_name, is_verified, violations_qty
            """,
            payload.first_name,
            payload.last_name,
            payload.is_verified,
            payload.violations_qty,
        )
        return User.model_validate(dict(row))

    async def get_by_id(self, user_id: int) -> User | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, first_name, last_name, is_verified, violations_qty
            FROM users
            WHERE id = $1
            """,
            user_id,
        )
        return User.model_validate(dict(row)) if row else None
