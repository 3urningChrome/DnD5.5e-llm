// Campaign records are local; DM/player views are spoiler controls, not authentication.
let campaignScope = { campaign_id: null, role: "dm" };
let lastCampaignAnswer = null;
let editingRecord = null;
let campaignLoad = 0;
let tidySuggestions = [];

async function campaignRequest(path, body) {
  const response = await api(path, body === undefined ? {} : { method: "POST", body: JSON.stringify(body) });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}

function campaignQuery(path) {
  return `${path}?${new URLSearchParams(campaignScope)}`;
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

function resetCampaignForm() {
  editingRecord = null;
  $("campaign-form-title").textContent = "New record";
  $("campaign-record-title").value = "";
  $("campaign-record-notes").value = "";
  $("campaign-kind").value = campaignScope.role === "player" ? "session" : "entity";
  $("campaign-visibility").value = campaignScope.role === "player" ? "player" : "dm";
}

function setCampaignScope(id, role) {
  if (id !== campaignScope.campaign_id || role !== campaignScope.role) {
    campaignLoad += 1;
    $("campaign-records").replaceChildren();
    $("campaign-proposals").replaceChildren();
    clearTidy();
    campaignStatus("");
    campaignScope = { campaign_id: id || null, role };
    remember("campaign", id || "");
    remember("campaign-role", role);
    lastCampaignAnswer = null;
    newChat();
    resetCampaignForm();
  }
  $("campaign-btn").textContent = id ? `Campaign: ${$("campaign-select").selectedOptions[0]?.textContent || ""} (${role})` : "Campaigns";
  $("campaign-content").hidden = !id;
  $("campaign-export").disabled = !id;
  $("campaign-create").disabled = role !== "dm";
  $("campaign-import").disabled = role !== "dm";
  for (const option of $("campaign-kind").options) option.disabled = role === "player" && option.value !== "session";
  $("campaign-visibility").disabled = role === "player";
}

function clearTidy() {
  tidySuggestions = [];
  $("campaign-tidy-suggestions").replaceChildren();
  $("campaign-tidy-apply").hidden = true;
}

function showTidy(suggestions) {
  tidySuggestions = suggestions;
  const items = suggestions.map((suggestion, index) => {
    const item = document.createElement("li");
    const label = document.createElement("label");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.value = index;
    label.append(check, document.createTextNode(` Merge into: ${suggestion.title} · ${suggestion.sources[0].kind.replace("_", " ")} · ${suggestion.sources[0].visibility}`));
    const proposed = document.createElement("pre");
    proposed.textContent = suggestion.notes;
    const originals = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = `Original records (${suggestion.sources.length})`;
    originals.append(summary);
    for (const source of suggestion.sources) {
      const title = document.createElement("strong");
      title.textContent = source.title;
      const notes = document.createElement("pre");
      notes.textContent = source.data.notes;
      originals.append(title, notes);
    }
    item.append(label, proposed, originals);
    return item;
  });
  $("campaign-tidy-suggestions").replaceChildren(...items);
  $("campaign-tidy-apply").hidden = !items.length;
}

function recordSummary(record) {
  const item = document.createElement("li");
  const title = document.createElement("strong");
  title.textContent = `${record.title} · ${record.kind.replace("_", " ")} · ${record.visibility}`;
  const notes = document.createElement("pre");
  notes.textContent = typeof record.data.notes === "string" ? record.data.notes : JSON.stringify(record.data, null, 2);
  item.append(title, notes);
  if (campaignScope.role === "dm" || (record.kind === "session" && record.visibility === "player")) {
    item.append(campaignButton("Edit", async () => {
      editingRecord = record;
      $("campaign-form-title").textContent = "Edit record";
      $("campaign-kind").value = record.kind;
      $("campaign-visibility").value = record.visibility;
      $("campaign-record-title").value = record.title;
      $("campaign-record-notes").value = typeof record.data.notes === "string" ? record.data.notes : JSON.stringify(record.data, null, 2);
      $("campaign-record-title").focus();
    }), campaignButton("Delete", async () => {
      if (!confirm(`Delete "${record.title}"?`)) return;
      await campaignRequest("/api/campaign/record/delete", { ...campaignScope, record_id: record.id });
      resetCampaignForm();
      await refreshCampaignDetails();
      campaignStatus("Record deleted.");
    }));
  }
  return item;
}

function proposalSummary(proposal) {
  const item = document.createElement("li");
  const title = document.createElement("strong");
  title.textContent = `${proposal.operation} · ${proposal.status} · ${proposal.after?.title || proposal.before?.title || "record"}`;
  const changes = document.createElement("pre");
  changes.textContent = JSON.stringify({ before: proposal.before, after: proposal.after }, null, 2);
  item.append(title, changes);
  const review = async (decision) => {
    await campaignRequest("/api/campaign/proposal/review", { ...campaignScope, proposal_id: proposal.id, decision });
    await refreshCampaignDetails();
    campaignStatus(`Proposal ${decision === "approve" ? "approved" : "rejected"}.`);
  };
  if (proposal.status === "pending") {
    item.append(campaignButton("Approve", () => review("approve")), campaignButton("Reject", () => review("reject")));
  } else if (proposal.status === "approved") {
    item.append(campaignButton("Undo", async () => {
      await campaignRequest("/api/campaign/proposal/undo", { ...campaignScope, proposal_id: proposal.id });
      await refreshCampaignDetails();
      campaignStatus("Proposal undone.");
    }));
  }
  return item;
}

async function refreshCampaignDetails() {
  const generation = ++campaignLoad;
  if (!campaignScope.campaign_id) return;
  const query = $("campaign-search").value.trim();
  const recordsPath = campaignQuery("/api/campaign/records") + (query ? `&query=${encodeURIComponent(query)}` : "");
  const [records, proposals] = await Promise.all([
    campaignRequest(recordsPath), campaignRequest(campaignQuery("/api/campaign/proposals")),
  ]);
  if (generation !== campaignLoad) return;
  $("campaign-records").replaceChildren(...records.map(recordSummary));
  $("campaign-proposals").replaceChildren(...proposals.map(proposalSummary));
}

async function refreshCampaigns(preferred = campaignScope.campaign_id) {
  const role = $("campaign-role").value;
  const campaigns = await campaignRequest(`/api/campaigns?role=${encodeURIComponent(role)}`);
  const select = $("campaign-select");
  select.replaceChildren(new Option("No campaign", ""));
  for (const campaign of campaigns) select.add(new Option(campaign.name, campaign.id));
  select.value = campaigns.some((campaign) => campaign.id === preferred) ? preferred : "";
  setCampaignScope(select.value, role);
  await refreshCampaignDetails();
}

function campaignForm() {
  return {
    ...campaignScope, kind: $("campaign-kind").value, visibility: $("campaign-visibility").value,
    title: $("campaign-record-title").value.trim(),
    data: { ...(editingRecord?.data || {}), notes: $("campaign-record-notes").value },
  };
}

$("campaign-btn").onclick = () => campaignAction(async () => {
  $("campaign-dialog").showModal();
  await refreshCampaigns();
});
$("campaign-close").onclick = () => $("campaign-dialog").close();
$("campaign-select").onchange = () => campaignAction(async () => {
  setCampaignScope($("campaign-select").value, $("campaign-role").value);
  await refreshCampaignDetails();
});
$("campaign-role").onchange = () => campaignAction(async () => {
  setCampaignScope($("campaign-select").value, $("campaign-role").value);
  await refreshCampaigns();
});
$("campaign-create").onclick = () => campaignAction(async () => {
  const name = $("campaign-name").value.trim();
  if (!name) throw new Error("Enter a campaign name.");
  const campaign = await campaignRequest("/api/campaign/create", { name, role: "dm" });
  $("campaign-name").value = "";
  await refreshCampaigns(campaign.id);
  campaignStatus("Campaign created.");
});
$("campaign-search").oninput = () => campaignAction(refreshCampaignDetails);
$("campaign-tidy").onclick = () => campaignAction(async () => {
  if (!currentModel) throw new Error("Select a model first.");
  const scope = { ...campaignScope };
  clearTidy();
  $("campaign-tidy").disabled = true;
  campaignStatus("Preparing tidy suggestions. This may take a while…");
  try {
    const result = await campaignRequest("/api/campaign/tidy/preview", { ...scope, model: currentModel });
    if (scope.campaign_id !== campaignScope.campaign_id || scope.role !== campaignScope.role) return;
    showTidy(result.suggestions);
    campaignStatus(`${result.suggestions.length} suggested merges. ${result.skipped} records skipped because they are not editable notes or are too large.`);
  } finally {
    $("campaign-tidy").disabled = false;
  }
});
$("campaign-tidy-apply").onclick = () => campaignAction(async () => {
  const scope = { ...campaignScope };
  const selected = [...$("campaign-tidy-suggestions").querySelectorAll('input[type="checkbox"]:checked')]
    .map((input) => tidySuggestions[Number(input.value)]);
  if (!selected.length) throw new Error("Select at least one suggestion.");
  $("campaign-tidy-apply").disabled = true;
  try {
    await campaignRequest("/api/campaign/tidy/apply", { ...scope, groups: selected });
    if (scope.campaign_id !== campaignScope.campaign_id || scope.role !== campaignScope.role) return;
    clearTidy();
    await refreshCampaignDetails();
    campaignStatus("Selected merges applied. Individual changes can be undone under Proposed changes.");
  } finally {
    $("campaign-tidy-apply").disabled = false;
  }
});
$("campaign-record-reset").onclick = resetCampaignForm;
$("campaign-record-form").onsubmit = (event) => {
  event.preventDefault();
  campaignAction(async () => {
    const body = campaignForm();
    if (!body.title) throw new Error("Enter a record title.");
    if (editingRecord) body.record_id = editingRecord.id;
    await campaignRequest("/api/campaign/record", body);
    resetCampaignForm();
    await refreshCampaignDetails();
    campaignStatus("Record saved.");
  });
};
$("campaign-propose-answer").onclick = () => campaignAction(async () => {
  if (!lastCampaignAnswer || lastCampaignAnswer.campaign_id !== campaignScope.campaign_id
      || lastCampaignAnswer.role !== campaignScope.role) {
    throw new Error("Ask the AI in this campaign and view first.");
  }
  const body = campaignForm();
  if (!body.title) throw new Error("Enter a title for the proposed record.");
  body.operation = editingRecord ? "update" : "create";
  if (editingRecord) body.record_id = editingRecord.id;
  body.data.notes = lastCampaignAnswer.answer;
  body.data.origin = "AI answer";
  await campaignRequest("/api/campaign/proposal", body);
  await refreshCampaignDetails();
  campaignStatus("AI answer proposed; review and approve it below before it becomes canon.");
});
$("campaign-export").onclick = () => campaignAction(async () => {
  const backup = await campaignRequest(campaignQuery("/api/campaign/export"));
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
  const campaign = await campaignRequest("/api/campaign/import", { role: "dm", backup });
  input.value = "";
  await refreshCampaigns(campaign.id);
  campaignStatus("Backup imported as a new campaign.");
});

campaignScope.role = recall("campaign-role") === "player" ? "player" : "dm";
$("campaign-role").value = campaignScope.role;
campaignAction(() => refreshCampaigns(recall("campaign") || null));
