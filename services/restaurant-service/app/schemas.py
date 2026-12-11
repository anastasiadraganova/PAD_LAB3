import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Cuisine = Literal["italian", "japanese", "american", "moldovan", "asian", "georgian", "other"]
DishCategory = Literal["starter", "main", "pizza", "sushi", "burger", "dessert", "drink"]


class MenuItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150, examples=["Margherita"])
    description: str = Field("", max_length=1000)
    category: DishCategory = "main"
    price: Decimal = Field(gt=0, max_digits=10, decimal_places=2, examples=["120.00"])
    stock: int = Field(ge=0, le=10_000, description="Portions available today")


class MenuItemUpdate(BaseModel):
    description: str | None = Field(None, max_length=1000)
    price: Decimal | None = Field(None, gt=0, max_digits=10, decimal_places=2)
    stock: int | None = Field(None, ge=0, le=10_000)
    is_available: bool | None = None


class MenuItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    restaurant_id: uuid.UUID
    name: str
    description: str
    category: str
    price: Decimal
    stock: int
    is_available: bool


class RestaurantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200, examples=["Pizza Napoli"])
    cuisine: Cuisine = "other"
    city: str = Field(min_length=1, max_length=100, examples=["Chisinau"])
    address: str = Field(min_length=1, max_length=300)
    prep_time_minutes: int = Field(25, ge=5, le=180)


class RestaurantUpdate(BaseModel):
    is_open: bool | None = None
    prep_time_minutes: int | None = Field(None, ge=5, le=180)
    address: str | None = Field(None, min_length=1, max_length=300)


class RestaurantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    cuisine: str
    city: str
    address: str
    prep_time_minutes: int
    is_open: bool


class RestaurantDetail(RestaurantOut):
    menu_items: list[MenuItemOut]
