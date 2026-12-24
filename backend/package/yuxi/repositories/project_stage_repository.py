from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.storage.postgres.models_content import ContentProjectStage
from yuxi.utils.datetime_utils import utc_now_naive


class ProjectStageRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, item_id: str) -> ContentProjectStage | None:
        result = await self.db.execute(select(ContentProjectStage).where(ContentProjectStage.id == item_id))
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> ContentProjectStage | None:
        result = await self.db.execute(select(ContentProjectStage).where(ContentProjectStage.name == name))
        return result.scalar_one_or_none()

    async def has_any(self) -> bool:
        result = await self.db.execute(select(ContentProjectStage.id).limit(1))
        return result.scalar_one_or_none() is not None

    async def count(self) -> int:
        result = await self.db.execute(select(func.count()).select_from(ContentProjectStage))
        return int(result.scalar_one() or 0)

    async def max_sort_order(self) -> int:
        result = await self.db.execute(select(func.max(ContentProjectStage.sort_order)))
        value = result.scalar_one()
        return int(value or 0)

    async def list_items(self) -> list[ContentProjectStage]:
        result = await self.db.execute(
            select(ContentProjectStage).order_by(
                ContentProjectStage.sort_order.asc(),
                ContentProjectStage.created_at.asc(),
                ContentProjectStage.id.asc(),
            )
        )
        return list(result.scalars().all())

    async def list_names(self) -> list[str]:
        return [item.name for item in await self.list_items() if item.name]

    async def create(self, data: dict[str, Any]) -> ContentProjectStage:
        item = ContentProjectStage(**data)
        self.db.add(item)
        await self.db.flush()
        return item

    async def update(self, item: ContentProjectStage, data: dict[str, Any]) -> ContentProjectStage:
        for key, value in data.items():
            setattr(item, key, value)
        item.updated_at = utc_now_naive()
        await self.db.flush()
        return item

    async def delete(self, item: ContentProjectStage) -> None:
        await self.db.delete(item)
        await self.db.flush()
