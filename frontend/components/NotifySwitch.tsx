"use client";

import { useEffect, useState } from "react";

export function NotifySwitch() {
  const [state, setState] = useState<NotificationPermission | null>(null);
  useEffect(() => { if (typeof Notification !== "undefined") setState(Notification.permission); }, []);
  if (state === null) return null;
  if (state === "granted") return <p className="mt-3 text-soft">Desktop notifications are on. Keep this site open in any tab.</p>;
  if (state === "denied") return <p className="mt-3 text-soft">Your browser is blocking notifications for this site. You can allow them from the icon beside the address.</p>;
  return (
    <button type="button" className="control mt-4 !bg-raised !text-ink" onClick={() => void Notification.requestPermission().then(setState)}>
      Notify me on the desktop
    </button>
  );
}
