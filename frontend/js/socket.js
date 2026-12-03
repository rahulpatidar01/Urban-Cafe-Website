/* Socket.IO connection for customers (authenticated with the table-session token). Falls back to polling in pages if it can't connect. */
(function () {
  const U = window.UC;
  const EVENTS = ["notification_created", "item_status_updated", "order_updated", "order_accepted", "order_ready", "new_order", "bill_generated",
    "payment_received", "payment_failed", "session_closed", "session_reopened"];
  U.connectSocket = () => {
    const s = U.getSession();
    if (!s || !s.access_token || typeof io === "undefined" || U._sock) return null;
    const sock = io(U.SOCKET_URL, { auth: { kind: "customer", token: s.access_token }, transports: ["websocket", "polling"], reconnection: true, reconnectionDelay: 1000 });
    U._sock = sock;
    EVENTS.forEach((ev) => sock.on(ev, (d) => U.emit("rt:" + ev, d)));
    sock.on("connect", () => U.emit("rt:connected"));
    sock.on("connect_error", () => U.emit("rt:offline"));
    return sock;
  };
})();
