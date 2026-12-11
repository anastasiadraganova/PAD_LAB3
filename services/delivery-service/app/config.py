from common.config import BaseServiceSettings


class Settings(BaseServiceSettings):
    service_name: str = "delivery-service"
    database_url: str = "postgresql+asyncpg://delivery:delivery@localhost:5432/delivery"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    jwks_url: str = "http://auth-service:8000/api/auth/.well-known/jwks.json"
    events_queue: str = "delivery-service.events"
    outbox_poll_interval: float = 0.5

    # Delivery simulation (seconds of real time instead of real minutes)
    simulation_tick_seconds: float = 2.0
    pickup_after_seconds: int = 8      # kitchen cooks, courier arrives at the restaurant
    deliver_after_seconds: int = 12    # courier rides to the customer
    travel_minutes: int = 15           # added to prep time for the ETA shown to the customer
    seed_couriers: bool = True
