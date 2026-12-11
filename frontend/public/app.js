"use strict";

const byId = id => document.getElementById(id);
const statuses = {
  PENDING_PAYMENT: "Ожидает оплаты", CONFIRMED: "Готовится", COURIER_ASSIGNED: "Курьер назначен",
  DELIVERING: "Курьер в пути", DELIVERED: "Доставлен", CANCELLED: "Отменён",
};
const cuisines = {
  italian: "🍕", japanese: "🍣", american: "🍔", moldovan: "🥟", asian: "🍜", georgian: "🥘", other: "🍴",
};
const amount = new Intl.NumberFormat("ru-MD", { maximumFractionDigits: 2 });
const money = cents => amount.format(cents / 100) + " MDL";
const cents = value => Math.round(Number(value) * 100);
const date = new Intl.DateTimeFormat("ru-MD", { dateStyle: "medium", timeStyle: "short" });
const pageSize = 12;
const sessionKey = "foodhub-session";

const state = {
  tokens: JSON.parse(sessionStorage.getItem(sessionKey) || "null"),
  restaurant: null, selectedId: null, selection: 0, search: 0, query: "", offset: 0,
  cartRestaurant: null, cart: new Map(), pendingRequest: null, submitting: false,
  register: false, refreshing: null, orders: [], requestOrders: 0,
};

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(text, className, action, label) {
  const element = node("button", text, className);
  element.type = "button";
  if (label) element.setAttribute("aria-label", label);
  element.addEventListener("click", action);
  return element;
}

function feedback(id, text, error = false) {
  const element = byId(id);
  element.textContent = text;
  element.hidden = !text;
  element.classList.toggle("error", error);
}

function updateSession(tokens) {
  state.tokens = tokens;
  if (tokens) sessionStorage.setItem(sessionKey, JSON.stringify(tokens));
  else sessionStorage.removeItem(sessionKey);
  byId("account").textContent = tokens ? "Выйти" : "Войти";
  byId("refresh-orders").hidden = !tokens;
}

async function readResponse(response) {
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(data?.error?.message || "Ошибка запроса (" + response.status + ")");
    error.status = response.status;
    throw error;
  }
  return data;
}

