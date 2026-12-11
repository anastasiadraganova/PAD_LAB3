import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from common.db import utcnow
from common.errors import BadRequestError, ConflictError, NotFoundError

from .models import MenuItem, Reservation, ReservationLine, Restaurant
from .schemas import MenuItemCreate, MenuItemUpdate, RestaurantCreate, RestaurantUpdate

logger = logging.getLogger(__name__)


class RestaurantService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_restaurants(
        self, *, q: str | None, city: str | None, cuisine: str | None, open_only: bool, limit: int, offset: int
    ) -> tuple[list[Restaurant], int]:
        query = select(Restaurant)
        if q:
            query = query.where(func.lower(Restaurant.name).like(f"%{q.lower()}%"))
        if city:
            query = query.where(func.lower(Restaurant.city) == city.lower())
        if cuisine:
            query = query.where(Restaurant.cuisine == cuisine)
        if open_only:
            query = query.where(Restaurant.is_open.is_(True))
        total = await self.session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = await self.session.scalars(query.order_by(Restaurant.name).limit(limit).offset(offset))
        return list(rows.all()), total

    async def get_restaurant(self, restaurant_id: uuid.UUID) -> Restaurant:
        restaurant = await self.session.scalar(
            select(Restaurant)
            .where(Restaurant.id == restaurant_id)
            .options(selectinload(Restaurant.menu_items))
            .execution_options(populate_existing=True)
        )
        if restaurant is None:
            raise NotFoundError("Restaurant not found", code="restaurant_not_found")
        return restaurant

    async def create_restaurant(self, data: RestaurantCreate) -> Restaurant:
        restaurant = Restaurant(id=uuid.uuid4(), is_open=True, created_at=utcnow(), **data.model_dump())
        self.session.add(restaurant)
        await self.session.commit()
        logger.info("Restaurant created", extra={"restaurant_id": str(restaurant.id)})
        return await self.get_restaurant(restaurant.id)

    async def update_restaurant(self, restaurant_id: uuid.UUID, data: RestaurantUpdate) -> Restaurant:
        restaurant = await self.get_restaurant(restaurant_id)
        for key, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
            setattr(restaurant, key, value)
        await self.session.commit()
        logger.info("Restaurant updated", extra={"restaurant_id": str(restaurant_id)})
        return await self.get_restaurant(restaurant_id)

    async def add_menu_item(self, restaurant_id: uuid.UUID, data: MenuItemCreate) -> MenuItem:
        await self.get_restaurant(restaurant_id)
        item = MenuItem(id=uuid.uuid4(), restaurant_id=restaurant_id, is_available=True, created_at=utcnow(), **data.model_dump())
        self.session.add(item)
        await self.session.commit()
        logger.info("Menu item added", extra={"restaurant_id": str(restaurant_id), "menu_item_id": str(item.id)})
        return item

    async def get_menu_item(self, item_id: uuid.UUID) -> MenuItem:
        item = await self.session.get(MenuItem, item_id)
        if item is None:
            raise NotFoundError("Menu item not found", code="menu_item_not_found")
        return item

    async def update_menu_item(self, item_id: uuid.UUID, data: MenuItemUpdate) -> MenuItem:
        item = await self.get_menu_item(item_id)
        for key, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
            setattr(item, key, value)
        await self.session.commit()
        await self.session.refresh(item)
        return item


@dataclass
class ReservationInfo:
    order_id: uuid.UUID
    restaurant_id: uuid.UUID
    restaurant_name: str
    status: str
    prep_time_minutes: int
    lines: list[ReservationLine] = field(default_factory=list)

    @property
    def subtotal(self) -> Decimal:
        return sum((Decimal(line.unit_price) * line.quantity for line in self.lines), Decimal("0"))


