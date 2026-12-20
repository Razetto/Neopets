const DATA_URL = "./gallery-data.json";
const SIDEBAR_STORAGE_KEY = "repo_gallery_sidebar_collapsed";
const BRANCH = "main";
const AUTH_STORAGE_KEY = "repo_gallery_auth_state_v1";

const layout = document.getElementById("layout");
const toggleSidebarBtn = document.getElementById("toggle-sidebar");
const folderList = document.getElementById("folder-list");
const renameFolderBtn = document.getElementById("rename-folder-btn");
const deleteFolderBtn = document.getElementById("delete-folder-btn");
const grid = document.getElementById("grid");
const filter = document.getElementById("filter");
const count = document.getElementById("count");
const currentFolderEl = document.getElementById("current-folder");
const loadMoreBtn = document.getElementById("load-more");
const pagerStatus = document.getElementById("pager-status");
const dialog = document.getElementById("lightbox");
const modalImg = document.getElementById("modal-img");
const modalTitle = document.getElementById("modal-title");
const openRaw = document.getElementById("open-raw");
const renameImageBtn = document.getElementById("rename-image-btn");
const deleteImageBtn = document.getElementById("delete-image-btn");
const copyBtn = document.getElementById("copy-link");
const closeBtn = document.getElementById("close-modal");

const workflowBox = document.getElementById("workflow-box");
const workflowTag = document.getElementById("workflow-tag");
const workflowProgressTrack = document.getElementById("workflow-progress-track");
const refreshWorkflowBtn = document.getElementById("refresh-workflow-btn");
const rerunWorkflowBtn = document.getElementById("rerun-workflow-btn");

const settingsDialog = document.getElementById("settings-dialog");
const openSettingsBtn = document.getElementById("open-settings");
const closeSettingsBtn = document.getElementById("close-settings");
const patInput = document.getElementById("pat-input");
const repoOwnerInput = document.getElementById("repo-owner-input");
const repoNameInput = document.getElementById("repo-name-input");
const publicComputerCheckbox = document.getElementById("public-computer-checkbox");
const checkAccessBtn = document.getElementById("check-access-btn");
const saveSettingsBtn = document.getElementById("save-settings-btn");
const clearSettingsBtn = document.getElementById("clear-settings");
const checkResultEl = document.getElementById("check-result");
const accessStatusEl = document.getElementById("access-status");
const newFolderBtn = document.getElementById("open-new-folder");
const uploadBtn = document.getElementById("open-upload");
const fileInput = document.getElementById("file-input");

const toastContainer = document.getElementById("toast-container");
const actionDialog = document.getElementById("action-dialog");
const actionDialogForm = document.getElementById("action-dialog-form");
const actionDialogTitle = document.getElementById("action-dialog-title");
const actionDialogClose = document.getElementById("action-dialog-close");
const actionDialogMessage = document.getElementById("action-dialog-message");
const actionDialogLabel = document.getElementById("action-dialog-label");
const actionDialogLabelText = document.getElementById("action-dialog-label-text");
const actionDialogInput = document.getElementById("action-dialog-input");
const actionDialogError = document.getElementById("action-dialog-error");
const actionDialogCancel = document.getElementById("action-dialog-cancel");
const actionDialogConfirm = document.getElementById("action-dialog-confirm");

let IMAGES = [];
let FOLDERS = ["."];
let PAGE_SIZE = 48;

let activeFolder = "ALL";
let filteredItems = [];
let renderedCount = 0;
let currentUrl = "";
let currentImageItem = null;
let latestRun = null;
let workflowPollTimer = null;

function showToast(message, variant = "info", durationMs = 4500) {
  if (!toastContainer) return;
  const toast = document.createElement("div");
  toast.className = `toast ${variant}`;
  toast.setAttribute("role", variant === "error" ? "alert" : "status");

  const text = document.createElement("span");
  text.textContent = message;

  const close = document.createElement("button");
  close.type = "button";
  close.className = "toast-close";
  close.setAttribute("aria-label", "Dismiss notification");
  close.textContent = "×";

  const remove = () => toast.remove();
  close.addEventListener("click", remove);

  toast.append(text, close);
  toastContainer.appendChild(toast);

  if (durationMs > 0) {
    setTimeout(remove, durationMs);
  }
}

