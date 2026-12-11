# Лабораторная работа №3. FoodHub в Docker и Kubernetes

[![CI/CD](https://github.com/anastasiadraganova/PAD_LAB3/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/anastasiadraganova/PAD_LAB3/actions/workflows/ci-cd.yml)

> **Как запустить, остановить и показать на защите** — [ЗАПУСК.md](ЗАПУСК.md) (коротко: `deploy.bat`, `demo.bat`, `undeploy.bat`).
>
> **Полный отчёт** — [report/FoodHub-Lab3-Report.docx](report/FoodHub-Lab3-Report.docx).

## 1. Описание проекта

Здесь приложение FoodHub из лабораторной №2 контейнеризировано и развёрнуто в Kubernetes. FoodHub — система доставки еды по Кишинёву: каталог ресторанов, корзина, заказ, оплата и доставка курьером. Оплата и курьеры симулируются.

В рамках работы сделано:

* оптимизированный Dockerfile для каждого из 8 backend-сервисов и для фронтенда;
* Docker Compose, который поднимает всю систему (20 контейнеров) одной командой;
* Kubernetes-манифесты: Namespace, Deployment, Service, StatefulSet + PVC, ConfigMap, Secret, liveness/readiness/startup-пробы, лимиты ресурсов, init-контейнеры, опциональный HPA;
* скрипты развёртывания (`scripts/deploy.ps1`, `scripts/deploy.sh`) и демонстрации для защиты (`scripts/demo.ps1`);
* доработки кода, без которых в Kubernetes были бы проблемы (раздел 10).

Всё проверено на Docker Desktop 29.7 со встроенным Kubernetes v1.36.1 (kubeadm, один узел). Скрипты поддерживают и Minikube.

## 2. Архитектура

### Приложение

Семь бизнес-сервисов, у каждого своя база данных. Клиент обращается только к API Gateway. Внутри один синхронный вызов gRPC (order → restaurant), всё остальное асинхронно через RabbitMQ. Подробности в [docs/architecture.md](docs/architecture.md).

| Сервис | Хранилище | Назначение |
| --- | --- | --- |
| gateway | Redis | единая точка входа: маршрутизация, проверка JWT, rate limit, агрегация `/api/dashboard` и `/api/status` |
| auth-service | PostgreSQL `auth` | регистрация, вход, выдача JWT (RS256) |
| user-service | PostgreSQL `users` | профили пользователей |
| restaurant-service | PostgreSQL `restaurant` | рестораны, меню, остатки (REST :8000 + gRPC :50051) |
| order-service | PostgreSQL `orders` | заказы, оркестрация саги |
| payment-service | PostgreSQL `payment` | симулятор оплаты |
| delivery-service | PostgreSQL `delivery` | курьеры и симуляция доставки |
| notification-service | MongoDB | журнал уведомлений |
| frontend | — | nginx: статический сайт, проксирует `/api` на gateway |

### В Kubernetes

```mermaid
flowchart TB
    user([Браузер / curl]) -->|NodePort 30080| fe_svc[Service frontend]
    user -->|NodePort 30090| gw_svc[Service gateway]
    fe_svc --> fe[Deployment frontend<br/>1 pod]
    fe -->|http://gateway:8000| gw_svc
    gw_svc --> gw[Deployment gateway<br/>2 pods]
    gw -->|http://auth-service:8000| auth[Deployment auth-service · 2 pods]
    gw --> users[Deployment user-service · 1]
    gw --> rest[Deployment restaurant-service · 1]
    gw -->|http://order-service:8000| order[Deployment order-service · 2 → 3]
    gw --> pay[Deployment payment-service · 1]
    gw --> del[Deployment delivery-service · 1]
    gw --> notif[Deployment notification-service · 1]
    order -->|grpc restaurant-service:50051| rest
    gw --- redis[(Deployment redis)]
    auth --- authdb[(StatefulSet auth-db + PVC)]
    users --- userdb[(StatefulSet user-db + PVC)]
    rest --- restdb[(StatefulSet restaurant-db + PVC)]
    order --- orderdb[(StatefulSet order-db + PVC)]
    pay --- paydb[(StatefulSet payment-db + PVC)]
    del --- deldb[(StatefulSet delivery-db + PVC)]
    notif --- mongo[(StatefulSet notification-db + PVC)]
    auth & order & pay & del -. события .-> mq{{StatefulSet rabbitmq + PVC}}
    mq -. события .-> users & order & pay & del & notif
    cm[[ConfigMap foodhub-config<br/>+ &lt;service&gt;-config]] -.-> auth & order
    sec[[Secret foodhub-secrets<br/>Secret auth-jwt-key]] -.-> auth & order & authdb
```

Почему так:

* **Deployment** — для всех сервисов без состояния: поды взаимозаменяемы, их можно масштабировать и пересоздавать.
* **StatefulSet + PersistentVolumeClaim** — для PostgreSQL, MongoDB и RabbitMQ. У пода стабильное имя (`order-db-0`, `rabbitmq-0`) и свой диск, который переживает перезапуск. Для RabbitMQ стабильное имя обязательно: каталог данных привязан к имени узла `rabbit@rabbitmq-0`.
* **Redis — Deployment без диска**: там только счётчики rate limit, терять их не страшно.
* **Service ClusterIP** — для внутренних сервисов. Для баз данных Service headless (`clusterIP: None`): DNS-имя указывает прямо на единственный под.
* **Service NodePort** — для frontend (30080) и gateway (30090), чтобы до них можно было достучаться с хоста. В продакшене здесь был бы Ingress.
* Все объекты лежат в namespace `foodhub`. `kubectl delete namespace foodhub` удаляет всё разом.

## 3. Используемые технологии

| Что | Чем | Почему |
| --- | --- | --- |
| Сервисы | Python 3.13, FastAPI, SQLAlchemy 2 (async), Alembic, aio-pika, gRPC | из лабораторной №2 |
| Хранилища | PostgreSQL 16, MongoDB 7, Redis 7, RabbitMQ 3.13 | из лабораторной №2 |
| Образы | Docker BuildKit, multi-stage, `python:3.13-slim`, `nginx-unprivileged:1.27-alpine` | раздел 10 |
| Локальный запуск | Docker Compose | один файл, одна команда |
| Оркестрация | Kubernetes 1.36 (Docker Desktop, kubeadm) или Minikube | требование работы |
| Манифесты | YAML + Kustomize (встроен в `kubectl`, `kubectl apply -k`) | Namespace создаётся первым, Secret генерируется из файлов вне Git |
| Проверки | pytest (unit и e2e), hadolint, kubeconform (CI) | |

**Почему Docker Desktop Kubernetes, а не Minikube.** Кластер работает на том же Docker Engine, что и сборка, поэтому собранные образы сразу видны кластеру: не нужны registry, `minikube image load` и отдельная виртуальная машина. Манифесты от этого не зависят. Для Minikube есть `deploy.ps1 -Minikube`: образы собираются прямо в Docker-демоне Minikube.

**Почему Kustomize, а не Helm.** Окружение одно (локальный кластер), шаблонизация не нужна. Kustomize встроен в `kubectl` и решает обе реальные задачи: порядок применения (Namespace первым) и генерацию Secret из локальных файлов. Helm оправдан, когда нужны несколько окружений с разными values или когда приложение распространяется как пакет.

## 4. Установка

Нужно:

* Docker Desktop (Linux containers) с включённым Kubernetes: *Settings → Kubernetes → Create cluster → Kubeadm*. Скриншоты лежат в папке `как установить kuberntes/`;
* `kubectl` (ставится вместе с Docker Desktop);
* для Minikube: `minikube start --cpus 4 --memory 6g`.

Проверка:

```powershell
docker version
kubectl get nodes        # docker-desktop   Ready   control-plane
```

Python на хосте не нужен: всё, что требует Python (генерация секретов, e2e-тесты), запускается в контейнере.

## 5. Запуск

### Kubernetes (основной вариант)

```powershell
.\scripts\deploy.ps1            # Docker Desktop
.\scripts\deploy.ps1 -Minikube  # Minikube
./scripts/deploy.sh             # Linux / macOS
```

Скрипт выполняет четыре шага, их можно сделать и вручную:

```powershell
docker compose build                                   # 1. собрать 9 образов foodhub/<service>:1.0.0
docker run --rm -v "${PWD}:/work" -w /work foodhub/auth-service:1.0.0 python scripts/init_secrets.py   # 2. секреты
kubectl apply -k k8s                                   # 3. все манифесты
kubectl -n foodhub get pods -w                         # 4. дождаться Running 1/1
```

Первый запуск занимает около 65 секунд, если образы уже собраны. Адреса:

| Что | Адрес |
| --- | --- |
| Сайт | http://localhost:30080 |
| Swagger всех сервисов | http://localhost:30090/docs |
| Статус сервисов | http://localhost:30090/api/status |
| RabbitMQ UI | `kubectl -n foodhub port-forward svc/rabbitmq 15672`, затем http://localhost:15672 |

Логин администратора хранится в `.env` (`ADMIN_EMAIL` / `ADMIN_PASSWORD`). Его также показывает `.\scripts\demo.ps1 -Step secrets`.

Удаление: `.\scripts\undeploy.ps1` (удаляет namespace вместе с данными баз).

### Docker Compose (проверка перед Kubernetes)

```powershell
python scripts/init_secrets.py --env-only   # один раз, или start.bat сделает это сам в контейнере
docker compose up --build
```

Порты Compose сдвинуты относительно лабораторной №2, чтобы оба стека могли работать одновременно: сайт http://127.0.0.1:3300, gateway http://127.0.0.1:8300/docs, Grafana :3301, RabbitMQ :15675, сервисы 8301–8307. Остановка: `docker compose down`.

## 6. Configuration

Конфигурация разделена по степени секретности. В образ не зашито ничего, что зависит от окружения.

| Где | Что | В Git? |
| --- | --- | --- |
| `k8s/configmaps/foodhub-config.yaml` → ConfigMap `foodhub-config` | общее: `LOG_LEVEL`, `ENVIRONMENT`, `JWKS_URL`, `RABBITMQ_HOST/PORT`, `DB_PORT` | да |
| там же → ConfigMap `<service>-config` | своё у каждого сервиса: `DB_HOST`, `DB_NAME`, `DB_USER`, `GRPC_PORT`, `SEED_DEMO_DATA`, `DECLINE_ABOVE_AMOUNT`, URL сервисов для gateway… | да |
| `k8s/secrets/secrets.env` → Secret `foodhub-secrets-<hash>` | пароли 7 баз, RabbitMQ, администратора, Grafana | **нет** |
| `k8s/secrets/jwt_private.pem` → Secret `auth-jwt-key-<hash>` | RSA-ключ, которым auth-service подписывает JWT | **нет** |
| `.env` (Compose) | те же пароли для Docker Compose | **нет** |
| `.env.example`, `k8s/secrets/secret.example.yaml` | шаблоны со значением `change-me` | да |

Секреты создаёт `scripts/init_secrets.py`. Пароли генерируются случайно (24 символа, `secrets.choice`), RSA-ключ на 2048 бит. Файлы с секретами перечислены в `.gitignore`, `deploy.ps1` вызывает скрипт сам.

**Как пароль попадает в приложение.** Строку подключения в Git не хранят. Kubernetes собирает её из ConfigMap и Secret:

```yaml
envFrom:
  - configMapRef: {name: order-service-config}       # DB_HOST=order-db, DB_NAME=orders, DB_USER=orders
env:
  - name: DB_PASSWORD
    valueFrom: {secretKeyRef: {name: foodhub-secrets, key: ORDER_DB_PASSWORD}}
  - name: DATABASE_URL                                # $(VAR) раскрывает сам Kubernetes
    value: "postgresql+asyncpg://$(DB_USER):$(DB_PASSWORD)@$(DB_HOST):$(DB_PORT)/$(DB_NAME)"
```

Каждый сервис получает только свой пароль, а не весь Secret целиком.

**Хэш в имени Secret.** Kustomize называет Secret `foodhub-secrets-f6tfg92gm5`, где суффикс — хэш содержимого. Если поменять пароль, получится новое имя, ссылки в Deployment обновятся, и Kubernetes сам перезапустит поды. С ConfigMap без генератора так не работает: после правки нужен `kubectl -n foodhub rollout restart deployment`.

**Secret — это не шифрование.** Значения хранятся в base64, и их может прочитать любой, у кого есть право `get secrets` в namespace. Реальную защиту дают RBAC, шифрование etcd (EncryptionConfiguration) и внешние хранилища: Sealed Secrets, External Secrets + Vault.

## 7. API

Через gateway доступен весь API лабораторной №2: Swagger на http://localhost:30090/docs, примеры в [docs/api.http](docs/api.http). Специально для Kubernetes:

| Эндпоинт | Где | Для чего |
| --- | --- | --- |
| `GET /health` | каждый Python-сервис | **liveness**: процесс жив, зависимости не проверяются |
| `GET /ready` | каждый Python-сервис | **readiness**: доступны БД, RabbitMQ или Redis. Если нет, ответ 503 и под выводится из Service |
| `GET /healthz` | frontend (nginx) | liveness и readiness фронтенда |
| `GET /api/status` | gateway | опрашивает `/ready` всех сервисов, показывает задержку и состояние circuit breaker |
| заголовок `X-Served-By` | каждый ответ | цепочка подов, через которые прошёл запрос: `gateway-86df…-mmm7n, order-service-5677…-tjphj` |

## 8. Примеры использования

Демонстрация для защиты выполняется одним скриптом: сначала всё по шагам с паузами, потом любой шаг отдельно.

```powershell
.\scripts\demo.ps1                 # overview → secrets → api → scale → heal → logs → probes
.\scripts\demo.ps1 -Step scale
```

**Поды, сервисы, деплойменты:**

```powershell
kubectl -n foodhub get pods
kubectl -n foodhub get services
kubectl -n foodhub get deployments
kubectl -n foodhub get statefulsets,pvc
```

**Логи** (JSON, в каждой строке есть `pod` и `request_id`):

```powershell
kubectl -n foodhub logs deploy/gateway --tail=5
kubectl -n foodhub logs -l app=order-service --prefix --tail=3 -c order-service   # все реплики сразу
kubectl -n foodhub logs deploy/order-service -c migrate                            # init-контейнер миграций
```

**Работа API** (шаг `api`): регистрация, вход, заказ и ожидание, пока сага пройдёт по RabbitMQ:

```text
POST /api/orders (Classic burger) -> 201, served by: gateway-86df94d4c6-mmm7n, order-service-5677d4d5b8-tjphj
  order 99bf5f73-…: PENDING_PAYMENT, total 160.00 MDL
  00:42:12 PENDING_PAYMENT
  00:42:14 COURIER_ASSIGNED Ion Rusu
  00:42:22 DELIVERING Ion Rusu
  00:42:34 DELIVERED Ion Rusu
GET /api/notifications -> 6 notifications
```

**Масштабирование:**

```powershell
kubectl -n foodhub scale deployment order-service --replicas=3
kubectl -n foodhub get pods -l app=order-service
```

**Восстановление:**

```powershell
kubectl -n foodhub delete pod <order-service-pod>
kubectl -n foodhub get pods -l app=order-service -w     # ReplicaSet сразу создаёт замену
```

## 9. Тестирование

| Что | Команда | Результат |
| --- | --- | --- |
| e2e на Compose | `docker compose up -d --wait`, затем `pytest tests/e2e` | 2 passed |
| e2e на Kubernetes | `GATEWAY_URL=http://localhost:30090 pytest tests/e2e` | 2 passed (27.6 s) |
| Unit-тесты сервисов | `pytest` в каталоге сервиса (CI, матрица из 9 компонентов) | из лабораторной №2 |
| Линтер Dockerfile | `docker run --rm -i hadolint/hadolint < services/order-service/Dockerfile` | 0 замечаний во всех 9 файлах |
| Манифесты | `kubectl kustomize k8s` и kubeconform `-strict` в CI | |

E2E-тесты читают пароль администратора из `.env`. Без локального Python их можно запустить в контейнере:

```powershell
docker run --rm -v "${PWD}/tests:/tests:ro" -v "${PWD}/.env:/.env:ro" -e GATEWAY_URL=http://host.docker.internal:30090 python:3.13-slim sh -c "pip install -q httpx pytest && pytest -q /tests/e2e"
```

Тесты проходят полный путь: заказ → оплата → курьер → `DELIVERED`, повтор с тем же `Idempotency-Key`, отказ в оплате с возвратом порций на склад.

## 10. Результаты экспериментов

Всё измерено на этой машине: Docker Desktop, 12 vCPU, 7.4 GiB RAM для Docker.

### 10.1 Dockerfile: что изменилось по сравнению с лабораторной №2

| | Лаб. 2 | Лаб. 3 |
| --- | --- | --- |
| Стадии | одна | builder (venv + pip) → runtime (только venv и код) |
| Что попадает в образ | весь каталог сервиса: `tests/`, `Dockerfile`, `pytest.ini`, `requirements.txt` + `/opt/common` с тестами и `build/` + pip | только `app/`, `migrations/`, `alembic.ini` и `/opt/venv` без pip |
| `.dockerignore` | один общий | allow-list на каждый образ (`Dockerfile.dockerignore`): `*`, затем `!` только нужное |
| Контекст сборки order-service | 102 KB | 32 KB |
| Кэш зависимостей | `COPY libs/common` перед `pip install`: любая правка общей библиотеки переустанавливала все пакеты | сначала `requirements.txt` → `pip install`, затем код. Правка кода пересобирает только последние слои (3.3 s вместо полной сборки) |
| Кэш pip | `PIP_NO_CACHE_DIR` | `RUN --mount=type=cache`: кэш живёт в BuildKit, а не в образе |
| Пользователь | `USER app` (имя) | `USER 10001:10001` (число). Kubernetes с `runAsNonRoot: true` не может проверить нечисловое имя и отказывается запускать контейнер |
| Права на код | владелец `app` | владелец root, у приложения только чтение |
| CMD | `sh -c "alembic … && exec uvicorn"` | так же для Compose (exec делает uvicorn PID 1, он получает SIGTERM), в Kubernetes миграции идут в init-контейнере, а CMD заменяется на чистый uvicorn |
| Зависимости | `uvicorn[standard]`, `grpcio` во всех образах | uvicorn + uvloop + httptools (без watchfiles, websockets, dotenv). `grpcio` и `protobuf` только у order и restaurant |

Размеры образов (`docker images` — место на диске; в скобках сжатый размер, то есть сколько скачивается из registry):

| Образ | Лаб. 2 | Лаб. 3 | Δ |
| --- | --- | --- | --- |
| auth-service | 363 MB (85) | 324 MB (75) | −39 MB |
| user / payment / delivery | 362 MB (85) | 323 MB (75) | −39 MB |
| order / restaurant (с gRPC) | 362 MB (85) | 353 MB (83) | −9 MB |
| notification / gateway | 352 MB (83) | 313 MB (73) | −39 MB |
| frontend | nginx + bind mount | 74 MB, код внутри образа | |

Из 313–353 MB примерно 150 MB занимает базовый `python:3.13-slim`. Этот слой общий для всех 8 образов и на диске хранится один раз.

**Альтернативы, которые рассматривались.** `python:3.13-alpine` дал бы ещё около 70 MB, но в нём musl вместо glibc: часть колёс (asyncpg, grpcio, uvloop) пришлось бы собирать из исходников с компилятором, а Python на musl заметно медленнее. Distroless (`gcr.io/distroless/python3`) убрал бы shell, но тогда `sh -c` для Compose и `sleep` в preStop не работают, и сложнее отлаживаться. Slim — разумный компромисс.

### 10.2 Ресурсы: откуда взяты requests и limits

Значения взяты из `docker stats` работающих подов, а не наугад:

| Компонент | Память в работе | requests | limits |
| --- | --- | --- | --- |
| Python-сервис (FastAPI) | 68–91 MiB | 50m / 128Mi | 500m / 256Mi |
| PostgreSQL (`shared_buffers=64MB`) | 29–40 MiB | 25m / 64Mi | 500m / 256Mi |
| MongoDB (`--wiredTigerCacheSizeGB 0.25`) | 154–315 MiB | 50m / 256Mi | 1 CPU / 640Mi |
| RabbitMQ (`vm_memory_high_watermark 300MiB`) | 144–175 MiB | 100m / 192Mi | 1 CPU / 512Mi |
| Redis (`maxmemory 64mb`) | 4–14 MiB | 10m / 16Mi | 200m / 96Mi |
| nginx | 11–13 MiB | 10m / 16Mi | 200m / 64Mi |

`request` примерно равен реальному потреблению: на эти ресурсы планировщик опирается при размещении пода. `limit` с запасом в 2–3 раза: на старте Python и при пиках нагрузки потребление выше. MongoDB и RabbitMQ сами по себе определяют доступную память по RAM узла, а не по limit контейнера. Без явных `wiredTigerCacheSizeGB` и `vm_memory_high_watermark` их убил бы OOMKiller.

**Найдено в эксперименте.** У init-контейнера миграций сначала был limit 200m CPU, и `alembic upgrade head` шёл 17 секунд: Python столько времени импортировал SQLAlchemy при троттлинге CPU. С limit 500m миграция занимает 2–8 секунд. На сумму ресурсов пода это не влияет: init-контейнеры выполняются по очереди, и Kubernetes резервирует `max(init, сумма основных)`.

### 10.3 Масштабирование

`kubectl scale deployment order-service --replicas=3`: третий под готов примерно через 20 секунд (ожидание зависимостей → миграции под advisory-lock → startupProbe → readinessProbe). Затем 12 последовательных запросов `GET /api/orders` через gateway:

```text
4 order-service-5677d4d5b8-kw2rd
4 order-service-5677d4d5b8-rbsmk
4 order-service-5677d4d5b8-tjphj
```

**Проблема, которую пришлось решить.** Service (kube-proxy) балансирует **TCP-соединения**, а не HTTP-запросы. Gateway держит keep-alive соединения к сервисам, поэтому все запросы шли по одному соединению в один под, и новая реплика нагрузку не получала. Решение — настройка `UPSTREAM_KEEPALIVE_CONNECTIONS` (ConfigMap `gateway-config`, в Kubernetes `0`): каждый запрос открывает новое соединение и попадает на случайную реплику. Внутри кластера это стоит меньше миллисекунды. С gRPC та же проблема (HTTP/2 держит одно соединение), поэтому restaurant-service оставлен в одной реплике. Правильные решения в большой системе — client-side балансировка через headless Service или service mesh (Linkerd, Istio), который балансирует на уровне L7.

Почему реплики не мешают друг другу (это заложено ещё в лабораторной №2):

* outbox-relay и симулятор доставки берут строки через `SELECT … FOR UPDATE SKIP LOCKED`, поэтому две реплики не публикуют одно событие дважды;
* консьюмеры RabbitMQ разных реплик читают одну очередь (competing consumers), и каждое сообщение обрабатывается один раз, плюс таблица `processed_events` для идемпотентности;
* лимиты запросов gateway хранятся в Redis и общие для всех реплик;
* JWT-ключ лежит в Secret. Без этого каждая реплика auth-service сгенерировала бы свой ключ, и токен от одной реплики не проходил бы проверку на другой.

Миграции при нескольких репликах: init-контейнеры двух подов стартуют одновременно и могут одновременно создавать таблицы. В `libs/common/common/migrations.py` добавлен `pg_advisory_lock`: первый под мигрирует, второй ждёт, затем видит, что схема уже в `head`.

Автомасштабирование: `k8s/autoscaling/order-service-hpa.yaml` (2–5 реплик при CPU > 70% от request). В Docker Desktop нет metrics-server, поэтому HPA в основной набор не входит, команды установки — в комментарии файла.

### 10.4 Восстановление

`kubectl delete pod order-service-…-kw2rd` в 00:40:36. ReplicaSet сразу видит 2 пода вместо 3 и создаёт `order-service-…-9mrrb`. Новый под в статусе Ready в 00:40:55, через **19 секунд**. Пока он не готов, Service отправляет трафик только на живые реплики, запросы не теряются. Благодаря `preStop: sleep 5` удаляемый под успевает выйти из endpoints раньше, чем uvicorn перестанет принимать соединения.

### 10.5 Health checks: readiness и liveness

Шаг `demo.ps1 -Step probes` останавливает RabbitMQ (`scale statefulset rabbitmq --replicas=0`):

```text
auth-service-…      0/1   Running   0     ← не Ready: убран из Service
order-service-…     0/1   Running   0       RESTARTS = 0: liveness в порядке, перезапуск не нужен
restaurant-service-… 1/1  Running   0     ← брокер ему не нужен, остаётся в работе
```

После `--replicas=1` сервисы сами переподключаются (robust-соединение aio-pika) и снова становятся Ready.

**Найденный баг.** В первой версии сервисы при остановленном RabbitMQ оставались Ready. Проверка `/ready` смотрела на `connection.is_closed`, а robust-соединение не считается закрытым, пока переподключается. Исправлено в `libs/common/common/messaging.py`: теперь проверяется событие `connection.connected`. Этот баг был и в лабораторной №2, и `/api/status` там показывал `up` при упавшем брокере.

Почему пробы разделены именно так:

* `/health` ничего не проверяет, кроме самого процесса. Если бы liveness проверял БД, то при падении PostgreSQL Kubernetes начал бы перезапускать все сервисы по кругу, и это ничего бы не исправило;
* `/ready` проверяет зависимости. Неготовый под просто не получает трафик;
* у gateway readiness проверяет только Redis. Если упал один бэкенд, точка входа не должна исчезать: gateway отвечает 503 по этому маршруту, и срабатывает circuit breaker;
* `startupProbe` даёт до 60 секунд на старт, чтобы liveness не убил медленно стартующий под.

### 10.6 Безопасность контейнеров

Во всех Deployment: `runAsNonRoot`, `runAsUser: 10001`, `readOnlyRootFilesystem: true` (запись только в `emptyDir` `/tmp`), `allowPrivilegeEscalation: false`, `capabilities: drop [ALL]`, `seccompProfile: RuntimeDefault`, `automountServiceAccountToken: false`. То же в Compose: `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`. Перед Kubernetes это проверено на Compose: все 20 контейнеров здоровы с файловой системой только для чтения.

## CI/CD

Конвейер — [.github/workflows/ci-cd.yml](.github/workflows/ci-cd.yml) (GitHub Actions).

**CI** — на каждый push и pull request:

| Job | Что проверяет |
| --- | --- |
| `lint` | `ruff check .` |
| `unit-tests` | pytest для 9 компонентов (матрица) |
| `docker-images` | hadolint всех Dockerfile и сборка 9 образов |
| `k8s-manifests` | `kubectl kustomize k8s` + проверка схем kubeconform |
| `e2e` | вся система в Docker Compose + e2e-тесты |

**CD** — только push в `main` и только если весь CI зелёный:

1. `publish` — образы публикуются в GitHub Container Registry: `ghcr.io/anastasiadraganova/foodhub-<service>:<sha коммита>` и `:latest`.
2. `deploy-staging` — в раннере создаётся одноразовый Kubernetes-кластер (kind). В него разворачиваются именно опубликованные образы: overlay Kustomize подменяет `foodhub/<service>:1.0.0` на `ghcr.io/...:<sha>`. Затем `kubectl apply -k`, ожидание готовности всех подов и e2e-тесты против кластера. Итоговый манифест с закреплёнными тегами сохраняется как артефакт сборки, деплой виден в разделе *Environments → staging*.

В свой локальный кластер GitHub развернуть не может (у него нет доступа к компьютеру), поэтому staging поднимается внутри раннера. Локально тот же результат даёт `deploy.bat`.

## 11. Выводы

1. Контейнеризация потребовала не только написать Dockerfile, но и поменять код. Приложение, которое работало в Compose, в Kubernetes с несколькими репликами вело бы себя неправильно: разные JWT-ключи у реплик auth, гонка миграций, «зелёный» `/ready` без брокера, отсутствие балансировки из-за keep-alive.
2. Multi-stage сборка и allow-list `.dockerignore` уменьшили образы на 9–39 MB и контекст сборки в 3 раза. Главное же — кэш: правка кода больше не переустанавливает зависимости, а в образ не попадают тесты, pip и исходники сборки.
3. Kubernetes даёт декларативную модель: в манифестах описано нужное состояние (2 реплики, вот пробы, вот ресурсы), а контроллеры сами его поддерживают. Удалённый под пересоздаётся за 19 секунд, неготовый выводится из балансировки без перезапуска, масштабирование — одна команда.
4. Конфигурация и секреты вынесены из образа: один и тот же образ `foodhub/order-service:1.0.0` работает в Compose и в Kubernetes, отличаются только переменные окружения.
5. Requests и limits нужно измерять. Значения «на глаз» дали бы либо OOMKill (MongoDB без ограничения кэша), либо 17-секундный старт (init-контейнер с 200m CPU).

## Структура репозитория

```text
.
├── README.md                     ← этот файл (лаб. 3)
├── ЗАПУСК.md                     ← запуск, остановка, демонстрация, все скрипты
├── report/FoodHub-Lab3-Report.docx ← отчёт в Word
├── deploy.bat, demo.bat, undeploy.bat ← Kubernetes двойным щелчком
├── start.bat/.sh, stop.bat/.sh   ← то же в Docker Compose
├── docker-compose.yml            ← вся система одной командой
├── .env.example                  ← шаблон без секретов
├── gateway/        Dockerfile, Dockerfile.dockerignore, app/
├── services/<name>/Dockerfile, Dockerfile.dockerignore, app/, migrations/
├── frontend/       Dockerfile, .dockerignore, nginx.conf, public/
├── libs/common/    общая библиотека (health, логи, миграции, ожидание зависимостей)
├── k8s/
│   ├── kustomization.yaml        ← kubectl apply -k k8s
│   ├── namespace.yaml
│   ├── configmaps/               ← ConfigMap: общий и по сервису
│   ├── secrets/                  ← secret.example.yaml; secrets.env и *.pem генерируются, не в Git
│   ├── deployments/              ← 7 сервисов + gateway + frontend
│   ├── services/                 ← Service для каждого Deployment
│   ├── infrastructure/           ← StatefulSet: 6× PostgreSQL, MongoDB, RabbitMQ; Redis
│   └── autoscaling/              ← HPA (опционально)
├── scripts/
│   ├── deploy.ps1 / deploy.sh    ← сборка + секреты + apply + ожидание
│   ├── demo.ps1                  ← сценарий защиты
│   ├── undeploy.ps1 / .sh
│   └── init_secrets.py
├── tests/e2e/                    ← работают и с Compose, и с Kubernetes
└── docs/                         ← архитектура и примеры API из лаб. 2
```

Dockerfile лежит рядом с кодом сервиса, а не в отдельной папке `docker/`: контекст сборки — корень репозитория (нужна `libs/common`), а `Dockerfile.dockerignore` должен лежать рядом со своим Dockerfile.

## Ответы на вопросы защиты

**Почему приложение разделено именно на такие микросервисы?** Граница сервиса проходит по бизнес-возможности и по владению данными: каталог и склад (restaurant), заказ (order), деньги (payment), курьеры (delivery). У каждого своя база, так что сервисы не связаны через общие таблицы, их можно развёртывать и масштабировать отдельно. Например, нагрузка на заказы растёт в обед, и масштабируется только order-service.

**Как сервисы взаимодействуют?** Снаружи только через gateway (REST). Внутри синхронно идёт только то, что требует ответа сразу (order → restaurant по gRPC: зарезервировать порции). Всё остальное — события RabbitMQ (`order.created` → payment → `payment.succeeded` → order → `order.confirmed` → delivery…). В Kubernetes адреса — DNS-имена Service: `http://payment-service:8000`, `restaurant-service:50051`, `rabbitmq:5672`. Обращений через localhost нет.

**Что произойдёт при падении одного сервиса?** Его под перезапустится (liveness) или будет пересоздан (ReplicaSet). Пока его нет, gateway отвечает 503 только по его маршрутам, circuit breaker перестаёт долбить упавший сервис, `/api/dashboard` возвращает частичный ответ с полем `degraded`. События в RabbitMQ ждут в очереди и обработаются, когда сервис вернётся. Outbox гарантирует, что событие не потеряется, даже если в момент изменения брокер недоступен.

**Как приложение масштабируется?** Горизонтально: `kubectl scale` или HPA добавляет поды, Service распределяет между ними соединения. Это возможно, потому что сервисы stateless: состояние хранится в БД, Redis и RabbitMQ, а конкурентный доступ защищён `SKIP LOCKED` и идемпотентными консьюмерами. Базы в этой работе не масштабируются, для этого нужны реплики PostgreSQL или оператор (CloudNativePG).

**Чем Docker отличается от виртуальной машины?** VM эмулирует целый компьютер со своим ядром ОС (гипервизор, гигабайты, минуты на старт). Контейнер — это обычный процесс хостовой ОС, изолированный механизмами ядра Linux: namespaces отвечают за то, что процесс видит (свои PID, сеть, файловую систему), cgroups — за то, сколько ресурсов он может взять. Ядро общее, поэтому контейнер стартует за доли секунды и весит десятки мегабайт. Изоляция слабее, чем у VM: уязвимость ядра затрагивает все контейнеры, поэтому важны non-root, drop capabilities и seccomp. На Windows Docker Desktop запускает одну лёгкую Linux-VM (WSL 2), а контейнеры работают уже в ней.

**Зачем нужен Kubernetes?** Docker запускает контейнеры на одной машине. Kubernetes управляет ими на кластере и поддерживает заявленное состояние: перезапускает упавшие, распределяет поды по узлам с учётом ресурсов, балансирует трафик, обновляет без простоя (rolling update), масштабирует, хранит конфигурацию и секреты. Compose хорош для разработки, но не восстанавливает поды на других узлах, не делает rolling update и не знает о readiness.

**Что делает Deployment?** Описывает нужное состояние: какой образ, сколько реплик, пробы, ресурсы, стратегию обновления. Deployment создаёт ReplicaSet, который держит ровно N подов. При смене образа создаётся новый ReplicaSet, и поды заменяются постепенно: `maxSurge: 1, maxUnavailable: 0` — сначала новый под должен стать Ready, только потом удаляется старый. Откат: `kubectl rollout undo`.

**Что делает Service?** Даёт постоянное DNS-имя и виртуальный IP (ClusterIP) группе подов, выбранных по метке (`selector: app: order-service`). Поды появляются и исчезают, их IP меняются, а адрес `order-service:8000` остаётся тем же. kube-proxy распределяет соединения между подами, которые сейчас Ready (EndpointSlice). Типы: ClusterIP (внутри кластера), NodePort (порт на узле, как здесь 30080/30090), LoadBalancer (облачный балансировщик), headless (DNS сразу на поды, как у баз данных).

**Зачем нужны ConfigMap и Secret?** Чтобы один образ работал в любом окружении (12-factor: конфигурация в переменных окружения). ConfigMap хранит несекретные параметры, Secret — пароли и ключи. Secret хранится отдельно, доступ к нему ограничивается RBAC, etcd можно шифровать, а в под можно передать только нужный ключ. Секреты не попадают ни в образ, ни в Git.

**Что происходит при удалении Pod?** Под получает SIGTERM. Его сразу убирают из endpoints Service, `preStop: sleep 5` даёт kube-proxy время это применить, затем uvicorn корректно завершает текущие запросы (`--timeout-graceful-shutdown 20`). ReplicaSet замечает, что подов меньше, чем нужно, и создаёт новый под с новым именем и IP. Тот проходит init-контейнеры и пробы и попадает в Service. Данные не теряются: они в StatefulSet с PVC, а не в поде.

**Как Kubernetes понимает, что сервис работает?** По пробам, которые kubelet выполняет на узле. `startupProbe` (`/health`) — дождаться старта. `livenessProbe` (`/health`) — процесс отвечает; 3 неудачи подряд означают перезапуск контейнера. `readinessProbe` (`/ready`: БД, брокер) — можно ли слать трафик; при неудаче под исключается из Service, но не перезапускается. Для баз данных используются `pg_isready`, `mongosh ping`, `rabbitmq-diagnostics`.
