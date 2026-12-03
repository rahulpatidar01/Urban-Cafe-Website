
(function () {
  const U = window.UC;
  let scanner = null;
  let scanning = false;

  const modal = () => document.getElementById("qr-scanner-modal");
  const status = () => document.getElementById("qr-status");

  async function stopCamera() {
    if (scanner && scanning) {
      try {
        await scanner.stop();
      } catch (e) {}
      scanning = false;
    }

    if (scanner) {
      try {
        scanner.clear();
      } catch (e) {}
      scanner = null;
    }
  }

  U.openQrScanner = () => {
    const box = modal();
    if (!box) return U.toast("QR scanner is unavailable.", "err");

    box.style.display = "flex";
    status().textContent = "Open your camera and scan the QR code on your table.";
  };

  async function startCamera() {
    const startBtn = document.getElementById("qr-start");

    if (!window.Html5Qrcode) {
      status().textContent = "Scanner library could not be loaded. Please refresh.";
      return;
    }

    startBtn.disabled = true;
    status().textContent = "Requesting camera permission…";

    try {
      scanner = new Html5Qrcode("qr-reader");

      const cameras = await Html5Qrcode.getCameras();

      if (!cameras.length) {
        throw new Error("No camera found on this device.");
      }

      const camera = cameras.find(c => /back|rear|environment/i.test(c.label))
        || cameras[cameras.length - 1];

      await scanner.start(
        camera.id,
        { fps: 10, qrbox: { width: 230, height: 230 } },
        async (decodedText) => {
          if (!scanning) return;

          scanning = false;
          status().textContent = "QR detected. Checking table…";
          startBtn.disabled = true;

          await stopCamera();

          try {
            const qrUrl = new URL(decodedText);
            const token = qrUrl.searchParams.get("table");

            if (
              qrUrl.origin !== location.origin ||
              qrUrl.pathname !== "/menu.html" ||
              !token
            ) {
              throw new Error("Invalid Urban Café table QR code.");
            }

            status().textContent = "Table QR accepted. Connecting…";

            location.href = "cart.html?table=" + encodeURIComponent(token);
          } catch (e) {
            status().textContent = e.message || "Invalid QR code. Please try again.";
            startBtn.disabled = false;
          }
        },
        () => {}
      );

      scanning = true;
      status().textContent = "Camera is active. Point it at your table QR code.";
    } catch (e) {
      status().textContent = e.message || "Unable to start camera. Allow camera permission.";
      await stopCamera();
      startBtn.disabled = false;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("qr-start")?.addEventListener("click", startCamera);

    document.getElementById("qr-close")?.addEventListener("click", async () => {
      await stopCamera();
      modal().style.display = "none";
      document.getElementById("qr-start").disabled = false;
    });
  });
})();