function openActionDialog({
  title,
  message = "",
  withInput = false,
  label = "",
  placeholder = "",
  initialValue = "",
  confirmLabel = "Confirm",
  danger = false,
  validate = null
}) {
  if (!actionDialog || typeof actionDialog.showModal !== "function") {
    return Promise.resolve(null);
  }

  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (actionDialog.open) actionDialog.close();
      resolve(value);
    };

    actionDialogTitle.textContent = title;
    actionDialogMessage.textContent = message;
    actionDialogMessage.style.display = message ? "block" : "none";

    actionDialogLabel.style.display = withInput ? "flex" : "none";
    actionDialogLabelText.textContent = label;
    actionDialogInput.placeholder = placeholder;
    actionDialogInput.value = initialValue;

    actionDialogError.textContent = "";
    actionDialogError.style.color = "#fca5a5";

    actionDialogConfirm.textContent = confirmLabel;
    actionDialogConfirm.classList.toggle("danger-btn", Boolean(danger));
    actionDialogConfirm.classList.toggle("primary", !danger);

    const onSubmit = (e) => {
      e.preventDefault();
      if (!withInput) {
        finish(true);
        return;
      }
      const rawValue = actionDialogInput.value;
      if (typeof validate === "function") {
        const validationError = validate(rawValue);
        if (validationError) {
          actionDialogError.textContent = validationError;
          actionDialogInput.focus();
          return;
        }
      }
      finish(rawValue);
    };

    const onCancel = () => finish(withInput ? null : false);
    const onDialogCancel = (e) => {
      e.preventDefault();
      onCancel();
    };
    const onBackdropClick = (e) => {
      if (e.target === actionDialog) onCancel();
    };

    function cleanup() {
      actionDialogForm.removeEventListener("submit", onSubmit);
      actionDialogCancel.removeEventListener("click", onCancel);
      actionDialogClose.removeEventListener("click", onCancel);
      actionDialog.removeEventListener("cancel", onDialogCancel);
      actionDialog.removeEventListener("click", onBackdropClick);
    }

    actionDialogForm.addEventListener("submit", onSubmit);
    actionDialogCancel.addEventListener("click", onCancel);
    actionDialogClose.addEventListener("click", onCancel);
    actionDialog.addEventListener("cancel", onDialogCancel);
    actionDialog.addEventListener("click", onBackdropClick);

    actionDialog.showModal();
    if (withInput) {
      actionDialogInput.focus();
      actionDialogInput.select();
    } else {
      actionDialogConfirm.focus();
    }
  });
}

function requestInput(options) {
  return openActionDialog({ ...options, withInput: true });
}

function requestConfirm(options) {
  return openActionDialog({ ...options, withInput: false });
}

function inferRepoFromUrl() {
  const hostParts = window.location.hostname.split(".");
  const owner = hostParts.length >= 3 ? hostParts[0] : "";
  const pathParts = window.location.pathname.split("/").filter(Boolean);
  const repo = pathParts.length >= 1 ? pathParts[0] : "";
  return { owner, repo };
}

const inferredRepo = inferRepoFromUrl();

function defaultAuthState() {
  return {
    token: "",
    owner: inferredRepo.owner,
    repo: inferredRepo.repo,
    hasAccess: false,
    user: "",
    role: "",
    checkedAt: null,
    publicComputer: true
  };
}

function loadAuthState() {
  let sessionRaw = null;
  let localRaw = null;

  try {
    sessionRaw = sessionStorage.getItem(AUTH_STORAGE_KEY);
  } catch {}

  try {
    localRaw = localStorage.getItem(AUTH_STORAGE_KEY);
  } catch {}

  if (sessionRaw) {
    try {
      const parsed = JSON.parse(sessionRaw);
      return {
        ...defaultAuthState(),
        ...parsed,
        owner: parsed.owner || inferredRepo.owner,
        repo: parsed.repo || inferredRepo.repo,
        hasAccess: Boolean(parsed.hasAccess),
        publicComputer: parsed.publicComputer !== undefined ? Boolean(parsed.publicComputer) : true
      };
    } catch {
      return defaultAuthState();
    }
  }

  if (localRaw) {
    try {
      const parsed = JSON.parse(localRaw);
      return {
        ...defaultAuthState(),
        ...parsed,
        owner: parsed.owner || inferredRepo.owner,
        repo: parsed.repo || inferredRepo.repo,
        hasAccess: Boolean(parsed.hasAccess),
        publicComputer: false
      };
    } catch {
      return { ...defaultAuthState(), publicComputer: false };
    }
  }

  return defaultAuthState();
}

function saveAuthState(nextState) {
  const serialized = JSON.stringify(nextState);
  try {
    if (nextState.publicComputer) {
      sessionStorage.setItem(AUTH_STORAGE_KEY, serialized);
      localStorage.removeItem(AUTH_STORAGE_KEY);
    } else {
      localStorage.setItem(AUTH_STORAGE_KEY, serialized);
      sessionStorage.removeItem(AUTH_STORAGE_KEY);
    }
  } catch {}
}

function clearStoredAuthState() {
  try {
    localStorage.removeItem(AUTH_STORAGE_KEY);
    sessionStorage.removeItem(AUTH_STORAGE_KEY);
  } catch {}
}

let authState = loadAuthState();

function setSidebarCollapsed(collapsed) {
  layout.classList.toggle("sidebar-collapsed", collapsed);
  toggleSidebarBtn.setAttribute("aria-expanded", String(!collapsed));
  try {
    localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "1" : "0");
  } catch {}
}

try {
  if (localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1") {
    setSidebarCollapsed(true);
  }
} catch {}

toggleSidebarBtn.addEventListener("click", () => {
  const isCollapsed = layout.classList.contains("sidebar-collapsed");
  setSidebarCollapsed(!isCollapsed);
});

function stopWorkflowPolling() {
  if (workflowPollTimer) {
    clearInterval(workflowPollTimer);
    workflowPollTimer = null;
  }
}

function ensureWorkflowPolling(isRunning) {
  stopWorkflowPolling();
  if (isRunning && authState.token && authState.owner && authState.repo) {
    workflowPollTimer = setInterval(() => {
      fetchLatestWorkflowRun(false);
    }, 5000);
  }
}

