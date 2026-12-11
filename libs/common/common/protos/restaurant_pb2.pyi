from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ItemRequest(_message.Message):
    __slots__ = ("menu_item_id", "quantity")
    MENU_ITEM_ID_FIELD_NUMBER: _ClassVar[int]
    QUANTITY_FIELD_NUMBER: _ClassVar[int]
    menu_item_id: str
    quantity: int
    def __init__(self, menu_item_id: _Optional[str] = ..., quantity: _Optional[int] = ...) -> None: ...

class ReserveItemsRequest(_message.Message):
    __slots__ = ("order_id", "restaurant_id", "items")
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    RESTAURANT_ID_FIELD_NUMBER: _ClassVar[int]
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    order_id: str
    restaurant_id: str
    items: _containers.RepeatedCompositeFieldContainer[ItemRequest]
    def __init__(self, order_id: _Optional[str] = ..., restaurant_id: _Optional[str] = ..., items: _Optional[_Iterable[_Union[ItemRequest, _Mapping]]] = ...) -> None: ...

class ReservationRef(_message.Message):
    __slots__ = ("order_id",)
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    order_id: str
    def __init__(self, order_id: _Optional[str] = ...) -> None: ...

class ReservedLine(_message.Message):
    __slots__ = ("menu_item_id", "name", "quantity", "unit_price")
    MENU_ITEM_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    QUANTITY_FIELD_NUMBER: _ClassVar[int]
    UNIT_PRICE_FIELD_NUMBER: _ClassVar[int]
    menu_item_id: str
    name: str
    quantity: int
    unit_price: str
    def __init__(self, menu_item_id: _Optional[str] = ..., name: _Optional[str] = ..., quantity: _Optional[int] = ..., unit_price: _Optional[str] = ...) -> None: ...

class ReservationReply(_message.Message):
    __slots__ = ("order_id", "restaurant_id", "restaurant_name", "lines", "subtotal", "status", "prep_time_minutes")
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    RESTAURANT_ID_FIELD_NUMBER: _ClassVar[int]
    RESTAURANT_NAME_FIELD_NUMBER: _ClassVar[int]
    LINES_FIELD_NUMBER: _ClassVar[int]
    SUBTOTAL_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    PREP_TIME_MINUTES_FIELD_NUMBER: _ClassVar[int]
    order_id: str
    restaurant_id: str
    restaurant_name: str
    lines: _containers.RepeatedCompositeFieldContainer[ReservedLine]
    subtotal: str
    status: str
    prep_time_minutes: int
    def __init__(self, order_id: _Optional[str] = ..., restaurant_id: _Optional[str] = ..., restaurant_name: _Optional[str] = ..., lines: _Optional[_Iterable[_Union[ReservedLine, _Mapping]]] = ..., subtotal: _Optional[str] = ..., status: _Optional[str] = ..., prep_time_minutes: _Optional[int] = ...) -> None: ...
