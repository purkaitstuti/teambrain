export function formatTimestamp(ts) {
  if (!ts) return null;
  try {
    const date = new Date(typeof ts === "number" ? ts * 1000 : ts);
    if (isNaN(date.getTime())) return null;
    return date.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit"
    });
  } catch {
    return null;
  }
}