function renderWorkflowUI(run) {
  const canUseActions = Boolean(authState.token && authState.owner && authState.repo);
  workflowBox.classList.toggle("visible", canUseActions);
  if (!canUseActions) {
    stopWorkflowPolling();
    return;
  }

  workflowTag.classList.remove("running", "success", "failed");
  workflowProgressTrack.classList.remove("active");
  rerunWorkflowBtn.style.display = "none";

  if (!run) {
    workflowTag.textContent = "Actions: No runs";
    workflowBox.title = `No workflow runs found on branch "${BRANCH}"`;
    ensureWorkflowPolling(false);
    return;
  }

  const runLabel = run.name || "Workflow";
  const runNum = run.run_number ? `#${run.run_number}` : "";
  workflowBox.title = `${runLabel} ${runNum} (${run.status}${run.conclusion ? ": " + run.conclusion : ""})`;

  if (run.status === "queued" || run.status === "in_progress") {
    const stateText = run.status === "queued" ? "Queued" : "Building";
    workflowTag.textContent = `${stateText} ${runNum}`;
    workflowTag.classList.add("running");
    workflowProgressTrack.classList.add("active");
    ensureWorkflowPolling(true);
    return;
  }

  ensureWorkflowPolling(false);

  if (run.conclusion === "failure" || run.conclusion === "timed_out" || run.conclusion === "startup_failure") {
    workflowTag.textContent = `Failed ${runNum}`;
    workflowTag.classList.add("failed");
    rerunWorkflowBtn.style.display = "inline-block";
    rerunWorkflowBtn.disabled = false;
    rerunWorkflowBtn.textContent = "Re-run";
  } else if (run.conclusion === "success") {
    workflowTag.textContent = `Success ${runNum}`;
    workflowTag.classList.add("success");
  } else {
    const label = run.conclusion || run.status || "Done";
    workflowTag.textContent = `${label} ${runNum}`;
    if (authState.hasAccess) {
      rerunWorkflowBtn.style.display = "inline-block";
      rerunWorkflowBtn.disabled = false;
      rerunWorkflowBtn.textContent = "Re-run";
    }
  }
}

async function fetchLatestWorkflowRun(showErrorInTag = false) {
  if (!authState.token || !authState.owner || !authState.repo) {
    renderWorkflowUI(null);
    return;
  }

  const url = `${repoBaseUrl()}/actions/runs?branch=${encodeURIComponent(BRANCH)}&per_page=1`;
  try {
    const res = await fetch(url, { headers: ghHeaders(false) });
    if (!res.ok) {
      if (showErrorInTag) {
        workflowTag.classList.remove("running", "success");
        workflowTag.classList.add("failed");
        workflowTag.textContent = `Actions (${res.status})`;
      }
      return;
    }
    const data = await res.json();
    const runs = Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
    latestRun = runs[0] || null;
    renderWorkflowUI(latestRun);
  } catch {
    if (showErrorInTag) {
      workflowTag.classList.remove("running", "success");
      workflowTag.classList.add("failed");
      workflowTag.textContent = "Actions error";
    }
  }
}

async function rerunLatestWorkflow() {
  if (!latestRun || !latestRun.id) {
    await fetchLatestWorkflowRun(true);
    if (!latestRun || !latestRun.id) {
      showToast("No workflow run available to re-run.", "error");
      return;
    }
  }

  rerunWorkflowBtn.disabled = true;
  rerunWorkflowBtn.textContent = "Starting...";

  try {
    const res = await fetch(
      `${repoBaseUrl()}/actions/runs/${encodeURIComponent(latestRun.id)}/rerun`,
      {
        method: "POST",
        headers: ghHeaders(true)
      }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.message || `Re-run failed (${res.status})`);
    }

    workflowTag.classList.remove("failed", "success");
    workflowTag.classList.add("running");
    workflowTag.textContent = "Queued...";
    workflowProgressTrack.classList.add("active");
    rerunWorkflowBtn.style.display = "none";

    setTimeout(() => fetchLatestWorkflowRun(false), 1200);
    ensureWorkflowPolling(true);
  } catch (err) {
    showToast(`Re-run failed: ${err.message}`, "error");
    rerunWorkflowBtn.disabled = false;
    rerunWorkflowBtn.textContent = "Re-run";
  }
}

refreshWorkflowBtn.addEventListener("click", () => fetchLatestWorkflowRun(true));
rerunWorkflowBtn.addEventListener("click", rerunLatestWorkflow);

function syncFolderActionButtons() {
  const allowed = Boolean(authState.hasAccess && authState.token);
  const canModifySelectedFolder = allowed && activeFolder !== "ALL" && activeFolder !== ".";
  renameFolderBtn.style.display = canModifySelectedFolder ? "inline-block" : "none";
  deleteFolderBtn.style.display = canModifySelectedFolder ? "inline-block" : "none";
  if (canModifySelectedFolder) {
    renameFolderBtn.title = `Rename folder "${activeFolder}"`;
    deleteFolderBtn.title = `Delete folder "${activeFolder}"`;
  }
}

function syncAccessUI() {
  const allowed = Boolean(authState.hasAccess && authState.token);
  newFolderBtn.style.display = allowed ? "inline-block" : "none";
  uploadBtn.style.display = allowed ? "inline-block" : "none";
  renameImageBtn.style.display = allowed ? "inline-block" : "none";
  deleteImageBtn.style.display = allowed ? "inline-block" : "none";
  syncFolderActionButtons();
  renderWorkflowUI(latestRun);

  if (allowed) {
    accessStatusEl.textContent = authState.user
      ? `Write access (${authState.user})`
      : "Write access";
    accessStatusEl.classList.add("granted");
  } else {
    accessStatusEl.textContent = "Read-only";
    accessStatusEl.classList.remove("granted");
  }
}

