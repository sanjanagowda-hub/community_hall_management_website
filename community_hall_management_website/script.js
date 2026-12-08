const STORAGE_KEY = "communityHallBookings";
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
let bookings = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
let calendarMonth = new Date().getMonth();
let calendarYear = new Date().getFullYear();
let selectedDate = "";

const pad = n => String(n).padStart(2, "0");
const dateKey = (year, month, day) => `${year}-${pad(month + 1)}-${pad(day)}`;
const prettyDate = value => new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {day:"numeric",month:"long",year:"numeric"});
const saveBookings = () => localStorage.setItem(STORAGE_KEY, JSON.stringify(bookings));

$("#menuToggle").addEventListener("click", () => $("#navLinks").classList.toggle("open"));
$$(".nav-links a").forEach(link => link.addEventListener("click", () => $("#navLinks").classList.remove("open")));

function dateStatus(date) {
  const matching = bookings.filter(b => b.date === date);
  if (matching.some(b => b.status === "confirmed")) return "booked";
  if (matching.some(b => b.status === "pending")) return "pending";
  return "available";
}
function renderCalendar() {
  const label = new Date(calendarYear, calendarMonth, 1).toLocaleDateString(undefined, {month:"long",year:"numeric"});
  $("#monthLabel").textContent = label;
  const firstDay = new Date(calendarYear, calendarMonth, 1).getDay();
  const daysInMonth = new Date(calendarYear, calendarMonth + 1, 0).getDate();
  const today = new Date(); today.setHours(0,0,0,0);
  const cells = [];
  for(let i=0;i<firstDay;i++) cells.push('<span></span>');
  for(let day=1;day<=daysInMonth;day++){
    const key = dateKey(calendarYear,calendarMonth,day);
    const status = dateStatus(key);
    const past = new Date(calendarYear,calendarMonth,day) < today;
    const disabled = past || status === "booked";
    const classes = ["day", status, selectedDate===key?"selected":""].filter(Boolean).join(" ");
    cells.push(`<button class="${classes}" data-date="${key}" ${disabled?"disabled":""} title="${status}">${day}</button>`);
  }
  $("#calendarDays").innerHTML = cells.join("");
  $$("#calendarDays .day").forEach(button => button.addEventListener("click", () => {
    selectedDate = button.dataset.date;
    $("#bookingDate").value = selectedDate;
    $("#selectedDate").textContent = `${prettyDate(selectedDate)} selected — ${dateStatus(selectedDate)}.`;
    renderCalendar();
  }));
}
$("#prevMonth").addEventListener("click",()=>{calendarMonth--;if(calendarMonth<0){calendarMonth=11;calendarYear--;}renderCalendar();});
$("#nextMonth").addEventListener("click",()=>{calendarMonth++;if(calendarMonth>11){calendarMonth=0;calendarYear++;}renderCalendar();});

$("#bookingDate").min = dateKey(new Date().getFullYear(),new Date().getMonth(),new Date().getDate());
$("#bookingDate").addEventListener("change", e => {
  selectedDate=e.target.value;
  $("#selectedDate").textContent=selectedDate?`${prettyDate(selectedDate)} selected — ${dateStatus(selectedDate)}.`:"Select an available date to begin.";
  renderCalendar();
});
$$(".book-hall").forEach(button=>button.addEventListener("click",()=>{
  $("#hallSelect").value=button.dataset.hall;
  $("#booking").scrollIntoView({behavior:"smooth"});
}));

$("#bookingForm").addEventListener("submit", event=>{
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const record = Object.fromEntries(form.entries());
  if(dateStatus(record.date)==="booked"){
    $("#formFeedback").textContent="That date is already confirmed for a booking. Please choose another date.";
    return;
  }
  record.id = Date.now();
  record.status = "pending";
  bookings.unshift(record);
  saveBookings();
  event.currentTarget.reset();
  selectedDate="";
  $("#formFeedback").textContent="Your booking request has been saved as PENDING. The manager can review it in the dashboard below.";
  $("#selectedDate").textContent="Select an available date to begin.";
  renderCalendar(); renderDashboard();
});

function renderDashboard(){
  $("#bookingCount").textContent=`${bookings.length} request${bookings.length===1?"":"s"}`;
  if(!bookings.length){
    $("#bookingRows").innerHTML='<tr><td colspan="6" class="empty-row">No booking requests yet. Submit the form above to see one here.</td></tr>';
    renderCalendar();return;
  }
  $("#bookingRows").innerHTML=bookings.map(b=>`<tr>
    <td><strong>${escapeHTML(b.name)}</strong><br>${escapeHTML(b.phone)}</td>
    <td>${escapeHTML(b.hall)}<br><span style="color:#89958f">${escapeHTML(b.event)}</span></td>
    <td>${prettyDate(b.date)}</td><td>${escapeHTML(b.guests)}</td>
    <td><span class="status ${b.status}">${b.status.toUpperCase()}</span></td>
    <td><select class="status-select" data-id="${b.id}" aria-label="Update booking status">
      ${["pending","confirmed","cancelled"].map(s=>`<option value="${s}" ${b.status===s?"selected":""}>${s[0].toUpperCase()+s.slice(1)}</option>`).join("")}
    </select></td></tr>`).join("");
  $$(".status-select").forEach(select=>select.addEventListener("change",()=>{
    const item=bookings.find(b=>String(b.id)===select.dataset.id);
    if(item){item.status=select.value;saveBookings();renderDashboard();}
  }));
  renderCalendar();
}
function escapeHTML(value){
  return String(value??"").replace(/[&<>"']/g, ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
}
$("#clearBookings").addEventListener("click",()=>{
  if(confirm("Delete all booking records saved in this browser?")){
    bookings=[];saveBookings();renderDashboard();$("#formFeedback").textContent="Demo booking records cleared.";
  }
});
renderCalendar();
renderDashboard();
