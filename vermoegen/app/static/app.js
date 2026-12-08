// Rückfrage vor dem Löschen und sofortiges Absenden von Filtern (CSP erlaubt nur Skripte von hier).
document.addEventListener("submit", (e) => {
  const frage = e.target.dataset.frage;
  if (frage && !window.confirm(frage)) e.preventDefault();
});
document.addEventListener("change", (e) => {
  if (e.target.matches("[data-sofort]")) e.target.form.submit();
});
