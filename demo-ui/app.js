(() => {
  const $ = (id) => document.getElementById(id);
  const apiBase = () => $("apiBase").value.replace(/\/+$/, "");

  let activeRequestId = null;
  let pollTimer = null;
  let lastJsonResults = [];

  // Tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  async function loadModels() {
    const sel = $("modelSelect");
    sel.innerHTML = "";
    try {
      const res = await fetch(`${apiBase()}/api/lambda/functions`);
      const items = await res.json();
      items.forEach((fn) => {
        const opt = document.createElement("option");
        opt.value = fn.id;
        opt.textContent = `${fn.id} (${fn.kind || "ocr"})`;
        sel.appendChild(opt);
      });
    } catch (err) {
      $("monitorStatus").textContent = `Lỗi tải model: ${err.message}`;
    }
  }

  function drawAnnotationsOnCanvas(imageSrc, annotations) {
    const canvas = $("previewCanvas");
    const ctx = canvas.getContext("2d");
    const img = new Image();
    img.onload = () => {
      canvas.width = img.width;
      canvas.height = img.height;
      ctx.drawImage(img, 0, 0);
      ctx.lineWidth = 2;
      ctx.font = "14px sans-serif";

      (annotations || []).forEach((ann) => {
        const pts = ann.points || [];
        if (pts.length >= 2) {
          ctx.strokeStyle = ann.kind === "face" ? "#38bdf8" : "#22c55e";
          if (ann.shape === "rectangle" && pts.length === 2) {
            const [x1, y1] = pts[0];
            const [x2, y2] = pts[1];
            ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
          } else {
            ctx.beginPath();
            ctx.moveTo(pts[0][0], pts[0][1]);
            pts.slice(1).forEach(([x, y]) => ctx.lineTo(x, y));
            ctx.closePath();
            ctx.stroke();
          }
          const label = ann.transcription ? `${ann.transcription} (${ann.confidence})` : `${ann.kind} (${ann.confidence})`;
          ctx.fillStyle = "rgba(15, 23, 42, 0.75)";
          ctx.fillRect(pts[0][0], Math.max(0, pts[0][1] - 18), ctx.measureText(label).width + 8, 18);
          ctx.fillStyle = "#fff";
          ctx.fillText(label, pts[0][0] + 4, Math.max(13, pts[0][1] - 4));
        }
      });
    };
    img.src = imageSrc;
  }

  function updateMetricsUI(m, processed, total) {
    const pct = total > 0 ? Math.round((processed / total) * 100) : 0;
    $("progressFill").style.width = `${pct}%`;
    $("progressText").textContent = `${processed} / ${total} ảnh (${pct}%)`;
    $("mTotalTime").textContent = `${(m.total_time_sec || 0).toFixed(2)} s`;
    $("mAvgTime").textContent = `${(m.avg_time_per_image_sec || 0).toFixed(2)} s`;
    $("mEta").textContent = `${(m.eta_sec || 0).toFixed(2)} s`;
    $("mAvgVram").textContent = `${(m.avg_vram_mb || 0).toFixed(1)} MB`;
    $("mTotalVram").textContent = `${(m.total_vram_mb || 0).toFixed(1)} MB`;
    $("mAvgRam").textContent = `${(m.avg_ram_mb || 0).toFixed(1)} MB`;
    $("mTotalRam").textContent = `${(m.total_ram_mb || 0).toFixed(1)} MB`;
  }

  $("btnRefreshModels").addEventListener("click", loadModels);

  $("btnTestSingle").addEventListener("click", async () => {
    const file = $("singleImageInput").files[0];
    const funcId = $("modelSelect").value;
    if (!file || !funcId) {
      $("monitorStatus").textContent = "Chọn model và 1 ảnh trước khi test.";
      return;
    }
    const fd = new FormData();
    fd.append("image", file);
    $("monitorStatus").textContent = "Đang gọi inference 1 ảnh...";
    try {
      const res = await fetch(`${apiBase()}/api/lambda/functions/${funcId}`, { method: "POST", body: fd });
      const data = await res.json();
      lastJsonResults = data.annotations || [];
      $("jsonOutput").textContent = JSON.stringify(lastJsonResults, null, 2);
      const m = data.metrics || {};
      updateMetricsUI(
        {
          total_time_sec: (m.inference_ms || 0) / 1000,
          avg_time_per_image_sec: (m.inference_ms || 0) / 1000,
          eta_sec: 0,
          avg_vram_mb: m.vram_mb || 0,
          total_vram_mb: m.vram_mb || 0,
          avg_ram_mb: m.ram_mb || 0,
          total_ram_mb: m.ram_mb || 0,
        },
        1,
        1
      );
      drawAnnotationsOnCanvas(URL.createObjectURL(file), lastJsonResults);
      $("monitorStatus").textContent = `Hoàn tất (${res.status}).`;
    } catch (err) {
      $("monitorStatus").textContent = `Lỗi: ${err.message}`;
    }
  });

  $("btnStartAuto").addEventListener("click", async () => {
    const funcId = $("modelSelect").value;
    const taskId = $("taskIdInput").value.trim();
    if (!funcId || !taskId) {
      $("monitorStatus").textContent = "Cần nhập Task ID và chọn Model để chạy Auto-Annotate toàn tập.";
      return;
    }
    try {
      const res = await fetch(`${apiBase()}/api/lambda/requests`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ function_id: funcId, task_id: taskId }),
      });
      const data = await res.json();
      if (!res.ok) {
        $("monitorStatus").textContent = `Lỗi: ${data.detail || res.status}`;
        return;
      }
      activeRequestId = data.id;
      $("btnCancelAuto").disabled = false;
      $("monitorStatus").textContent = `Đang chạy request ${activeRequestId}...`;
      pollTimer = setInterval(pollRequest, 1000);
    } catch (err) {
      $("monitorStatus").textContent = `Lỗi: ${err.message}`;
    }
  });

  async function pollRequest() {
    if (!activeRequestId) return;
    try {
      const res = await fetch(`${apiBase()}/api/lambda/requests/${activeRequestId}`);
      const data = await res.json();
      updateMetricsUI(data.metrics || {}, data.processed_images || 0, data.total_images || 0);
      lastJsonResults = data.results || [];
      $("jsonOutput").textContent = JSON.stringify(lastJsonResults, null, 2);
      if (["finished", "failed", "cancelled"].includes(data.status)) {
        clearInterval(pollTimer);
        pollTimer = null;
        $("btnCancelAuto").disabled = true;
        $("monitorStatus").textContent = `Trạng thái: ${data.status}${data.error ? " — " + data.error : ""}`;
      }
    } catch (err) {
      clearInterval(pollTimer);
      $("monitorStatus").textContent = `Lỗi polling: ${err.message}`;
    }
  }

  $("btnCancelAuto").addEventListener("click", async () => {
    if (!activeRequestId) return;
    await fetch(`${apiBase()}/api/lambda/requests/${activeRequestId}`, { method: "DELETE" });
    $("monitorStatus").textContent = "Đã gửi yêu cầu hủy.";
  });

  $("btnDownloadJson").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(lastJsonResults, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "auto_annotations_sample.json";
    a.click();
  });

  // Tab 2: 12 Endpoints
  const endpoints = [
    { method: "GET", path: "/api/lambda/functions", body: "" },
    { method: "GET", path: "/api/lambda/functions/paddleocr-vietocr", body: "" },
    { method: "POST", path: "/api/lambda/functions/paddleocr-vietocr", body: '{"image_id": "<uuid>"}' },
    { method: "GET", path: "/api/lambda/requests", body: "" },
    { method: "POST", path: "/api/lambda/requests", body: '{"function_id": "paddleocr-vietocr", "task_id": "<uuid>"}' },
    { method: "GET", path: "/api/lambda/requests/<uuid>", body: "" },
    { method: "DELETE", path: "/api/lambda/requests/<uuid>", body: "" },
    { method: "GET", path: "/api/functions/", body: "" },
    { method: "POST", path: "/api/functions/", body: '{"name": "Demo Fn", "provider": "nuclio", "url": "http://127.0.0.1:8070", "kind": "ocr"}' },
    { method: "GET", path: "/api/functions/<uuid>", body: "" },
    { method: "DELETE", path: "/api/functions/<uuid>", body: "" },
    { method: "GET", path: "/api/functions/<uuid>/preview", body: "" },
  ];

  endpoints.forEach((ep) => {
    const li = document.createElement("li");
    li.innerHTML = `<span class="method-pill">${ep.method}</span><code>${ep.path}</code>`;
    li.addEventListener("click", () => {
      $("reqMethod").value = ep.method;
      $("reqPath").value = ep.path;
      $("reqBody").value = ep.body;
    });
    $("endpointList").appendChild(li);
  });

  $("btnSendReq").addEventListener("click", async () => {
    const method = $("reqMethod").value;
    const path = $("reqPath").value.trim();
    const body = $("reqBody").value.trim();
    const t0 = performance.now();
    try {
      const opts = { method, headers: {} };
      if (method === "POST" && body) {
        opts.headers["Content-Type"] = "application/json";
        opts.body = body;
      }
      const res = await fetch(`${apiBase()}${path}`, opts);
      const ms = (performance.now() - t0).toFixed(1);
      $("respStatus").textContent = res.status;
      $("respLatency").textContent = `${ms} ms`;
      const text = await res.text();
      try {
        $("respBody").textContent = JSON.stringify(JSON.parse(text), null, 2);
      } catch {
        $("respBody").textContent = text || "(empty)";
      }
    } catch (err) {
      $("respStatus").textContent = "ERR";
      $("respBody").textContent = err.message;
    }
  });

  async function loadNativeFunctions() {
    const wrap = $("fnList");
    wrap.innerHTML = "";
    try {
      const res = await fetch(`${apiBase()}/api/functions/`);
      const items = await res.json();
      items.forEach((fn) => {
        const div = document.createElement("div");
        div.className = "fn-item";
        div.innerHTML = `<span><strong>${fn.name}</strong> (${fn.kind})</span>`;
        const btns = document.createElement("div");
        btns.className = "inline";
        const prevBtn = document.createElement("button");
        prevBtn.className = "btn secondary";
        prevBtn.textContent = "Preview";
        prevBtn.onclick = () => {
          $("fnPreviewWrap").style.display = "block";
          $("fnPreviewImg").src = `${apiBase()}/api/functions/${fn.id}/preview`;
        };
        const delBtn = document.createElement("button");
        delBtn.className = "btn danger";
        delBtn.textContent = "Xóa";
        delBtn.onclick = async () => {
          await fetch(`${apiBase()}/api/functions/${fn.id}`, { method: "DELETE" });
          loadNativeFunctions();
        };
        btns.append(prevBtn, delBtn);
        div.appendChild(btns);
        wrap.appendChild(div);
      });
    } catch {
      wrap.textContent = "Không tải được danh sách Native Functions.";
    }
  }

  $("btnRefreshFns").addEventListener("click", loadNativeFunctions);
  $("btnCreateFn").addEventListener("click", async () => {
    const name = $("fnName").value.trim();
    if (!name) return;
    await fetch(`${apiBase()}/api/functions/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        url: $("fnUrl").value.trim(),
        kind: $("fnKind").value,
        provider: "nuclio",
      }),
    });
    $("fnName").value = "";
    loadNativeFunctions();
  });

  loadModels();
  loadNativeFunctions();
})();
