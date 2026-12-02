document.addEventListener('DOMContentLoaded', () => {
  const paper = document.getElementById('qc-reader-paper');
  if (!paper) return;
  for (const name of ['contextmenu', 'dragstart', 'copy']) {
    paper.addEventListener(name, event => event.preventDefault());
  }
});
