from decimal import Decimal

from common.config import BaseServiceSettings


class Settings(BaseServiceSettings):
    service_name: str = "order-service"
    database_url: str = "postgresql+asyncpg://orders:orders@localhost:5432/orders"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    jwks_url: str = "http://auth-service:8000/api/auth/.well-known/jwks.json"
    events_queue: str = "order-service.events"

    restaurant_grpc_target: str = "restaurant-service:50051"
    restaurant_grpc_timeout_seconds: float = 3.0
    restaurant_circuit_failure_threshold: int = 5
    restaurant_circuit_reset_seconds: float = 15.0

    currency: str = "MDL"
    delivery_fee: Decimal = Decimal("30.00")
    free_delivery_from: Decimal = Decimal("500.00")
    outbox_poll_interval: float = 0.5