function populateSettingsForm() {
  patInput.value = authState.token || "";
  repoOwnerInput.value = authState.owner || "";
  repoNameInput.value = authState.repo || "";
  publicComputerCheckbox.checked = Boolean(authState.publicComputer);

  if (authState.hasAccess) {
    const when = authState.checkedAt ? new Date(authState.checkedAt).toLocaleString() : "";
    const storageLabel = authState.publicComputer ? "sessionStorage" : "localStorage";
    checkResultEl.style.color = "#6ee7b7";
    checkResultEl.textContent = `Access verified (${authState.role || "write"}) • saved in ${storageLabel}${when ? " • " + when : ""}.`;
  } else {
    checkResultEl.style.color = "var(--muted)";
    checkResultEl.textContent = "Not verified yet.";
  }
}

function ghHeaders(jsonContent = false) {
  const headers = {
    Authorization: `Bearer ${authState.token}`,
    Accept: "application/vnd.github+json"
  };
  if (jsonContent) {
    headers["Content-Type"] = "application/json";
  }
  return headers;
}

function repoBaseUrl() {
  return `https://api.github.com/repos/${encodeURIComponent(authState.owner)}/${encodeURIComponent(authState.repo)}`;
}

async function verifyRepoAccess(token, owner, repo) {
  if (!token) {
    return { ok: false, message: "Enter a GitHub token first." };
  }
  if (!owner || !repo) {
    return { ok: false, message: "Repository owner and name are required." };
  }

  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json"
  };

  const repoRes = await fetch(
    `https://api.github.com/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`,
    { headers }
  );

  if (!repoRes.ok) {
    const err = await repoRes.json().catch(() => ({}));
    return {
      ok: false,
      message: err.message || `Repository check failed (${repoRes.status}).`
    };
  }

  const repoData = await repoRes.json();
  const perms = repoData.permissions || {};
  const canWrite = Boolean(perms.push || perms.maintain || perms.admin);
  const role = perms.admin ? "admin" : perms.maintain ? "maintain" : perms.push ? "push" : "read";

  let username = "";
  try {
    const userRes = await fetch("https://api.github.com/user", { headers });
    if (userRes.ok) {
      const userData = await userRes.json();
      username = userData.login || "";
    }
  } catch {}

  if (!canWrite) {
    return {
      ok: false,
      message: `Authenticated${username ? " as " + username : ""}, but permission level is "${role}" (write access required).`
    };
  }

  return {
    ok: true,
    user: username,
    role,
    message: `Write access confirmed${username ? " for " + username : ""} (${role}).`
  };
}

openSettingsBtn.addEventListener("click", () => {
  populateSettingsForm();
  settingsDialog.showModal();
});

closeSettingsBtn.addEventListener("click", () => settingsDialog.close());

for (const input of [patInput, repoOwnerInput, repoNameInput]) {
  input.addEventListener("input", () => {
    authState.hasAccess = false;
    checkResultEl.style.color = "var(--muted)";
    checkResultEl.textContent = "Settings modified—click Check Access to verify.";
  });
}

publicComputerCheckbox.addEventListener("change", () => {
  authState = {
    ...authState,
    publicComputer: publicComputerCheckbox.checked
  };
  saveAuthState(authState);
});

checkAccessBtn.addEventListener("click", async () => {
  const token = patInput.value.trim();
  const owner = repoOwnerInput.value.trim();
  const repo = repoNameInput.value.trim();
  const publicComputer = publicComputerCheckbox.checked;

  checkAccessBtn.disabled = true;
  checkResultEl.style.color = "var(--muted)";
  checkResultEl.textContent = "Checking repository access...";

  try {
    const result = await verifyRepoAccess(token, owner, repo);
    authState = {
      token,
      owner,
      repo,
      hasAccess: result.ok,
      user: result.ok ? result.user : "",
      role: result.ok ? result.role : "",
      checkedAt: new Date().toISOString(),
      publicComputer
    };
    saveAuthState(authState);
    syncAccessUI();
    await fetchLatestWorkflowRun(false);

    checkResultEl.style.color = result.ok ? "#6ee7b7" : "#fca5a5";
    checkResultEl.textContent = result.message;
  } catch (err) {
    authState = {
      ...authState,
      token,
      owner,
      repo,
      hasAccess: false,
      publicComputer
    };
    saveAuthState(authState);
    syncAccessUI();
    checkResultEl.style.color = "#fca5a5";
    checkResultEl.textContent = `Check failed: ${err.message}`;
  } finally {
    checkAccessBtn.disabled = false;
  }
});

saveSettingsBtn.addEventListener("click", () => {
  const token = patInput.value.trim();
  const owner = repoOwnerInput.value.trim();
  const repo = repoNameInput.value.trim();
  const publicComputer = publicComputerCheckbox.checked;

  const sameCredentials =
    token === authState.token &&
    owner === authState.owner &&
    repo === authState.repo;

  authState = {
    ...authState,
    token,
    owner,
    repo,
    hasAccess: sameCredentials ? authState.hasAccess : false,
    publicComputer
  };
  saveAuthState(authState);
  syncAccessUI();
  fetchLatestWorkflowRun(false);
  settingsDialog.close();
});

