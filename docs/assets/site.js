const status = document.querySelector("#copy-status");

for (const button of document.querySelectorAll("[data-copy]")) {
  const source = document.getElementById(button.dataset.copy);
  const label = button.textContent;
  let reset;
  button.hidden = false;

  button.addEventListener("click", async () => {
    window.clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(source.textContent.trim());
      button.textContent = "Copied";
      status.textContent = `${label.replace("Copy ", "")} copied to clipboard.`;
    } catch {
      const range = document.createRange();
      range.selectNodeContents(source);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Text selected";
      status.textContent = "Text selected. Use your device’s copy command.";
    }
    reset = window.setTimeout(() => {
      button.textContent = label;
      status.textContent = "";
    }, 2500);
  });
}