class KitchenService:
    """Stock operations used by order-service over gRPC. All operations are idempotent by order_id."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _info(self, reservation: Reservation) -> ReservationInfo:
        restaurant = await self.session.get(Restaurant, reservation.restaurant_id)
        assert restaurant is not None
        return ReservationInfo(
            reservation.order_id, restaurant.id, restaurant.name, reservation.status,
            restaurant.prep_time_minutes, list(reservation.lines),
        )

    async def reserve(self, order_id: uuid.UUID, restaurant_id: uuid.UUID, items: list[tuple[uuid.UUID, int]]) -> ReservationInfo:
        existing = await self.session.get(Reservation, order_id)
        if existing is not None:
            return await self._info(existing)
        if not items:
            raise BadRequestError("Order must contain at least one item", code="empty_order")

        wanted: dict[uuid.UUID, int] = {}
        for item_id, qty in items:
            if qty < 1 or qty > 20:
                raise BadRequestError("Quantity must be between 1 and 20", code="invalid_quantity")
            wanted[item_id] = wanted.get(item_id, 0) + qty

        restaurant = await self.session.get(Restaurant, restaurant_id)
        if restaurant is None:
            raise NotFoundError("Restaurant not found", code="restaurant_not_found")
        if not restaurant.is_open:
            raise ConflictError(f"{restaurant.name} is closed now", code="restaurant_closed")

        menu = {m.id: m for m in (await self.session.scalars(select(MenuItem).where(MenuItem.id.in_(list(wanted))))).all()}
        for item_id in wanted:
            item = menu.get(item_id)
            if item is None or item.restaurant_id != restaurant_id:
                raise NotFoundError("Menu item not found in this restaurant", code="menu_item_not_found")
            if not item.is_available:
                raise ConflictError(f"{item.name} is not available", code="item_unavailable")

        # All-or-nothing: every conditional decrement must succeed, otherwise the whole transaction is rolled back.
        for item_id, qty in wanted.items():
            result = await self.session.execute(
                update(MenuItem).where(MenuItem.id == item_id, MenuItem.stock >= qty).values(stock=MenuItem.stock - qty)
            )
            if result.rowcount == 0:
                name = menu[item_id].name
                await self.session.rollback()
                raise ConflictError(f"Not enough portions of {name}", code="out_of_stock")

        reservation = Reservation(
            order_id=order_id,
            restaurant_id=restaurant_id,
            status="reserved",
            created_at=utcnow(),
            updated_at=utcnow(),
            lines=[
                ReservationLine(id=uuid.uuid4(), menu_item_id=i, name=menu[i].name, quantity=q, unit_price=menu[i].price)
                for i, q in wanted.items()
            ],
        )
        self.session.add(reservation)
        await self.session.commit()
        logger.info("Portions reserved", extra={"order_id": str(order_id), "items": len(wanted)})
        return await self._info(reservation)

    async def confirm(self, order_id: uuid.UUID) -> ReservationInfo:
        reservation = await self.session.get(Reservation, order_id)
        if reservation is None:
            raise NotFoundError("Reservation not found", code="reservation_not_found")
        if reservation.status == "released":
            raise ConflictError("Reservation was already released", code="reservation_released")
        if reservation.status != "confirmed":
            reservation.status = "confirmed"
            reservation.updated_at = utcnow()
            await self.session.commit()
            logger.info("Kitchen accepted order", extra={"order_id": str(order_id)})
        return await self._info(reservation)

    async def release(self, order_id: uuid.UUID) -> ReservationInfo | None:
        reservation = await self.session.get(Reservation, order_id)
        if reservation is None:
            return None
        if reservation.status != "released":
            for line in reservation.lines:
                await self.session.execute(
                    update(MenuItem).where(MenuItem.id == line.menu_item_id).values(stock=MenuItem.stock + line.quantity)
                )
            reservation.status = "released"
            reservation.updated_at = utcnow()
            await self.session.commit()
            logger.info("Portions released", extra={"order_id": str(order_id)})
        return await self._info(reservation)