clearSettingsBtn.addEventListener("click", () => {
  clearStoredAuthState();
  authState = defaultAuthState();
  latestRun = null;
  populateSettingsForm();
  syncAccessUI();
});

function bytesToBase64(bytes) {
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function ensureWriteAccess() {
  if (!authState.hasAccess || !authState.token) {
    populateSettingsForm();
    settingsDialog.showModal();
    throw new Error("Verify repository write access in Settings first.");
  }
}

function notifyWorkflowStarted() {
  workflowTag.classList.remove("failed", "success");
  workflowTag.classList.add("running");
  workflowTag.textContent = "Queued...";
  workflowProgressTrack.classList.add("active");
  rerunWorkflowBtn.style.display = "none";
  setTimeout(() => fetchLatestWorkflowRun(false), 1500);
  ensureWorkflowPolling(true);
}

async function getExistingFile(repoPath) {
  const encodedPath = repoPath.split("/").map(encodeURIComponent).join("/");
  const url = `${repoBaseUrl()}/contents/${encodedPath}?ref=${encodeURIComponent(BRANCH)}`;
  const res = await fetch(url, { headers: ghHeaders(false) });
  if (res.status === 404) return null;
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.message || `File lookup failed (${res.status})`);
  }
  return res.json();
}

async function getExistingFileSha(repoPath) {
  const data = await getExistingFile(repoPath);
  return data ? (data.sha || null) : null;
}

async function commitFile(repoPath, base64Content, message) {
  ensureWriteAccess();

  const cleanPath = repoPath.replace(/^\/+/, "");
  const sha = await getExistingFileSha(cleanPath);
  const encodedPath = cleanPath.split("/").map(encodeURIComponent).join("/");
  const url = `${repoBaseUrl()}/contents/${encodedPath}`;

  const payload = {
    message,
    content: base64Content,
    branch: BRANCH
  };
  if (sha) payload.sha = sha;

  const res = await fetch(url, {
    method: "PUT",
    headers: ghHeaders(true),
    body: JSON.stringify(payload)
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.message || `Commit failed (${res.status})`);
  }
  return res.json();
}

async function deleteSingleFile(repoPath, message) {
  ensureWriteAccess();

  const cleanPath = repoPath.replace(/^\/+/, "");
  const sha = await getExistingFileSha(cleanPath);
  if (!sha) {
    throw new Error(`File "${cleanPath}" was not found on branch "${BRANCH}".`);
  }

  const encodedPath = cleanPath.split("/").map(encodeURIComponent).join("/");
  const url = `${repoBaseUrl()}/contents/${encodedPath}`;

  const res = await fetch(url, {
    method: "DELETE",
    headers: ghHeaders(true),
    body: JSON.stringify({
      message,
      sha,
      branch: BRANCH
    })
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.message || `Delete failed (${res.status})`);
  }
  return res.json();
}

async function renameSingleFile(oldPath, newPath, message) {
  ensureWriteAccess();

  const cleanOld = oldPath.replace(/^\/+/, "");
  const cleanNew = newPath.replace(/^\/+/, "");
  if (cleanOld === cleanNew) {
    throw new Error("New file name is the same as the current name.");
  }

  const existingTarget = await getExistingFileSha(cleanNew);
  if (existingTarget) {
    throw new Error(`Target file "${cleanNew}" already exists.`);
  }

  const oldFile = await getExistingFile(cleanOld);
  if (!oldFile || !oldFile.sha) {
    throw new Error(`File "${cleanOld}" was not found on branch "${BRANCH}".`);
  }

  let base64Content = "";
  if (typeof oldFile.content === "string" && oldFile.content.length > 0) {
    base64Content = oldFile.content.replaceAll("\n", "");
  } else {
    const blobRes = await fetch(
      `${repoBaseUrl()}/git/blobs/${encodeURIComponent(oldFile.sha)}`,
      { headers: ghHeaders(false) }
    );
    if (!blobRes.ok) {
      const err = await blobRes.json().catch(() => ({}));
      throw new Error(err.message || `Failed to read blob (${blobRes.status})`);
    }
    const blobData = await blobRes.json();
    base64Content = (blobData.content || "").replaceAll("\n", "");
  }

  await commitFile(cleanNew, base64Content, message);
  await deleteSingleFile(cleanOld, message);
}

async function getBranchTreeSnapshot() {
  const refRes = await fetch(
    `${repoBaseUrl()}/git/ref/heads/${encodeURIComponent(BRANCH)}`,
    { headers: ghHeaders(false) }
  );
  if (!refRes.ok) {
    const err = await refRes.json().catch(() => ({}));
    throw new Error(err.message || `Failed to read branch ref (${refRes.status})`);
  }
  const refData = await refRes.json();
  const latestCommitSha = refData.object && refData.object.sha;
  if (!latestCommitSha) {
    throw new Error("Could not determine latest commit SHA.");
  }

  const commitRes = await fetch(
    `${repoBaseUrl()}/git/commits/${encodeURIComponent(latestCommitSha)}`,
    { headers: ghHeaders(false) }
  );
  if (!commitRes.ok) {
    const err = await commitRes.json().catch(() => ({}));
    throw new Error(err.message || `Failed to read commit (${commitRes.status})`);
  }
  const commitData = await commitRes.json();
  const baseTreeSha = commitData.tree && commitData.tree.sha;
  if (!baseTreeSha) {
    throw new Error("Could not determine base tree SHA.");
  }

  const treeRes = await fetch(
    `${repoBaseUrl()}/git/trees/${encodeURIComponent(baseTreeSha)}?recursive=1`,
    { headers: ghHeaders(false) }
  );
  if (!treeRes.ok) {
    const err = await treeRes.json().catch(() => ({}));
    throw new Error(err.message || `Failed to list repository tree (${treeRes.status})`);
  }
  const treeData = await treeRes.json();

  return {
    latestCommitSha,
    baseTreeSha,
    entries: treeData.tree || []
  };
}

