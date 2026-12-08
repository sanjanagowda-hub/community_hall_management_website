// Front end for the Community Hall booking system.
// All data (accounts, halls, bookings) lives in the server's database; nothing is stored in the browser.
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

let user = null;          // logged-in account, or null
let halls = [];           // from /api/halls
let bookings = [];        // my bookings (customer) or all bookings (manager)
let availability = {};    // {"2026-12-25": "pending" | "booked"} for the hall + month on the calendar
let calendarMonth = new Date().getMonth();
let calendarYear = new Date().getFullYear();
let selectedDate = "";

const pad = n => String(n).padStart(2, "0");
const dateKey = (year, month, day) => `${year}-${pad(month + 1)}-${pad(day)}`;
const prettyDate = value => new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {day:"numeric",month:"long",year:"numeric"});
const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const isManager = () => user && user.role === "admin";

// ---------------------------------------------------------------- server calls
async function api(path, options = {}) {
  const init = {credentials: "same-origin", method: options.method || "GET", headers: {}};
  if (options.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  let response;
  try {
    response = await fetch(path, init);
  } catch {
    showBanner();
    throw new Error("Cannot reach the booking server.");
  }
  let data = {};
  try { data = await response.json(); } catch { /* not JSON */ }
  if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
  $("#serverBanner").hidden = true;
  return data;
}
function showBanner() {
  const banner = $("#serverBanner");
  banner.innerHTML = location.protocol === "file:"
    ? "This page was opened as a file. Start the server with <code>python3 backend/server.py</code> and open <code>http://localhost:8000</code> instead."
    : "Cannot reach the booking server. Make sure <code>python3 backend/server.py</code> is running.";
  banner.hidden = false;
}
function feedback(message, isError = false) {
  const el = $("#formFeedback");
  el.textContent = message;
  el.classList.toggle("error", isError);
}

// ---------------------------------------------------------------- menu
$("#menuToggle").addEventListener("click", () => $("#navLinks").classList.toggle("open"));
$$(".nav-links a").forEach(link => link.addEventListener("click", () => $("#navLinks").classList.remove("open")));

// ---------------------------------------------------------------- halls
const IMAGE_CLASSES = ["image-one", "image-two", "image-three"];
const IMAGE_TAGS = ["POPULAR CHOICE", "MEETINGS & EVENTS", "SMALL GATHERINGS"];
function renderHalls() {
  $("#hallGrid").innerHTML = halls.map((h, i) => `<article class="hall-card">
    <div class="hall-image ${IMAGE_CLASSES[i % 3]}"><span class="image-tag">${IMAGE_TAGS[i] || "AVAILABLE TO BOOK"}</span><div class="image-building">⌂</div></div>
    <div class="hall-info"><div class="hall-title"><h3>${escapeHTML(h.name)}</h3><span class="capacity">♙ ${h.capacity} guests</span></div>
    <p>${escapeHTML(h.description)}</p>
    <div class="amenities">${h.amenities.map(a => `<span>${escapeHTML(a)}</span>`).join("")}</div>
    <div class="hall-bottom"><span class="location">⌖ ${escapeHTML(h.location)}</span><button class="small-button book-hall" data-hall="${h.id}">Book this hall ↗</button></div></div>
  </article>`).join("") || '<p class="empty-row">No halls are listed yet.</p>';
  $$(".book-hall").forEach(button => button.addEventListener("click", () => {
    $("#hallSelect").value = button.dataset.hall;
    $("#calendarHall").value = button.dataset.hall;
    loadAvailability();
    $("#booking").scrollIntoView({behavior: "smooth"});
  }));
  const options = halls.map(h => `<option value="${h.id}">${escapeHTML(h.name)}</option>`).join("");
  $("#hallSelect").innerHTML = '<option value="">Choose a hall</option>' + options;
  $("#calendarHall").innerHTML = options;
}

// ---------------------------------------------------------------- calendar
function dateStatus(date) { return availability[date] || "available"; }

async function loadAvailability() {
  const hallId = $("#calendarHall").value;
  if (!hallId) { availability = {}; return renderCalendar(); }
  try {
    availability = (await api(`/api/availability?hall_id=${hallId}&month=${calendarYear}-${pad(calendarMonth + 1)}`)).dates;
  } catch { availability = {}; }
  renderCalendar();
}
function renderCalendar() {
  $("#monthLabel").textContent = new Date(calendarYear, calendarMonth, 1).toLocaleDateString(undefined, {month:"long",year:"numeric"});
  const firstDay = new Date(calendarYear, calendarMonth, 1).getDay();
  const daysInMonth = new Date(calendarYear, calendarMonth + 1, 0).getDate();
  const today = new Date(); today.setHours(0,0,0,0);
  const cells = [];
  for (let i = 0; i < firstDay; i++) cells.push("<span></span>");
  for (let day = 1; day <= daysInMonth; day++) {
    const key = dateKey(calendarYear, calendarMonth, day);
    const status = dateStatus(key);
    const past = new Date(calendarYear, calendarMonth, day) < today;
    const disabled = past || status === "booked";
    const classes = ["day", status, selectedDate === key ? "selected" : ""].filter(Boolean).join(" ");
    cells.push(`<button class="${classes}" data-date="${key}" ${disabled ? "disabled" : ""} title="${status}">${day}</button>`);
  }
  $("#calendarDays").innerHTML = cells.join("");
  $$("#calendarDays .day").forEach(button => button.addEventListener("click", () => {
    selectedDate = button.dataset.date;
    $("#bookingDate").value = selectedDate;
    describeSelection();
    renderCalendar();
  }));
}
function describeSelection() {
  $("#selectedDate").textContent = selectedDate
    ? `${prettyDate(selectedDate)} selected — ${dateStatus(selectedDate)}.`
    : "Select an available date to begin.";
}
$("#prevMonth").addEventListener("click", () => { calendarMonth--; if (calendarMonth < 0) { calendarMonth = 11; calendarYear--; } loadAvailability(); });
$("#nextMonth").addEventListener("click", () => { calendarMonth++; if (calendarMonth > 11) { calendarMonth = 0; calendarYear++; } loadAvailability(); });
$("#calendarHall").addEventListener("change", () => { $("#hallSelect").value = $("#calendarHall").value; loadAvailability().then(describeSelection); });
$("#hallSelect").addEventListener("change", () => { if ($("#hallSelect").value) { $("#calendarHall").value = $("#hallSelect").value; loadAvailability().then(describeSelection); } });

const now = new Date();
$("#bookingDate").min = dateKey(now.getFullYear(), now.getMonth(), now.getDate());
$("#bookingDate").addEventListener("change", async e => {
  selectedDate = e.target.value;
  if (selectedDate) {
    const [y, m] = selectedDate.split("-").map(Number);
    calendarYear = y; calendarMonth = m - 1;
    await loadAvailability();
  }
  describeSelection();
  renderCalendar();
});

// ---------------------------------------------------------------- booking form
$("#bookingForm").addEventListener("submit", async event => {
  event.preventDefault();
  if (!user) { openAuth("login"); return; }
  const form = event.currentTarget;
  const f = Object.fromEntries(new FormData(form).entries());
  try {
    await api("/api/bookings", {method: "POST", body: {
      hall_id: Number(f.hall_id), date: f.date, event: f.event, guests: Number(f.guests),
      name: f.name, phone: f.phone, email: f.email, message: f.message,
    }});
  } catch (error) { feedback(error.message, true); return; }
  form.reset();
  fillFromAccount();
  selectedDate = "";
  describeSelection();
  feedback("Your booking request has been saved as PENDING. You can follow it in the dashboard below.");
  await Promise.all([loadAvailability(), loadBookings()]);
});

function fillFromAccount() {
  if (!user) return;
  const form = $("#bookingForm");
  const el = form.elements;
  if (!el.name.value) el.name.value = user.name;
  if (!el.phone.value) el.phone.value = user.phone;
  if (!el.email.value) el.email.value = user.email;
}

// ---------------------------------------------------------------- dashboard
async function loadBookings() {
  bookings = [];
  if (user) {
    try { bookings = (await api(isManager() ? "/api/admin/bookings" : "/api/bookings/mine")).bookings; } catch { /* shown by banner */ }
  }
  renderDashboard();
}
function renderDashboard() {
  const manager = isManager();
  $("#dashLink").textContent = manager ? "Dashboard" : "My bookings";
  $("#dashTitle").textContent = manager ? "All booking requests" : "My booking requests";
  $("#roleBadge").hidden = !user;
  $("#roleBadge").textContent = manager ? "MANAGER" : "CUSTOMER";
  $("#dashIntro").textContent = !user ? "Log in to see your booking requests and their status."
    : manager ? "Review incoming requests and update their status." : "Track your requests here. You can cancel a request if your plans change.";
  $("#bookingCount").textContent = `${bookings.length} request${bookings.length === 1 ? "" : "s"}`;
  if (!bookings.length) {
    $("#bookingRows").innerHTML = `<tr><td colspan="6" class="empty-row">${user ? "No booking requests yet." : "Log in to see your bookings."}</td></tr>`;
    return;
  }
  $("#bookingRows").innerHTML = bookings.map(b => `<tr>
    <td><strong>${escapeHTML(b.name)}</strong><br>${escapeHTML(b.phone)}${manager ? `<br><span class="muted">${escapeHTML(b.account_email)}</span>` : ""}</td>
    <td>${escapeHTML(b.hall)}<br><span class="muted">${escapeHTML(b.event)}</span></td>
    <td>${prettyDate(b.date)}</td><td>${b.guests}</td>
    <td><span class="status ${b.status}">${b.status.toUpperCase()}</span></td>
    <td>${manager
      ? `<select class="status-select" data-id="${b.id}" aria-label="Update booking status">${["pending","confirmed","cancelled"].map(s => `<option value="${s}" ${b.status === s ? "selected" : ""}>${s[0].toUpperCase() + s.slice(1)}</option>`).join("")}</select>`
      : b.status === "cancelled" ? "—" : `<button class="small-button cancel-booking" data-id="${b.id}">Cancel request</button>`}</td></tr>`).join("");
  $$(".status-select").forEach(select => select.addEventListener("change", async () => {
    try { await api(`/api/admin/bookings/${select.dataset.id}`, {method: "PATCH", body: {status: select.value}}); }
    catch (error) { alert(error.message); }
    await Promise.all([loadBookings(), loadAvailability()]);
  }));
  $$(".cancel-booking").forEach(button => button.addEventListener("click", async () => {
    if (!confirm("Cancel this booking request?")) return;
    try { await api(`/api/bookings/${button.dataset.id}/cancel`, {method: "POST", body: {}}); }
    catch (error) { alert(error.message); }
    await Promise.all([loadBookings(), loadAvailability()]);
  }));
}

// ---------------------------------------------------------------- login / register
let authMode = "login";
function openAuth(mode) {
  setAuthMode(mode);
  $("#authError").textContent = "";
  $("#authForm").reset();
  if (!$("#authDialog").open) $("#authDialog").showModal();
}
function setAuthMode(mode) {
  authMode = mode;
  const register = mode === "register";
  $$(".auth-tabs button").forEach(b => b.classList.toggle("active", b.dataset.mode === mode));
  $(".register-only").hidden = !register;
  $("#authTitle").textContent = register ? "Create account" : "Log in";
  $("#authKicker").textContent = register ? "JOIN THE COMMUNITY" : "WELCOME BACK";
  $("#authSubmit").firstChild.textContent = register ? "Create account " : "Log in ";
  $("#authForm").elements.password.autocomplete = register ? "new-password" : "current-password";
}
$$(".auth-tabs button").forEach(b => b.addEventListener("click", () => setAuthMode(b.dataset.mode)));
$("#authClose").addEventListener("click", () => $("#authDialog").close());
$("#authDialog").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
$("#authLink").addEventListener("click", async e => {
  e.preventDefault();
  if (user) {
    try { await api("/api/logout", {method: "POST", body: {}}); } catch { /* ignore */ }
    user = null;
    $("#bookingForm").reset();
    await onAuthChange();
  } else openAuth("login");
});
$("#promptLogin").addEventListener("click", e => { e.preventDefault(); openAuth("login"); });
$("#authForm").addEventListener("submit", async e => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.currentTarget).entries());
  const register = authMode === "register";
  $("#authError").textContent = "";
  try {
    const body = register ? {name: f.name, email: f.email, phone: f.phone, password: f.password} : {email: f.email, password: f.password};
    user = (await api(register ? "/api/register" : "/api/login", {method: "POST", body})).user;
  } catch (error) { $("#authError").textContent = error.message; return; }
  $("#authDialog").close();
  await onAuthChange();
});

async function onAuthChange() {
  $("#authLink").textContent = user ? `Log out (${user.name.split(" ")[0]})` : "Log in";
  $("#loginPrompt").hidden = !!user;
  feedback("");
  fillFromAccount();
  await loadBookings();
}

// ---------------------------------------------------------------- start
(async function init() {
  renderCalendar();
  try {
    [halls, user] = await Promise.all([api("/api/halls").then(r => r.halls), api("/api/me").then(r => r.user)]);
  } catch {
    $("#hallGrid").innerHTML = '<p class="empty-row">Halls could not be loaded.</p>';
    return;
  }
  renderHalls();
  await Promise.all([loadAvailability(), onAuthChange()]);
})();
