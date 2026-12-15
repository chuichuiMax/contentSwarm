from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.storage.postgres.models_content import EncyclopediaFile, EncyclopediaShare


class EncyclopediaFileRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, item_id: str) -> EncyclopediaFile | None:
        result = await self.db.execute(select(EncyclopediaFile).where(EncyclopediaFile.id == item_id))
        return result.scalar_one_or_none()

    async def list_items(self) -> list[EncyclopediaFile]:
        result = await self.db.execute(
            select(EncyclopediaFile).order_by(EncyclopediaFile.created_at.desc(), EncyclopediaFile.id.desc())
        )
        return list(result.scalars().all())

    async def create(self, data: dict[str, Any]) -> EncyclopediaFile:
        item = EncyclopediaFile(**data)
        self.db.add(item)
        await self.db.flush()
        return item

    async def delete(self, item: EncyclopediaFile) -> None:
        await self.db.delete(item)
        await self.db.flush()


class EncyclopediaShareRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, share_id: str) -> EncyclopediaShare | None:
        result = await self.db.execute(select(EncyclopediaShare).where(EncyclopediaShare.id == share_id))
        return result.scalar_one_or_none()

    async def create(self, data: dict[str, Any]) -> EncyclopediaShare:
        item = EncyclopediaShare(**data)
        self.db.add(item)
        await self.db.flush()
        return item