function send(path, { method = "GET", body, headers = {} } = {}) {
  return fetch(path, {
    method,
    headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

async function refreshSession(previous) {
  if (!state.refreshing) {
    state.refreshing = (async () => {
      try {
        const response = await send("/api/auth/refresh", {
          method: "POST", body: { refresh_token: previous.refresh_token },
        });
        const tokens = await readResponse(response);
        if (state.tokens === previous) updateSession(tokens);
      } catch (error) {
        if (error.status === 401 && state.tokens === previous) updateSession(null);
        throw error;
      }
    })().finally(() => { state.refreshing = null; });
  }
  await state.refreshing;
}

async function api(path, options = {}) {
  const previous = options.auth && state.tokens;
  if (options.auth && !previous) throw new Error("Войди в аккаунт, чтобы продолжить.");
  const withToken = tokens => ({ ...options, headers: { ...options.headers, Authorization: "Bearer " + tokens.access_token } });
  let response = await send(path, previous ? withToken(previous) : options);
  if (response.status === 401 && previous && state.tokens) {
    if (previous === state.tokens) await refreshSession(previous);
    if (state.tokens) response = await send(path, withToken(state.tokens));
  }
  return readResponse(response);
}

async function loadRestaurants() {
  const request = ++state.search;
  const list = byId("restaurant-list");
  list.replaceChildren(node("p", "Загружаем рестораны…", "muted"));
  byId("previous").hidden = true;
  byId("next").hidden = true;
  try {
    const params = new URLSearchParams({ limit: pageSize, offset: state.offset, q: state.query });
    const page = await api("/api/restaurants?" + params);
    if (request !== state.search) return;
    const restaurants = page.items.map(restaurant => {
      const tile = button("", "restaurant", () => loadMenu(restaurant.id));
      tile.dataset.restaurant = restaurant.id;
      tile.setAttribute("aria-pressed", String(state.selectedId === restaurant.id));
      const icon = node("span", cuisines[restaurant.cuisine] || cuisines.other, "cuisine-mark");
      icon.setAttribute("aria-hidden", "true");
      const detail = node("span");
      detail.append(node("strong", restaurant.name), node("small", restaurant.is_open ?
        restaurant.prep_time_minutes + " мин на кухне" : "Закрыт"));
      tile.append(icon, detail);
      return tile;
    });
    list.replaceChildren(...(restaurants.length ? restaurants : [node("p", "Рестораны не найдены.", "muted")]));
    byId("previous").hidden = !state.offset;
    byId("next").hidden = state.offset + pageSize >= page.total;
  } catch {
    if (request !== state.search) return;
    list.replaceChildren(node("p", "Не удалось загрузить рестораны.", "feedback error"),
      button("Повторить", "secondary", loadRestaurants));
  }
}

async function loadMenu(id) {
  const request = ++state.selection;
  state.selectedId = id;
  document.querySelectorAll("[data-restaurant]").forEach(tile => {
    tile.setAttribute("aria-pressed", String(tile.dataset.restaurant === id));
  });
  const menu = byId("menu");
  menu.hidden = false;
  menu.replaceChildren(node("p", "Загружаем меню…", "muted"));
  try {
    const restaurant = await api("/api/restaurants/" + id);
    if (request !== state.selection) return;
    state.restaurant = restaurant;
    renderMenu();
  } catch {
    if (request !== state.selection) return;
    state.restaurant = null;
    menu.replaceChildren(node("p", "Не удалось загрузить меню.", "feedback error"),
      button("Повторить", "secondary", () => loadMenu(id)));
  }
}

function renderMenu() {
  const restaurant = state.restaurant;
  if (!restaurant || restaurant.id !== state.selectedId) return;
  const list = node("div", undefined, "dish-list");
  for (const item of restaurant.menu_items) {
    const dish = node("article", undefined, "dish");
    const copy = node("div");
    copy.append(node("h3", item.name), node("p", item.description, "muted"));
    const actions = node("div", undefined, "dish-actions");
    const available = restaurant.is_open && item.is_available && item.stock > 0;
    const add = button(available ? "Добавить" : "Недоступно", "secondary", () => addItem(restaurant, item));
    const quantity = state.cart.get(item.id)?.quantity || 0;
    add.disabled = !available || quantity >= Math.min(item.stock, 20) || state.submitting;
    actions.append(node("span", money(cents(item.price)), "price"), add);
    dish.append(copy, actions);
    list.append(dish);
  }
  if (!restaurant.menu_items.length) list.append(node("p", "В этом ресторане пока нет блюд.", "muted"));
  byId("menu").replaceChildren(
    node("h2", restaurant.name), node("p", restaurant.address + " · " + restaurant.prep_time_minutes + " мин", "meta"), list,
  );
}

function addItem(restaurant, item) {
  if (state.cartRestaurant && state.cartRestaurant.id !== restaurant.id) {
    if (!window.confirm("Очистить корзину и добавить блюда из «" + restaurant.name + "»?")) return;
    state.cart.clear();
  }
  state.cartRestaurant = restaurant;
  const quantity = (state.cart.get(item.id)?.quantity || 0) + 1;
  state.cart.set(item.id, { ...item, quantity });
  feedback("cart-message", "");
  renderCart();
  renderMenu();
}

function changeQuantity(item, delta) {
  const quantity = item.quantity + delta;
  if (quantity === 0) state.cart.delete(item.id);
  else state.cart.set(item.id, { ...item, quantity });
  if (!state.cart.size) state.cartRestaurant = null;
  feedback("cart-message", "");
  renderCart();
  renderMenu();
}

function renderCart() {
  const items = byId("cart-items");
  const totals = byId("cart-totals");
  const checkout = byId("checkout");
  const count = byId("cart-count");
  count.hidden = totals.hidden = checkout.hidden = !state.cart.size;
  checkout.querySelector("button").disabled = state.submitting;
  byId("address").disabled = state.submitting;
  items.replaceChildren();
  if (!state.cart.size) {
    items.append(node("p", "Добавь блюда из меню ресторана.", "muted"));
    return;
  }

  let subtotal = 0;
  let portions = 0;
  items.append(node("p", state.cartRestaurant.name, "muted"));
  for (const item of state.cart.values()) {
    const lineTotal = item.quantity * cents(item.price);
    const row = node("div", undefined, "cart-item");
    const controls = node("div", undefined, "quantity");
    const minus = button("−", "icon-button", () => changeQuantity(item, -1), "Убрать порцию " + item.name);
    const plus = button("+", "icon-button", () => changeQuantity(item, 1), "Добавить порцию " + item.name);
    minus.disabled = state.submitting;
    plus.disabled = state.submitting || item.quantity >= Math.min(item.stock, 20);
    controls.append(minus, node("span", item.quantity), plus, node("span", money(lineTotal), "price"));
    row.append(node("p", item.name), controls);
    items.append(row);
    subtotal += lineTotal;
    portions += item.quantity;
  }
  const delivery = subtotal >= 50000 ? 0 : 3000;
  count.textContent = portions;
  totals.replaceChildren();
  for (const [label, value] of [["Блюда", subtotal], ["Доставка", delivery], ["Итого", subtotal + delivery]]) {
    const row = node("p");
    row.append(node("span", label), node("strong", money(value)));
    totals.append(row);
  }
}

function authMode(register) {
  state.register = register;
  byId("auth-title").textContent = register ? "Регистрация" : "Войти";
  byId("auth-form").querySelector('[type="submit"]').textContent = register ? "Зарегистрироваться" : "Войти";
  byId("toggle-auth").textContent = register ? "У меня есть аккаунт" : "Создать аккаунт";
  byId("name-field").hidden = !register;
  byId("name").required = register;
  byId("password").minLength = register ? 8 : 1;
  byId("password").autocomplete = register ? "new-password" : "current-password";
  feedback("auth-message", "");
}

function openAuth() {
  authMode(false);
  byId("auth-dialog").showModal();
}

async function authenticate(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('[type="submit"]');
  const { email, password, full_name } = Object.fromEntries(new FormData(form));
  submit.disabled = true;
  byId("toggle-auth").disabled = true;
  try {
    if (state.register) {
      await api("/api/auth/register", { method: "POST", body: { email, password, full_name: full_name.trim() } });
      authMode(false);
    }
    updateSession(await api("/api/auth/login", { method: "POST", body: { email, password } }));
    form.reset();
    byId("auth-dialog").close();
    feedback("cart-message", "");
    await loadOrders();
  } catch (error) {
    feedback("auth-message", error.message, true);
  } finally {
    submit.disabled = false;
    byId("toggle-auth").disabled = false;
  }
}

async function account() {
  if (!state.tokens) {
    openAuth();
    return;
  }
  const tokens = state.tokens;
  updateSession(null);
  state.orders = [];
  state.pendingRequest = null;
  await loadOrders();
  await api("/api/auth/logout", { method: "POST", body: { refresh_token: tokens.refresh_token } }).catch(() => {});
}

async function checkout(event) {
  event.preventDefault();
  if (!state.tokens) {
    feedback("cart-message", "Войди, затем подтверди заказ.");
    openAuth();
    return;
  }
  const address = byId("address").value.trim();
  if (address.length < 5) {
    feedback("cart-message", "Укажи полный адрес доставки.", true);
    return;
  }
  const body = {
    restaurant_id: state.cartRestaurant.id, delivery_address: address,
    items: Array.from(state.cart.values(), item => ({ menu_item_id: item.id, quantity: item.quantity })),
  };
  const signature = JSON.stringify(body);
  if (state.pendingRequest?.signature !== signature) state.pendingRequest = { signature, key: crypto.randomUUID() };
  state.submitting = true;
  byId("account").disabled = true;
  renderCart();
  renderMenu();
  try {
    const order = await api("/api/orders", {
      method: "POST", auth: true, body, headers: { "Idempotency-Key": state.pendingRequest.key },
    });
    state.pendingRequest = null;
    state.cart.clear();
    state.cartRestaurant = null;
    feedback("cart-message", "Заказ принят. Статус доступен в разделе «Мои заказы».");
    await loadOrders();
    if (state.selectedId === order.restaurant_id) void loadMenu(order.restaurant_id);
  } catch (error) {
    feedback("cart-message", error.message, true);
  } finally {
    state.submitting = false;
    byId("account").disabled = false;
    renderCart();
    renderMenu();
  }
}

function renderOrders() {
  const enabled = Boolean(state.tokens);
  const list = byId("order-list");
  list.replaceChildren();
  if (!enabled || !state.orders.length) {
    const message = enabled ? "У тебя пока нет заказов." : "Войди, чтобы посмотреть свои заказы.";
    list.append(node("p", message, "muted"));
    return;
  }
  for (const order of state.orders) {
    const row = node("article", undefined, "order-row");
    const detail = node("div");
    detail.append(node("h3", order.restaurant_name));
    const summary = node("p");
    summary.append(node("span", statuses[order.status] || order.status, "status"),
      node("span", "· " + date.format(new Date(order.created_at)), "muted"));
    detail.append(summary);
    const delivery = [order.courier_name, order.eta_minutes && order.status !== "DELIVERED" ? "около " + order.eta_minutes + " мин" : ""]
      .filter(Boolean).join(" · ");
    if (delivery) detail.append(node("p", delivery, "tracking"));
    if (order.cancel_reason?.startsWith("payment_failed")) detail.append(node("p", "Оплата отклонена.", "tracking"));
    const actions = node("div", undefined, "order-actions");
    actions.append(node("span", money(cents(order.total)), "price"));
    if (["PENDING_PAYMENT", "CONFIRMED"].includes(order.status)) {
      actions.append(button("Отменить", "secondary", () => cancelOrder(order)));
    }
    row.append(detail, actions);
    list.append(row);
  }
}

async function loadOrders() {
  const request = ++state.requestOrders;
  feedback("orders-message", "");
  if (!state.tokens) {
    renderOrders();
    return;
  }
  try {
    const page = await api("/api/orders?limit=20", { auth: true });
    if (request !== state.requestOrders) return;
    state.orders = page.items;
    renderOrders();
  } catch (error) {
    if (request !== state.requestOrders) return;
    renderOrders();
    feedback("orders-message", error.message, true);
  }
}

async function cancelOrder(order) {
  if (!window.confirm("Отменить заказ из «" + order.restaurant_name + "»?")) return;
  try {
    await api("/api/orders/" + order.id + "/cancel", { method: "POST", auth: true });
    await loadOrders();
    if (state.selectedId === order.restaurant_id) void loadMenu(order.restaurant_id);
  } catch (error) {
    await loadOrders();
    feedback("orders-message", error.message, true);
  }
}

byId("search").addEventListener("submit", event => {
  event.preventDefault();
  state.query = byId("query").value.trim();
  state.offset = 0;
  void loadRestaurants();
});
byId("previous").addEventListener("click", () => {
  state.offset = Math.max(0, state.offset - pageSize);
  void loadRestaurants();
});
byId("next").addEventListener("click", () => {
  state.offset += pageSize;
  void loadRestaurants();
});
byId("account").addEventListener("click", account);
byId("close-auth").addEventListener("click", () => byId("auth-dialog").close());
byId("toggle-auth").addEventListener("click", () => authMode(!state.register));
byId("auth-form").addEventListener("submit", authenticate);
byId("checkout").addEventListener("submit", checkout);
byId("refresh-orders").addEventListener("click", loadOrders);
setInterval(() => {
  if (state.tokens && !document.hidden && state.orders.some(order => !["DELIVERED", "CANCELLED"].includes(order.status))) {
    void loadOrders();
  }
}, 3000);

updateSession(state.tokens);
renderCart();
void loadRestaurants();
void loadOrders();

