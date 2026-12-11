import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from common.db import get_session
from common.errors import AUTH_RESPONSES, PUBLIC_RESPONSES, ErrorResponse
from common.schemas import Page, Pagination
from common.security import Principal, require_admin

from .schemas import (
    Cuisine,
    MenuItemCreate,
    MenuItemOut,
    MenuItemUpdate,
    RestaurantCreate,
    RestaurantDetail,
    RestaurantOut,
    RestaurantUpdate,
)
from .service import RestaurantService

router = APIRouter()

NOT_FOUND = {404: {"model": ErrorResponse}}


def get_service(session: AsyncSession = Depends(get_session)) -> RestaurantService:
    return RestaurantService(session)


@router.get("/api/restaurants", response_model=Page[RestaurantOut], tags=["restaurants"], summary="Search restaurants (public)",
            responses=PUBLIC_RESPONSES)
async def list_restaurants(
    q: str | None = Query(None, max_length=100, description="Search by name"),
    city: str | None = Query(None, max_length=100),
    cuisine: Cuisine | None = None,
    open_only: bool = False,
    page: Pagination = Depends(),
    service: RestaurantService = Depends(get_service),
) -> Page[RestaurantOut]:
    items, total = await service.list_restaurants(q=q, city=city, cuisine=cuisine, open_only=open_only,
                                                  limit=page.limit, offset=page.offset)
    return Page(items=[RestaurantOut.model_validate(r) for r in items], total=total, limit=page.limit, offset=page.offset)


@router.get("/api/restaurants/{restaurant_id}", response_model=RestaurantDetail, tags=["restaurants"],
            summary="Restaurant with its menu and stock", responses=NOT_FOUND)
async def get_restaurant(restaurant_id: uuid.UUID, service: RestaurantService = Depends(get_service)):
    return await service.get_restaurant(restaurant_id)


@router.post("/api/restaurants", response_model=RestaurantDetail, status_code=status.HTTP_201_CREATED, tags=["restaurants"],
             summary="Create restaurant (admin)", responses=AUTH_RESPONSES)
async def create_restaurant(data: RestaurantCreate, _: Principal = Depends(require_admin), service: RestaurantService = Depends(get_service)):
    return await service.create_restaurant(data)


@router.patch("/api/restaurants/{restaurant_id}", response_model=RestaurantDetail, tags=["restaurants"],
              summary="Open/close restaurant, change prep time (admin)", responses={**AUTH_RESPONSES, **NOT_FOUND})
async def update_restaurant(
    restaurant_id: uuid.UUID, data: RestaurantUpdate, _: Principal = Depends(require_admin), service: RestaurantService = Depends(get_service)
):
    return await service.update_restaurant(restaurant_id, data)


@router.post("/api/restaurants/{restaurant_id}/menu", response_model=MenuItemOut, status_code=status.HTTP_201_CREATED,
             tags=["menu"], summary="Add dish to menu (admin)", responses={**AUTH_RESPONSES, **NOT_FOUND})
async def add_menu_item(
    restaurant_id: uuid.UUID, data: MenuItemCreate, _: Principal = Depends(require_admin), service: RestaurantService = Depends(get_service)
):
    return await service.add_menu_item(restaurant_id, data)


@router.get("/api/menu-items/{item_id}", response_model=MenuItemOut, tags=["menu"], summary="Dish details", responses=NOT_FOUND)
async def get_menu_item(item_id: uuid.UUID, service: RestaurantService = Depends(get_service)):
    return await service.get_menu_item(item_id)


@router.patch("/api/menu-items/{item_id}", response_model=MenuItemOut, tags=["menu"],
              summary="Change price / stock / availability (admin)", responses={**AUTH_RESPONSES, **NOT_FOUND})
async def update_menu_item(
    item_id: uuid.UUID, data: MenuItemUpdate, _: Principal = Depends(require_admin), service: RestaurantService = Depends(get_service)
):
    return await service.update_menu_item(item_id, data)
