"""Demo restaurants and menus so the system is usable right after `docker compose up`."""

import logging
import uuid
from decimal import Decimal

from sqlalchemy import func, select

from common.db import Database, utcnow

from .models import MenuItem, Restaurant

logger = logging.getLogger(__name__)

DEMO = [
    ("Pizza Napoli", "italian", "str. Stefan cel Mare 120", 25, [
        ("Margherita", "pizza", "120.00", 50, "Томаты, моцарелла, базилик"),
        ("Quattro Formaggi", "pizza", "165.00", 40, "Четыре сыра"),
        ("Pizza al Tartufo", "pizza", "320.00", 2, "Трюфельный крем, грибы — осталось совсем немного"),
        ("Tiramisu", "dessert", "85.00", 30, "Классический итальянский десерт"),
        ("Limonata", "drink", "45.00", 100, "Домашний лимонад"),
    ]),
    ("Sushi Master", "japanese", "bd. Dacia 27", 35, [
        ("Philadelphia roll", "sushi", "175.00", 40, "Лосось, сливочный сыр, огурец"),
        ("California roll", "sushi", "150.00", 40, "Краб, авокадо, тобико"),
        ("Miso soup", "starter", "60.00", 50, "Мисо, тофу, вакаме"),
        ("Matcha latte", "drink", "70.00", 60, "Зелёный чай матча"),
    ]),
    ("Burger Lab", "american", "str. Pușkin 44", 20, [
        ("Classic burger", "burger", "130.00", 60, "Говядина, чеддер, соус"),
        ("Double bacon", "burger", "190.00", 40, "Двойная котлета, бекон"),
        ("French fries", "starter", "45.00", 100, "Картофель фри"),
        ("Milkshake", "drink", "65.00", 50, "Ванильный милкшейк"),
    ]),
    ("Plăcinte & Co", "moldovan", "str. Ismail 88", 30, [
        ("Plăcintă cu brânză", "main", "35.00", 80, "Плацинда с брынзой"),
        ("Mămăligă cu brânză și smântână", "main", "95.00", 40, "Мамалыга с брынзой и сметаной"),
        ("Zeamă", "starter", "55.00", 40, "Куриный суп"),
        ("Compot", "drink", "25.00", 100, "Домашний компот"),
    ]),
]


async def seed_demo_data(db: Database) -> None:
    async with db.sessionmaker() as session:
        if await session.scalar(select(func.count()).select_from(Restaurant)):
            return
        for name, cuisine, address, prep, dishes in DEMO:
            session.add(
                Restaurant(
                    id=uuid.uuid4(), name=name, cuisine=cuisine, city="Chisinau", address=address,
                    prep_time_minutes=prep, is_open=True, created_at=utcnow(),
                    menu_items=[
                        MenuItem(id=uuid.uuid4(), name=d, category=c, price=Decimal(p), stock=s, description=desc,
                                 is_available=True, created_at=utcnow())
                        for d, c, p, s, desc in dishes
                    ],
                )
            )
        await session.commit()
        logger.info("Demo restaurants seeded")
