/**
 * Tells other open tabs of this browser that saved farms or fields changed, so they read them again
 * (KNOWN_ISSUES K-21). The message carries no data: each tab reads its own storage.
 */
export function openLandChanges(name = "dala-land-changes") {
  const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(name);
  return {
    announce: () => channel?.postMessage("changed"),
    subscribe: (onChange: () => void) => {
      if (channel) channel.onmessage = () => onChange();
    },
    close: () => channel?.close(),
  };
}