async function commitTreeChanges(baseTreeSha, latestCommitSha, treeEntries, message) {
  const newTreeRes = await fetch(`${repoBaseUrl()}/git/trees`, {
    method: "POST",
    headers: ghHeaders(true),
    body: JSON.stringify({
      base_tree: baseTreeSha,
      tree: treeEntries
    })
  });
  if (!newTreeRes.ok) {
    const err = await newTreeRes.json().catch(() => ({}));
    throw new Error(err.message || `Failed to create updated tree (${newTreeRes.status})`);
  }
  const newTreeData = await newTreeRes.json();

  const createCommitRes = await fetch(`${repoBaseUrl()}/git/commits`, {
    method: "POST",
    headers: ghHeaders(true),
    body: JSON.stringify({
      message,
      tree: newTreeData.sha,
      parents: [latestCommitSha]
    })
  });
  if (!createCommitRes.ok) {
    const err = await createCommitRes.json().catch(() => ({}));
    throw new Error(err.message || `Failed to create commit (${createCommitRes.status})`);
  }
  const createdCommit = await createCommitRes.json();

  const updateRefRes = await fetch(
    `${repoBaseUrl()}/git/refs/heads/${encodeURIComponent(BRANCH)}`,
    {
      method: "PATCH",
      headers: ghHeaders(true),
      body: JSON.stringify({
        sha: createdCommit.sha,
        force: false
      })
    }
  );
  if (!updateRefRes.ok) {
    const err = await updateRefRes.json().catch(() => ({}));
    throw new Error(err.message || `Failed to update branch ref (${updateRefRes.status})`);
  }
}

async function deleteFolderRecursive(folderPath, message) {
  ensureWriteAccess();

  const cleanFolder = folderPath.trim().replace(/^\/+|\/+$/g, "");
  if (!cleanFolder || cleanFolder === ".") {
    throw new Error("Cannot delete the root folder.");
  }

  const snapshot = await getBranchTreeSnapshot();
  const prefix = `${cleanFolder}/`;
  const targets = snapshot.entries.filter(
    entry => entry.type === "blob" && typeof entry.path === "string" && entry.path.startsWith(prefix)
  );

  if (!targets.length) {
    throw new Error(`No files found inside folder "${cleanFolder}".`);
  }

  const treeChanges = targets.map(entry => ({
    path: entry.path,
    mode: entry.mode || "100644",
    type: "blob",
    sha: null
  }));

  await commitTreeChanges(snapshot.baseTreeSha, snapshot.latestCommitSha, treeChanges, message);
  return targets.length;
}

async function renameFolderRecursive(oldFolderPath, newFolderPath, message) {
  ensureWriteAccess();

  const cleanOld = oldFolderPath.trim().replace(/^\/+|\/+$/g, "");
  const cleanNew = newFolderPath.trim().replace(/^\/+|\/+$/g, "");
  if (!cleanOld || cleanOld === ".") {
    throw new Error("Cannot rename the root folder.");
  }
  if (!cleanNew || cleanNew === ".") {
    throw new Error("Enter a valid target folder name.");
  }
  if (cleanOld === cleanNew) {
    throw new Error("New folder name is the same as the current name.");
  }

  const snapshot = await getBranchTreeSnapshot();
  const oldPrefix = `${cleanOld}/`;
  const newPrefix = `${cleanNew}/`;
  const targets = snapshot.entries.filter(
    entry => entry.type === "blob" && typeof entry.path === "string" && entry.path.startsWith(oldPrefix)
  );

  if (!targets.length) {
    throw new Error(`No files found inside folder "${cleanOld}".`);
  }

  const existingNewPaths = new Set(
    snapshot.entries
      .filter(entry => entry.type === "blob" && typeof entry.path === "string")
      .map(entry => entry.path)
  );

  const treeChanges = [];
  for (const entry of targets) {
    const suffix = entry.path.slice(oldPrefix.length);
    const destPath = `${newPrefix}${suffix}`;
    if (existingNewPaths.has(destPath)) {
      throw new Error(`Target file "${destPath}" already exists.`);
    }
    treeChanges.push({
      path: destPath,
      mode: entry.mode || "100644",
      type: "blob",
      sha: entry.sha
    });
    treeChanges.push({
      path: entry.path,
      mode: entry.mode || "100644",
      type: "blob",
      sha: null
    });
  }

  await commitTreeChanges(snapshot.baseTreeSha, snapshot.latestCommitSha, treeChanges, message);
  return targets.length;
}

newFolderBtn.addEventListener("click", async () => {
  const rawName = await requestInput({
    title: "New Folder",
    label: "Folder path",
    placeholder: "e.g. events/2026",
    confirmLabel: "Create"
  });
  if (!rawName) return;
  const folderName = rawName.trim().replace(/^\/+|\/+$/g, "");
  if (!folderName) return;

  try {
    await commitFile(`${folderName}/.gitkeep`, "", `Create folder ${folderName}`);
    notifyWorkflowStarted();
    showToast(`Created folder "${folderName}". GitHub Actions will rebuild the gallery shortly.`, "success");
  } catch (err) {
    showToast(`Error: ${err.message}`, "error");
  }
});

