/** A desktop notification, shown only when the reader is not looking at this page. */
export function notify(id: string, title: string, body: string): void {
  if (typeof Notification === "undefined" || Notification.permission !== "granted" || document.hasFocus()) return;
  const note = new Notification(title, { body, tag: id });
  note.onclick = () => { window.focus(); note.close(); };
}
