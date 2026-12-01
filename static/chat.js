const form = document.querySelector("#chat-form");
const input = document.querySelector("#question");
const messages = document.querySelector("#messages");
const suggestions = document.querySelectorAll("[data-question]");
const buttons = [document.querySelector("#send"), ...suggestions];
let pending = false;
let previousQuestion = "";
let earlierQuestion = "";
let previousWasOrderItem = false;
const deadlineFollowUp = /^(?:(?:so\s+)?(?:when(?:\s+exactly)?|(?:exact |what )(?:date|day|time)|what(?:'s| is) the (?:exact )?(?:date|time))|(?:at\s+)?(?:\d{1,2}(?::[0-5]\d)?\s*[ap]\.?m\.?|(?:[01]\d|2[0-3]):[0-5]\d))[?.!\s]*$/i;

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
