// Sends the question to Django (chat.views.ask) and adds the returned HTML to the thread.
(function () {
  const form = document.getElementById("composer");
  const input = document.getElementById("question");
  const send = document.getElementById("send");
  const thread = document.getElementById("thread");
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;

  function grow() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 180) + "px";
  }

  function scrollDown() {
    thread.scrollTop = thread.scrollHeight;
  }

  function addHtml(html) {
    thread.insertAdjacentHTML("beforeend", html);
    scrollDown();
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  async function ask(question) {
    const welcome = document.getElementById("welcome");
    if (welcome) welcome.remove();

    // Show the question straight away, with a placeholder while the answer is written.
    addHtml(
      '<div class="msg msg-user pending"><p>' + escapeHtml(question) + "</p></div>" +
      '<div class="msg msg-assistant pending thinking"><p>Searching the circulars…</p></div>'
    );
    input.value = "";
    grow();
    input.disabled = send.disabled = true;

    let html;
    try {
      const response = await fetch(form.dataset.askUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({ question: question, conversation_id: form.dataset.conversationId || null }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Something went wrong.");
      html = data.html;
      if (!form.dataset.conversationId) {
        // First message of a new chat: remember it and show it in the address bar and sidebar.
        form.dataset.conversationId = data.conversation_id;
        history.replaceState(null, "", data.url);
        const empty = document.querySelector(".history-empty");
        if (empty) empty.remove();
        document.getElementById("history").insertAdjacentHTML(
          "afterbegin",
          '<li class="active"><a href="' + data.url + '">' + escapeHtml(data.title) + "</a></li>"
        );
      }
    } catch (error) {
      html =
        '<div class="msg msg-user"><p>' + escapeHtml(question) + "</p></div>" +
        '<div class="msg msg-assistant msg-error"><div class="answer"><p>' + escapeHtml(error.message) + "</p></div></div>";
    }

    thread.querySelectorAll(".pending").forEach(function (el) { el.remove(); });
    addHtml(html);
    input.disabled = send.disabled = false;
    input.focus();
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    const question = input.value.trim();
    if (question.length >= 2) ask(question);
  });

  // Enter sends; Shift+Enter makes a new line.
  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  input.addEventListener("input", grow);

  thread.addEventListener("click", function (event) {
    // Example questions on the empty chat.
    const example = event.target.closest(".example");
    if (example) return ask(example.textContent.trim());

    // A citation chip opens the matching source under the same answer.
    const chip = event.target.closest(".cite");
    if (!chip) return;
    const source = chip.closest(".msg").querySelector('.source[data-n="' + chip.dataset.n + '"]');
    if (!source) return;
    const hidden = source.closest(".more-sources");
    if (hidden) hidden.open = true;
    source.querySelector("details").open = true;
    source.scrollIntoView({ behavior: "smooth", block: "nearest" });
    source.classList.add("flash");
    setTimeout(function () { source.classList.remove("flash"); }, 1200);
  });

  grow();
  scrollDown();
  input.focus();
  // Arriving from the home page or a circular's "Ask about this" button: ask straight away.
  if (input.value.trim() && !form.dataset.conversationId) form.requestSubmit();
})();
