from __future__ import annotations

from typing import Any

from sqlalchemy import Float, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.services.estate_building_link_tab import apply_link_tab_filter
from yuxi.storage.postgres.models_content import EstateBuilding
from yuxi.utils.datetime_utils import utc_now_naive


def _price_per_sqm_sort_expr():
    """从售价文案中提取数字，用于按单价从高到低排序（「价格待定」等排到最后）。"""
    stripped = func.regexp_replace(EstateBuilding.price_per_sqm, r"[^0-9.]", "", "g")
    return cast(func.nullif(stripped, ""), Float)


class EstateBuildingRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, item_id: str) -> EstateBuilding | None:
        result = await self.db.execute(select(EstateBuilding).where(EstateBuilding.id == item_id))
        return result.scalar_one_or_none()

    async def get_by_code(self, code: str) -> EstateBuilding | None:
        result = await self.db.execute(select(EstateBuilding).where(EstateBuilding.code == code))
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> EstateBuilding | None:
        result = await self.db.execute(select(EstateBuilding).where(EstateBuilding.name == name))
        return result.scalar_one_or_none()

    async def has_any(self) -> bool:
        result = await self.db.execute(select(EstateBuilding.id).limit(1))
        return result.scalar_one_or_none() is not None

    def _apply_filters(
        self,
        query,
        *,
        keyword: str | None = None,
        district: str | None = None,
        city: str | None = None,
        attr: str | None = None,
        building_type: str | None = None,
        link_tab: str | None = None,
    ):
        query = apply_link_tab_filter(query, link_tab)
        if city:
            query = query.where(EstateBuilding.city == city.strip())
        if district:
            query = query.where(EstateBuilding.district == district.strip())
        if attr:
            query = query.where(EstateBuilding.attr == attr.strip())
        if building_type:
            query = query.where(EstateBuilding.type == building_type.strip())
        if keyword:
            escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            query = query.where(
                or_(
                    EstateBuilding.name.ilike(pattern, escape="\\"),
                    EstateBuilding.alias.ilike(pattern, escape="\\"),
                    EstateBuilding.code.ilike(pattern, escape="\\"),
                    EstateBuilding.developer.ilike(pattern, escape="\\"),
                    EstateBuilding.address.ilike(pattern, escape="\\"),
                    EstateBuilding.district.ilike(pattern, escape="\\"),
                    EstateBuilding.company.ilike(pattern, escape="\\"),
                )
            )
        return query

    async def count_items(
        self,
        *,
        keyword: str | None = None,
        district: str | None = None,
        city: str | None = None,
        attr: str | None = None,
        building_type: str | None = None,
        link_tab: str | None = None,
    ) -> int:
        query = self._apply_filters(
            select(func.count()).select_from(EstateBuilding),
            keyword=keyword,
            district=district,
            city=city,
            attr=attr,
            building_type=building_type,
            link_tab=link_tab,
        )
        result = await self.db.execute(query)
        return int(result.scalar_one() or 0)

    async def list_items(
        self,
        *,
        keyword: str | None = None,
        district: str | None = None,
        city: str | None = None,
        attr: str | None = None,
        building_type: str | None = None,
        link_tab: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> list[EstateBuilding]:
        query = self._apply_filters(
            select(EstateBuilding),
            keyword=keyword,
            district=district,
            city=city,
            attr=attr,
            building_type=building_type,
            link_tab=link_tab,
        )
        price_sort = _price_per_sqm_sort_expr()
        query = query.order_by(price_sort.desc().nulls_last(), EstateBuilding.id.desc())
        if offset:
            query = query.offset(max(0, int(offset)))
        if limit is not None:
            query = query.limit(max(1, int(limit)))
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def create(self, data: dict[str, Any]) -> EstateBuilding:
        item = EstateBuilding(**data)
        self.db.add(item)
        await self.db.flush()
        return item

    async def update(self, item: EstateBuilding, data: dict[str, Any]) -> EstateBuilding:
        for key, value in data.items():
            setattr(item, key, value)
        item.updated_at = utc_now_naive()
        await self.db.flush()
        return item

    async def delete(self, item: EstateBuilding) -> None:
        await self.db.delete(item)
        await self.db.flush()
