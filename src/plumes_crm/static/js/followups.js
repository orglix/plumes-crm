import { escapeHtml, initDuplicateBadge } from "./common.js";

initDuplicateBadge();

const titleEl = document.getElementById("followups-title");
const countBadgeEl = document.getElementById("followup-count");
const containerEl = document.getElementById("followups-container");
const flashContainer = document.getElementById("flash-container");
const refreshBtn = document.getElementById("refresh-followups-btn");

function showFlash(message, isError = false) {
  if (!flashContainer) return;
  flashContainer.innerHTML = "";
  const div = document.createElement("div");
  div.className = isError ? "flash flash-error" : "flash";
  if (isError) {
    div.style.background = "#fee2e2";
    div.style.borderColor = "#fca5a5";
    div.style.color = "#991b1b";
  }
  div.textContent = message;
  flashContainer.appendChild(div);
}

function updateCountBadge(count) {
  if (!countBadgeEl) return;
  countBadgeEl.textContent = String(count);
  countBadgeEl.classList.toggle("has-items", count > 0);
  if (titleEl) {
    titleEl.textContent = `Relances à faire (${count})`;
  }
}

function formatDateFr(isoOrDate) {
  if (!isoOrDate) return "Date inconnue";
  const d = new Date(isoOrDate);
  return Number.isNaN(d.getTime()) ? String(isoOrDate) : d.toLocaleString("fr-FR");
}

async function postAction(url, payload) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || data.error || resp.statusText);
  }
  return data;
}

function renderDraftBox(card, draft) {
  let box = card.querySelector(".mail-draft-box");
  if (!box) {
    box = document.createElement("div");
    box.className = "mail-draft-box";
    card.appendChild(box);
  }

  const subject = draft.subject || "Proposition de suivi";
  const body = draft.body || "";

  box.innerHTML = `
    <div class="mail-draft-header">
      <strong>Exemple de mail généré</strong>
      <button type="button" class="btn btn-ghost copy-mail-btn">Copier</button>
    </div>
    <div class="mail-draft-subject">Objet : ${escapeHtml(subject)}</div>
    <pre class="mail-draft-body">${escapeHtml(body)}</pre>
  `;

  const copyBtn = box.querySelector(".copy-mail-btn");
  copyBtn?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(`Objet : ${subject}\n\n${body}`);
      copyBtn.textContent = "Copié";
      setTimeout(() => {
        copyBtn.textContent = "Copier";
      }, 1500);
    } catch {
      showFlash("Impossible de copier dans le presse-papiers.", true);
    }
  });
}

