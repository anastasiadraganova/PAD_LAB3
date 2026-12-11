from common.config import BaseServiceSettings


class Settings(BaseServiceSettings):
    service_name: str = "api-gateway"

    auth_service_url: str = "http://auth-service:8000"
    user_service_url: str = "http://user-service:8000"
    restaurant_service_url: str = "http://restaurant-service:8000"
    order_service_url: str = "http://order-service:8000"
    payment_service_url: str = "http://payment-service:8000"
    notification_service_url: str = "http://notification-service:8000"

    delivery_service_url: str = "http://delivery-service:8000"

    redis_url: str = "redis://redis:6379/0"
    jwks_url: str | None = None  # defaults to <auth_service_url>/api/auth/.well-known/jwks.json

    upstream_timeout_seconds: float = 5.0
    upstream_retries: int = 2
    circuit_failure_threshold: int = 5
    circuit_reset_seconds: float = 15.0
    # Kubernetes Service (kube-proxy) balances TCP *connections*, not HTTP requests. With keep-alive the
    # gateway reuses one connection and keeps hitting the same replica. 0 = new connection per request,
    # so every request is balanced across all replicas of a scaled Deployment.
    upstream_keepalive_connections: int = 20

    rate_limit_per_minute: int = 120
    login_rate_limit_per_minute: int = 10

    cors_origins: str = "http://localhost:3100,http://127.0.0.1:3100"  # comma-separated

    @property
    def upstream_urls(self) -> dict[str, str]:
        return {
            "auth": self.auth_service_url,
            "user": self.user_service_url,
            "restaurant": self.restaurant_service_url,
            "order": self.order_service_url,
            "payment": self.payment_service_url,
            "notification": self.notification_service_url,
            "delivery": self.delivery_service_url,
        }

    @property
    def effective_jwks_url(self) -> str:
        return self.jwks_url or f"{self.auth_service_url}/api/auth/.well-known/jwks.json"
