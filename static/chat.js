const form = document.querySelector("#chat-form");
const input = document.querySelector("#question");
const messages = document.querySelector("#messages");
const suggestions = document.querySelectorAll("[data-question]");
const buttons = [document.querySelector("#send"), ...suggestions];
let pending = false;
let previousQuestion = "";
let earlierQuestion = "";
let previousWasOrderItem = false;
const quotePanel = document.querySelector("#quote-panel");
const quoteForm = document.querySelector("#quote-form");
const quoteItems = document.querySelector("#quote-items");
const quoteStatus = document.querySelector("#quote-status");
const quoteConfirm = document.querySelector("#quote-confirm");
const quoteClose = document.querySelector("#quote-close");
const chat = document.querySelector("#bakery-chat");
const expandChat = document.querySelector("#chat-expand");
const gallery = document.querySelector("#gallery-shelf");
const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
const deadlineFollowUp = /^(?:(?:so\s+)?(?:when(?:\s+exactly)?|(?:exact |what )(?:date|day|time)|what(?:'s| is) the (?:exact )?(?:date|time))|(?:at\s+)?(?:\d{1,2}(?::[0-5]\d)?\s*[ap]\.?m\.?|(?:[01]\d|2[0-3]):[0-5]\d))[?.!\s]*$/i;

function setChatExpanded(expanded) {
  chat.classList.toggle("chat-full", expanded);
  expandChat.setAttribute("aria-pressed", String(expanded));
  expandChat.textContent = expanded ? "Restore" : "Full screen";
  messages.scrollTop = messages.scrollHeight;
}

expandChat.addEventListener("click", () => setChatExpanded(!chat.classList.contains("chat-full")));
chat.addEventListener("toggle", (event) => {
  if (event.newState === "closed") setChatExpanded(false);
});

gallery.addEventListener("wheel", (event) => {
  if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
  const direction = Math.sign(event.deltaY);
  const atStart = direction < 0 && gallery.scrollLeft <= 1;
  const atEnd = direction > 0 && gallery.scrollLeft + gallery.clientWidth >= gallery.scrollWidth - 1;
  if (atStart || atEnd) return;
  event.preventDefault();
  const step = gallery.firstElementChild.offsetWidth + parseFloat(getComputedStyle(gallery).gap);
  gallery.scrollBy({left: direction * step});
}, {passive: false});

function addMessage(text, role, sources = []) {
  const message = document.createElement("div");
  message.className = `message ${role}`;
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  message.append(paragraph);

  if (sources.length) {
    const list = document.createElement("ol");
    list.className = "sources";
    list.setAttribute("aria-label", "Sources");
    for (const source of sources) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = `${source.title} · ${source.section}`;
      item.append(link);
      list.append(item);
    }
    message.append(list);
  }
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
  return message;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || pending) return;

  pending = true;
  for (const button of buttons) button.disabled = true;
  addMessage(question, "user");
  input.value = "";
  input.focus();
  const loading = addMessage("Looking through the bakery guides…", "assistant");
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question, previous_question: previousQuestion, earlier_question: earlierQuestion}),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "Please try that question again.");
    }
    loading.remove();
    addMessage(data.answer, "assistant", data.sources);
    if (data.quote && quotePanel) openQuote(data.quote);
    if (!deadlineFollowUp.test(question)) {
      if (!data.order_item_follow_up || !previousWasOrderItem) {
        earlierQuestion = previousQuestion;
      }
      previousWasOrderItem = data.order_item_follow_up;
      const menuSections = data.sources.filter(source => source.url.startsWith("/sources/menu.md/"));
      const pastryOnly = menuSections.length > 0 &&
        menuSections.every(source => ["Pastries", "Cookies & boxes"].includes(source.section));
      previousQuestion = pastryOnly && question.length <= 491 ? `${question} pastries` : question;
    }
  } catch (error) {
    loading.remove();
    addMessage(error instanceof TypeError ? "The bakery help desk is unreachable. Check that the local app is running and try again." : error.message, "error");
    if (!input.value) input.value = question;
  } finally {
    pending = false;
    for (const button of buttons) button.disabled = false;
  }
});

for (const button of suggestions) {
  button.addEventListener("click", () => {
    input.value = button.dataset.question;
    form.requestSubmit();
  });
}

function openQuote(quote) {
  quoteItems.replaceChildren();
  quoteStatus.textContent = "";
  const selected = new Set(quote.suggested);
  const related = new Set(quote.related);
  const rank = (item) => selected.has(item.id) ? 0 : related.has(item.id) ? 1 : 2;
  for (const item of [...quote.items].sort((a, b) => rank(a) - rank(b))) {
    const row = document.createElement("div");
    row.className = "quote-item";
    const label = document.createElement("label");
    const choice = document.createElement("input");
    choice.type = "checkbox";
    choice.value = item.id;
    choice.checked = selected.has(item.id);
    const description = document.createElement("span");
    description.textContent = item.label;
    const price = document.createElement("small");
    price.className = "quote-price";
    price.textContent = item.unit_cents === null ? "Price confirmed by bakery" : usd.format(item.unit_cents / 100);
    description.append(price);
    label.append(choice, description);
    const quantity = document.createElement("input");
    quantity.type = "number";
    quantity.name = item.id;
    quantity.min = 1;
    quantity.max = 999;
    quantity.value = 1;
    quantity.required = true;
    quantity.disabled = !choice.checked;
    quantity.setAttribute("aria-label", `${item.label} quantity`);
    choice.addEventListener("change", () => { quantity.disabled = !choice.checked; });
    row.append(label, quantity);
    quoteItems.append(row);
  }
  messages.append(quotePanel);
  quotePanel.hidden = false;
  messages.scrollTop = messages.scrollHeight;
  quoteClose.focus();
}

function closeQuote() {
  quotePanel.hidden = true;
  input.focus();
}

if (quotePanel) {
  quoteClose.addEventListener("click", closeQuote);
  quoteForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const quantities = Object.fromEntries(
      [...new FormData(quoteForm)].map(([key, value]) => [key, Number(value)])
    );
    if (!Object.keys(quantities).length) {
      quoteStatus.textContent = "Select at least one item.";
      return;
    }
    quoteConfirm.disabled = true;
    quoteClose.disabled = true;
    quoteStatus.textContent = "";
    try {
      const response = await fetch("/api/quote", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({quantities}),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check the quantities and try again.");
      addMessage(data.answer, "assistant", data.sources);
      closeQuote();
    } catch (error) {
      quoteStatus.textContent = error instanceof TypeError ? "Couldn’t reach the bakery app. Please try again." : error.message;
    } finally {
      quoteConfirm.disabled = false;
      quoteClose.disabled = false;
    }
  });
}