renameFolderBtn.addEventListener("click", async () => {
  if (!activeFolder || activeFolder === "ALL" || activeFolder === ".") return;
  const folderToRename = activeFolder;
  const rawNewName = await requestInput({
    title: "Rename Folder",
    label: `New name for "${folderToRename}"`,
    initialValue: folderToRename,
    confirmLabel: "Rename"
  });
  if (!rawNewName) return;
  const newFolderName = rawNewName.trim().replace(/^\/+|\/+$/g, "");
  if (!newFolderName || newFolderName === folderToRename) return;

  renameFolderBtn.disabled = true;
  try {
    const movedCount = await renameFolderRecursive(
      folderToRename,
      newFolderName,
      `Rename folder ${folderToRename} to ${newFolderName}`
    );
    activeFolder = newFolderName;
    syncFolderActionButtons();
    notifyWorkflowStarted();
    showToast(
      `Renamed "${folderToRename}" to "${newFolderName}" (${movedCount} file(s)). GitHub Actions will update the gallery shortly.`,
      "success"
    );
  } catch (err) {
    showToast(`Folder rename failed: ${err.message}`, "error");
  } finally {
    renameFolderBtn.disabled = false;
  }
});

deleteFolderBtn.addEventListener("click", async () => {
  if (!activeFolder || activeFolder === "ALL" || activeFolder === ".") return;
  const folderToDelete = activeFolder;
  const matchingCount = IMAGES.filter(img => img.folder === folderToDelete).length;
  const confirmed = await requestConfirm({
    title: "Delete Folder",
    message: `Delete folder "${folderToDelete}" and all files inside it${matchingCount ? ` (${matchingCount} image(s) shown in gallery)` : ""}?`,
    confirmLabel: "Delete",
    danger: true
  });
  if (!confirmed) return;

  deleteFolderBtn.disabled = true;
  try {
    const deletedCount = await deleteFolderRecursive(
      folderToDelete,
      `Delete folder ${folderToDelete}`
    );
    activeFolder = "ALL";
    syncFolderActionButtons();
    notifyWorkflowStarted();
    showToast(`Deleted ${deletedCount} file(s) in "${folderToDelete}". GitHub Actions will update the gallery shortly.`, "success");
  } catch (err) {
    showToast(`Folder delete failed: ${err.message}`, "error");
  } finally {
    deleteFolderBtn.disabled = false;
  }
});

uploadBtn.addEventListener("click", () => {
  if (!authState.hasAccess || !authState.token) {
    populateSettingsForm();
    settingsDialog.showModal();
    return;
  }
  fileInput.click();
});

fileInput.addEventListener("change", async () => {
  const files = Array.from(fileInput.files || []);
  fileInput.value = "";
  if (!files.length) return;

  let targetFolder = activeFolder;
  if (!targetFolder || targetFolder === "ALL" || targetFolder === ".") {
    const chosen = await requestInput({
      title: "Upload Destination",
      label: "Target folder (leave blank for root)",
      placeholder: "e.g. events/2026",
      confirmLabel: "Upload"
    });
    if (chosen === null) return;
    targetFolder = chosen;
  }

  const cleanFolder = targetFolder.trim().replace(/^\/+|\/+$/g, "");

  try {
    for (const file of files) {
      const buf = new Uint8Array(await file.arrayBuffer());
      const b64 = bytesToBase64(buf);
      const destPath = cleanFolder ? `${cleanFolder}/${file.name}` : file.name;
      await commitFile(destPath, b64, `Upload ${destPath}`);
    }
    notifyWorkflowStarted();
    showToast(`Uploaded ${files.length} file(s). GitHub Actions will update the gallery shortly.`, "success");
  } catch (err) {
    showToast(`Upload failed: ${err.message}`, "error");
  }
});

function countForFolder(folder) {
  if (folder === "ALL") return IMAGES.length;
  return IMAGES.filter(img => img.folder === folder).length;
}

function buildFolderButtons() {
  folderList.innerHTML = "";
  syncFolderActionButtons();

  const entries = ["ALL", ...FOLDERS];
  for (const folder of entries) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "folder-btn" + (activeFolder === folder ? " active" : "");
    const label = folder === "ALL" ? "All Folders" : (folder === "." ? "Root (/)" : folder);
    const total = countForFolder(folder);
    btn.innerHTML = `<span class="folder-name">${label}</span><span class="folder-count">${total}</span>`;
    btn.addEventListener("click", () => {
      activeFolder = folder;
      buildFolderButtons();
      applyFilters();
    });
    folderList.appendChild(btn);
  }
}

function createCard(item) {
  const card = document.createElement("article");
  card.className = "card";
  card.innerHTML = `
    <div class="thumb-wrap">
      <img src="${item.thumb}" alt="${item.name}" loading="lazy">
    </div>
    <div class="caption" title="${item.href}">${item.name}</div>
    <div class="subcaption">${item.folder === "." ? "/" : item.folder}</div>
  `;
  card.addEventListener("click", () => {
    currentImageItem = item;
    currentUrl = new URL(item.href, window.location.href).href;
    modalImg.src = item.href;
    modalImg.alt = item.name;
    modalTitle.textContent = item.href;
    openRaw.href = item.href;
    copyBtn.textContent = "Copy Link";
    dialog.showModal();
  });
  return card;
}

