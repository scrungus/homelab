const list = document.querySelector("#domain-list");
const status = document.querySelector("#status");
const filter = document.querySelector("#filter");
const copy = document.querySelector("#copy");
let domains = null;
let stale = false;

function render() {
  if (!domains) {
    status.textContent = "Domain list unavailable. Retrying automatically.";
    return;
  }
  const query = filter.value.trim().toLowerCase();
  const matches = domains.filter((name) => name.includes(query));
  const entries = matches.map((name) => {
    const link = document.createElement("a");
    link.href = "https://" + name;
    link.textContent = name;
    const item = document.createElement("li");
    item.append(link);
    return item;
  });
  list.replaceChildren(...entries);
  const count = query ? `${matches.length} of ${domains.length} domains` : `${domains.length} domains`;
  status.textContent = stale ? `${count} · Refresh unavailable` : count;
}

async function refresh() {
  try {
    const response = await fetch("domains.json", {cache: "no-store"});
    if (!response.ok) throw new Error("Domain index unavailable");
    const result = await response.json();
    if (stale || JSON.stringify(result.domains) !== JSON.stringify(domains)) {
      domains = result.domains;
      stale = false;
      render();
    }
  } catch {
    stale = true;
    render();
  } finally {
    window.setTimeout(refresh, 30_000);
  }
}

copy.addEventListener("click", async () => {
  const command = document.querySelector("#command");
  try {
    await navigator.clipboard.writeText(command.textContent);
    copy.textContent = "Copied";
  } catch {
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(command);
    selection.removeAllRanges();
    selection.addRange(range);
    copy.textContent = "Command selected";
  }
  window.setTimeout(() => { copy.textContent = "Copy command"; }, 1800);
});
filter.addEventListener("input", render);
refresh();
