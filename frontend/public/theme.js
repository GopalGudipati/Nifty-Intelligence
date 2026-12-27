// Applied before first paint so a saved light theme does not flash dark.
try {
  if (localStorage.getItem("theme") !== "light") document.documentElement.classList.add("dark");
} catch {
  document.documentElement.classList.add("dark");
}