renameImageBtn.addEventListener("click", async () => {
  if (!currentImageItem) return;
  const oldRepoPath = currentImageItem.href.replace(/^\.\//, "");
  const currentName = currentImageItem.name;
  const dotIdx = currentName.lastIndexOf(".");
  const oldExt = dotIdx > 0 ? currentName.slice(dotIdx) : "";

  const rawNewName = await requestInput({
    title: "Rename Image",
    label: `New file name for "${currentName}"`,
    initialValue: currentName,
    confirmLabel: "Rename",
    validate: (val) => val.includes("/")
      ? "Enter a file name without slashes to rename within the current folder."
      : ""
  });
  if (!rawNewName) return;
  let cleanNewName = rawNewName.trim().replace(/^\/+|\/+$/g, "");
  if (!cleanNewName) return;

  if (oldExt && !cleanNewName.includes(".")) {
    cleanNewName += oldExt;
  }

  const folderPrefix = currentImageItem.folder && currentImageItem.folder !== "."
    ? `${currentImageItem.folder}/`
    : "";
  const newRepoPath = `${folderPrefix}${cleanNewName}`;
  if (newRepoPath === oldRepoPath) return;

  renameImageBtn.disabled = true;
  try {
    await renameSingleFile(oldRepoPath, newRepoPath, `Rename ${oldRepoPath} to ${newRepoPath}`);
    dialog.close();
    currentImageItem = null;
    notifyWorkflowStarted();
    showToast(`Renamed "${oldRepoPath}" to "${newRepoPath}". GitHub Actions will update the gallery shortly.`, "success");
  } catch (err) {
    showToast(`Rename failed: ${err.message}`, "error");
  } finally {
    renameImageBtn.disabled = false;
  }
});

deleteImageBtn.addEventListener("click", async () => {
  if (!currentImageItem) return;
  const repoPath = currentImageItem.href.replace(/^\.\//, "");
  const confirmed = await requestConfirm({
    title: "Delete Image",
    message: `Delete "${repoPath}" from ${BRANCH}?`,
    confirmLabel: "Delete",
    danger: true
  });
  if (!confirmed) return;

  deleteImageBtn.disabled = true;
  try {
    await deleteSingleFile(repoPath, `Delete ${repoPath}`);
    dialog.close();
    currentImageItem = null;
    notifyWorkflowStarted();
    showToast(`Deleted "${repoPath}". GitHub Actions will update the gallery shortly.`, "success");
  } catch (err) {
    showToast(`Delete failed: ${err.message}`, "error");
  } finally {
    deleteImageBtn.disabled = false;
  }
});

function updatePager() {
  const total = filteredItems.length;
  count.textContent = total;
  pagerStatus.textContent = total === 0
    ? "No matching images."
    : `Showing ${renderedCount} of ${total} images`;
  loadMoreBtn.style.display = renderedCount < total ? "inline-block" : "none";
}

function appendNextBatch() {
  const nextSlice = filteredItems.slice(renderedCount, renderedCount + PAGE_SIZE);
  const fragment = document.createDocumentFragment();
  for (const item of nextSlice) {
    fragment.appendChild(createCard(item));
  }
  grid.appendChild(fragment);
  renderedCount += nextSlice.length;
  updatePager();
}

function resetAndRender(items) {
  filteredItems = items;
  renderedCount = 0;
  grid.innerHTML = "";
  appendNextBatch();
}

function applyFilters() {
  const q = filter.value.trim().toLowerCase();
  currentFolderEl.textContent = activeFolder === "ALL"
    ? "All Folders"
    : (activeFolder === "." ? "Root (/)" : activeFolder);
  const matches = IMAGES.filter(img => {
    const folderOk = activeFolder === "ALL" || img.folder === activeFolder;
    const textOk = !q || img.name.toLowerCase().includes(q) || img.href.toLowerCase().includes(q);
    return folderOk && textOk;
  });
  resetAndRender(matches);
}

loadMoreBtn.addEventListener("click", appendNextBatch);
filter.addEventListener("input", applyFilters);

copyBtn.addEventListener("click", async () => {
  if (!currentUrl) return;
  try {
    await navigator.clipboard.writeText(currentUrl);
    copyBtn.textContent = "Copied";
  } catch {
    copyBtn.textContent = "Failed";
  }
});

closeBtn.addEventListener("click", () => dialog.close());
dialog.addEventListener("click", (e) => {
  if (e.target === dialog) dialog.close();
});

async function loadGalleryData() {
  try {
    const res = await fetch(DATA_URL, { cache: "no-store" });
    if (!res.ok) {
      throw new Error(`Failed to load ${DATA_URL} (${res.status})`);
    }
    const data = await res.json();
    IMAGES = Array.isArray(data.images) ? data.images : [];
    FOLDERS = Array.isArray(data.folders) && data.folders.length ? data.folders : ["."];
    PAGE_SIZE = Number(data.pageSize) || 48;
  } catch (err) {
    IMAGES = [];
    FOLDERS = ["."];
    pagerStatus.textContent = `Could not load gallery data: ${err.message}`;
  }

  filteredItems = IMAGES.slice();
  syncAccessUI();
  buildFolderButtons();
  applyFilters();
  fetchLatestWorkflowRun(false);
}

loadGalleryData();