function createFollowUpCard(item) {
  const card = document.createElement("article");
  card.className = "pair-card";
  card.dataset.contactId = String(item.contact_id);
  card.dataset.threadKey = String(item.thread_key);

  const contactName = item.contact_name || `Contact #${item.contact_id}`;
  const contactInfo = [item.contact_email, item.contact_instagram]
    .filter(Boolean)
    .join(" • ");

  const categoriesHtml = (item.categories || [])
    .map((cat) => `<span class="badge">${escapeHtml(cat)}</span>`)
    .join(" ");


  card.innerHTML = `
    <div class="followup-header">
      <div>
        <h3 class="followup-contact-title">${escapeHtml(contactName)}</h3>
        <div class="followup-meta">
          ${contactInfo ? `${escapeHtml(contactInfo)} • ` : ""}
          Thread <code>${escapeHtml(item.thread_key)}</code>
          • Dernier message : ${escapeHtml(formatDateFr(item.last_message_at))}
        </div>
      </div>
      <div>${categoriesHtml}</div>
    </div>

    <p class="followup-reason">
      <strong>Pourquoi relancer :</strong> ${escapeHtml(item.reason || "Relance suggérée par l'analyse du résumé.")}
    </p>

    ${
      item.suggested_action
        ? `<p class="followup-hint"><strong>Piste :</strong> ${escapeHtml(item.suggested_action)}</p>`
        : ""
    }

    <div class="actions">
      <button type="button" class="btn btn-primary btn-draft-mail">
        Exemple de mail (IA)
      </button>
      <button type="button" class="btn btn-nav btn-toggle-summary">
        Voir le résumé
      </button>
      <button type="button" class="btn btn-secondary btn-snooze-week">
        Reporter +1 semaine
      </button>
      <button type="button" class="btn btn-ghost btn-snooze-month">
        Reporter +1 mois
      </button>
      <button type="button" class="btn btn-ghost btn-ignore">
        Ignorer
      </button>
    </div>

    <div class="summary-card thread-summary-box" hidden>
      <div class="summary-body">${formatSummaryHtml(item.summary)}</div>
      <div class="actions">
        <button
          type="button"
          class="btn btn-ghost btn-load-messages"
          disabled
          title="Bientôt disponible"
        >
          Voir les messages complets
        </button>
      </div>
      <div class="thread-messages-box" hidden></div>
    </div>

  `;

  const payload = {
    contact_id: item.contact_id,
    thread_key: item.thread_key,
  };

  const toggleSummaryBtn = card.querySelector(".btn-toggle-summary");
  const summaryBox = card.querySelector(".thread-summary-box");

  toggleSummaryBtn?.addEventListener("click", () => {
    if (!summaryBox) return;
    const isHidden = summaryBox.hidden;
    summaryBox.hidden = !isHidden;
    toggleSummaryBtn.textContent = isHidden
      ? "Masquer le résumé"
      : "Voir le résumé";
  });

  const draftBtn = card.querySelector(".btn-draft-mail");
  const weekBtn = card.querySelector(".btn-snooze-week");
  const monthBtn = card.querySelector(".btn-snooze-month");
  const ignoreBtn = card.querySelector(".btn-ignore");

  draftBtn?.addEventListener("click", async () => {
    draftBtn.disabled = true;
    const prevLabel = draftBtn.textContent;
    draftBtn.textContent = "Génération...";
    try {
      const draft = await postAction("/api/followups/draft-email", payload);
      renderDraftBox(card, draft);
    } catch (err) {
      showFlash(`Erreur génération mail : ${err.message}`, true);
    } finally {
      draftBtn.disabled = false;
      draftBtn.textContent = prevLabel;
    }
  });

  weekBtn?.addEventListener("click", async () => {
    weekBtn.disabled = true;
    try {
      await postAction("/api/followups/snooze", { ...payload, days: 7 });
      card.remove();
      const remaining = containerEl?.querySelectorAll(".pair-card").length || 0;
      updateCountBadge(remaining);
      if (remaining === 0) renderEmptyState();
      showFlash(`Relance reportée d'1 semaine pour ${contactName}.`);
    } catch (err) {
      showFlash(`Erreur lors du report : ${err.message}`, true);
      weekBtn.disabled = false;
    }
  });

  monthBtn?.addEventListener("click", async () => {
    monthBtn.disabled = true;
    try {
      await postAction("/api/followups/snooze", { ...payload, days: 30 });
      card.remove();
      const remaining = containerEl?.querySelectorAll(".pair-card").length || 0;
      updateCountBadge(remaining);
      if (remaining === 0) renderEmptyState();
      showFlash(`Relance reportée d'1 mois pour ${contactName}.`);
    } catch (err) {
      showFlash(`Erreur lors du report : ${err.message}`, true);
      monthBtn.disabled = false;
    }
  });

  ignoreBtn?.addEventListener("click", async () => {
    ignoreBtn.disabled = true;
    try {
      await postAction("/api/followups/ignore", payload);
      card.remove();
      const remaining = containerEl?.querySelectorAll(".pair-card").length || 0;
      updateCountBadge(remaining);
      if (remaining === 0) renderEmptyState();
      showFlash(`Relance ignorée pour ${contactName}.`);
    } catch (err) {
      showFlash(`Erreur lors de l'action ignorer : ${err.message}`, true);
      ignoreBtn.disabled = false;
    }
  });

  return card;
}

function renderEmptyState() {
  if (!containerEl) return;
  containerEl.innerHTML = `
    <div class="pair-card">
      <p class="empty-state">Aucune relance à faire pour le moment.</p>
    </div>
  `;
}

async function loadFollowUps() {
  if (!containerEl) return;
  containerEl.innerHTML = `
    <div class="pair-card">
      <p class="empty-state">Chargement des relances...</p>
    </div>
  `;

  try {
    const resp = await fetch("/api/followups");
    if (!resp.ok) {
      throw new Error(resp.statusText);
    }
    const items = await resp.json();
    updateCountBadge(items.length);

    if (!items.length) {
      renderEmptyState();
      return;
    }

    containerEl.innerHTML = "";
    for (const item of items) {
      containerEl.appendChild(createFollowUpCard(item));
    }
  } catch (err) {
    renderEmptyState();
    showFlash(`Impossible de charger les relances : ${err.message}`, true);
  }
}

refreshBtn?.addEventListener("click", loadFollowUps);
loadFollowUps();

function formatSummaryHtml(rawSummary) {
  const lines = (rawSummary || "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  if (!lines.length) {
    return `<p class="empty-state">Aucun résumé disponible pour ce thread.</p>`;
  }

  let html = "";
  let inList = false;

  for (const line of lines) {
    if (line.startsWith("- ")) {
      if (!inList) {
        html += `<ul class="summary-bullets">`;
        inList = true;
      }
      html += `<li>${escapeHtml(line.slice(2))}</li>`;
    } else {
      if (inList) {
        html += `</ul>`;
        inList = false;
      }
      html += `<p class="summary-heading">${escapeHtml(line)}</p>`;
    }
  }

  if (inList) {
    html += `</ul>`;
  }

  return html;
}
