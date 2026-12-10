// Campaign notes are local: one AI-maintained note per category, plus free-form notes of your own.
let campaignScope = { campaign_id: null };  // sent with each chat question
let campaignId = null;
let campaignLabels = {};
let editingNote = null;

async function campaignRequest(path, body) {
  const response = await api(path, body === undefined ? {} : { method: "POST", body: JSON.stringify(body) });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}

function campaignStatus(message, error = false) {
  $("campaign-status").textContent = message;
  $("campaign-status").classList.toggle("error", error);
}

async function campaignAction(action) {
  try { await action(); }
  catch (error) { campaignStatus(error.message || String(error), true); }
}

function campaignButton(label, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost";
  button.textContent = label;
  button.onclick = () => campaignAction(action);
  return button;
}

function resetHumanForm() {
  editingNote = null;
  $("campaign-form-title").textContent = "New note";
  $("campaign-human-title").value = "";
  $("campaign-human-body").value = "";
}

function setCampaign(id) {
  if (id !== campaignId) {
    $("campaign-categories").replaceChildren();
    $("campaign-human").replaceChildren();
    campaignStatus("");
    campaignId = id || null;
    remember("campaign", id || "");
    newChat();
    resetHumanForm();
  }
  campaignScope = { campaign_id: campaignId };
  $("campaign-btn").textContent = id ? `Campaign: ${$("campaign-select").selectedOptions[0]?.textContent || ""}` : "Campaigns";
  $("campaign-content").hidden = !id;
  $("campaign-export").disabled = !id;
}

function categoryEditor(key, text) {
  const details = document.createElement("details");
  details.open = !!text;
  const summary = document.createElement("summary");
  summary.textContent = campaignLabels[key] || key;
  const area = document.createElement("textarea");
  area.rows = 5;
  area.value = text;
  area.setAttribute("aria-label", campaignLabels[key] || key);
  const save = campaignButton("Save", async () => {
    const id = campaignId;
    await campaignRequest("/api/campaign/category", { campaign_id: id, category: key, content: area.value });
    if (id === campaignId) campaignStatus(`${campaignLabels[key]} saved.`);
  });
  details.append(summary, area, save);
  return details;
}

function humanNote(note) {
  const item = document.createElement("li");
  const title = document.createElement("strong");
  title.textContent = note.title;
  const body = document.createElement("pre");
  body.textContent = note.body;
  item.append(title, body, campaignButton("Edit", async () => {
    editingNote = note;
    $("campaign-form-title").textContent = "Edit note";
    $("campaign-human-title").value = note.title;
    $("campaign-human-body").value = note.body;
    $("campaign-human-title").focus();
  }), campaignButton("Delete", async () => {
    if (!confirm(`Delete "${note.title}"?`)) return;
    await campaignRequest("/api/campaign/human/delete", { campaign_id: campaignId, note_id: note.id });
    resetHumanForm();
    await refreshCampaignDetails();
    campaignStatus("Note deleted.");
  }));
  return item;
}

async function refreshCampaignDetails() {
  const id = campaignId;
  if (!id) return;
  const notes = await campaignRequest(`/api/campaign/notes?${new URLSearchParams({ campaign_id: id })}`);
  if (id !== campaignId) return;
  campaignLabels = notes.labels;
  $("campaign-categories").replaceChildren(...Object.keys(notes.labels).map((key) => categoryEditor(key, notes.categories[key] || "")));
  $("campaign-human").replaceChildren(...notes.human.map(humanNote));
}

async function refreshCampaigns(preferred = campaignId) {
  const campaigns = await campaignRequest("/api/campaigns");
  const select = $("campaign-select");
  select.replaceChildren(new Option("No campaign", ""), ...campaigns.map((c) => new Option(c.name, c.id)));
  select.value = campaigns.some((c) => c.id === preferred) ? preferred : "";
  setCampaign(select.value);
  await refreshCampaignDetails();
}

// A suggested note under an AI answer; the person can edit it and add it to the campaign's category note.
function showCampaignSuggestion(el, ev, id) {
  const box = document.createElement("div");
  box.className = "campaign-suggestion";
  const label = document.createElement("div");
  label.textContent = `Suggested note for ${ev.label}:`;
  const area = document.createElement("textarea");
  area.rows = 2;
  area.value = ev.text;
  area.setAttribute("aria-label", `Suggested ${ev.label} note`);
  const status = document.createElement("span");
  status.setAttribute("role", "status");
  const add = document.createElement("button");
  add.type = "button";
  add.className = "ghost";
  add.textContent = "Add to campaign";
  add.onclick = async () => {
    add.disabled = true;
    try {
      await campaignRequest("/api/campaign/category/add", { campaign_id: id, category: ev.category, text: area.value });
      status.textContent = ` Added to ${ev.label}.`;
      area.readOnly = true;
      dismiss.hidden = true;
      if (id === campaignId) await refreshCampaignDetails();
    } catch (error) {
      add.disabled = false;
      status.textContent = ` ${error.message || error}`;
    }
  };
  const dismiss = document.createElement("button");
  dismiss.type = "button";
  dismiss.className = "ghost";
  dismiss.textContent = "Dismiss";
  dismiss.onclick = () => box.remove();
  box.append(label, area, add, dismiss, status);
  el.appendChild(box);
}

$("campaign-btn").onclick = () => campaignAction(async () => {
  $("campaign-dialog").showModal();
  await refreshCampaigns();
});
$("campaign-close").onclick = () => $("campaign-dialog").close();
$("campaign-select").onchange = () => campaignAction(async () => {
  setCampaign($("campaign-select").value);
  await refreshCampaignDetails();
});
$("campaign-create").onclick = () => campaignAction(async () => {
  const name = $("campaign-name").value.trim();
  if (!name) throw new Error("Enter a campaign name.");
  const campaign = await campaignRequest("/api/campaign/create", { name });
  $("campaign-name").value = "";
  await refreshCampaigns(campaign.id);
  campaignStatus("Campaign created.");
});
$("campaign-human-reset").onclick = resetHumanForm;
$("campaign-human-form").onsubmit = (event) => {
  event.preventDefault();
  campaignAction(async () => {
    const title = $("campaign-human-title").value.trim();
    if (!title) throw new Error("Enter a note title.");
    await campaignRequest("/api/campaign/human", {
      campaign_id: campaignId, note_id: editingNote?.id, title, body: $("campaign-human-body").value,
    });
    resetHumanForm();
    await refreshCampaignDetails();
    campaignStatus("Note saved.");
  });
};
$("campaign-export").onclick = () => campaignAction(async () => {
  const backup = await campaignRequest(`/api/campaign/export?${new URLSearchParams({ campaign_id: campaignId })}`);
  const url = URL.createObjectURL(new Blob([JSON.stringify(backup, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "campaign-backup.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  campaignStatus("Campaign exported.");
});
$("campaign-import").onchange = () => campaignAction(async () => {
  const input = $("campaign-import"), file = input.files[0];
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) throw new Error("Backup exceeds 10 MB.");
  const backup = JSON.parse(await file.text());
  const campaign = await campaignRequest("/api/campaign/import", { backup });
  input.value = "";
  await refreshCampaigns(campaign.id);
  campaignStatus("Backup imported as a new campaign.");
});

campaignAction(() => refreshCampaigns(recall("campaign") || null));
