const fields = {
  secondsPerSegment: document.querySelector("#secondsPerSegment"),
  segmentCount: document.querySelector("#segmentCount"),
  charsPerSecond: document.querySelector("#charsPerSecond"),
  platform: document.querySelector("#platform"),
  style: document.querySelector("#style"),
  tone: document.querySelector("#tone"),
  imageLabelPrefix: document.querySelector("#imageLabelPrefix"),
  imageStartIndex: document.querySelector("#imageStartIndex"),
  tailFramePrefix: document.querySelector("#tailFramePrefix"),
  videoRequirement: document.querySelector("#videoRequirement"),
  useAi: document.querySelector("#useAi"),
  sourceText: document.querySelector("#sourceText"),
};

const buttons = {
  generate: document.querySelector("#generate"),
  fillDemo: document.querySelector("#fillDemo"),
  copyDoubao: document.querySelector("#copyDoubao"),
  copyScript: document.querySelector("#copyScript"),
  downloadJson: document.querySelector("#downloadJson"),
};

const stats = document.querySelector("#stats");
const resultMeta = document.querySelector("#resultMeta");
const notice = document.querySelector("#notice");
const segmentsEl = document.querySelector("#segments");

let lastResult = null;

const demoText =
  "很多人做短视频，一上来就急着写完整稿子，但真正影响完播率的，往往不是字数，而是节奏。你要先把信息拆成观众能连续接住的小段：开头给理由，中间给证据，最后给结论。每一段只解决一个问题，镜头和字幕也围绕这个问题服务。这样剪辑的时候不会乱，观众也更容易看下去。";

function loadConfig() {
  const saved = JSON.parse(localStorage.getItem("clipCopyAgentConfig") || "{}");
  fields.secondsPerSegment.value = saved.secondsPerSegment || "5";
  fields.segmentCount.value = saved.segmentCount || "";
  fields.charsPerSecond.value = saved.charsPerSecond || "4.5";
  fields.platform.value = saved.platform || "抖音";
  fields.style.value = "多个短动漫视频";
  fields.tone.value = saved.tone || "清晰、有吸引力";
  fields.imageLabelPrefix.value = saved.imageLabelPrefix || "图";
  fields.imageStartIndex.value = saved.imageStartIndex || "1";
  fields.tailFramePrefix.value = saved.tailFramePrefix || "图finally";
  fields.videoRequirement.value = saved.videoRequirement || "生成无背景音乐的16：9视频。";
  fields.useAi.checked = saved.useAi ?? true;
}

function saveConfig() {
  const config = collectPayload();
  delete config.api_key;
  delete config.source_text;
  localStorage.setItem(
    "clipCopyAgentConfig",
    JSON.stringify({
      secondsPerSegment: config.seconds_per_segment,
      segmentCount: config.segment_count,
      charsPerSecond: config.chars_per_second,
      platform: config.platform,
      style: config.style,
      tone: config.tone,
      imageLabelPrefix: config.image_label_prefix,
      imageStartIndex: config.image_start_index,
      tailFramePrefix: config.tail_frame_prefix,
      videoRequirement: config.video_requirement,
      useAi: config.use_ai,
    }),
  );
}

function collectPayload() {
  return {
    seconds_per_segment: Number(fields.secondsPerSegment.value || 5),
    segment_count: fields.segmentCount.value.trim(),
    chars_per_second: Number(fields.charsPerSecond.value || 4.5),
    platform: fields.platform.value,
    style: fields.style.value,
    tone: fields.tone.value.trim(),
    audience: "普通观众",
    image_label_prefix: fields.imageLabelPrefix.value.trim() || "图",
    image_start_index: Number(fields.imageStartIndex.value || 1),
    tail_frame_prefix: fields.tailFramePrefix.value.trim() || "图finally",
    video_requirement:
      fields.videoRequirement.value.trim() || "生成无背景音乐的16：9视频。",
    use_ai: fields.useAi.checked,
    source_text: fields.sourceText.value.trim(),
  };
}

function updateStats() {
  const payload = collectPayload();
  const textLength = payload.source_text.replace(/\s/g, "").length;
  const charsPerSegment = Math.max(
    1,
    payload.seconds_per_segment * payload.chars_per_second,
  );
  const estimated = payload.segment_count
    ? Number(payload.segment_count)
    : Math.ceil(textLength / charsPerSegment);
  stats.textContent = `${textLength} 字，预计 ${Math.max(0, estimated)} 段`;
}

async function generate() {
  const payload = collectPayload();

  console.log('[前端调试] use_ai:', payload.use_ai);
  console.log('[前端调试] checkbox状态:', fields.useAi.checked);
  console.log('[前端调试] 完整payload:', payload);

  if (!payload.source_text) {
    showNotice("请输入原始文字。", true);
    return;
  }

  // 如果勾选了 AI 润色，提示用户
  if (payload.use_ai) {
    showNotice("正在使用 AI 生成文案...");
  } else {
    showNotice("正在使用本地规则生成文案...");
  }

  saveConfig();
  setLoading(true);

  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();

    console.log('[前端调试] 服务器返回:', data);

    if (!response.ok) {
      throw new Error(data.error || "生成失败");
    }
    lastResult = data;
    renderResult(data);
  } catch (error) {
    showNotice(error.message || String(error), true);
  } finally {
    setLoading(false);
  }
}

function renderResult(data) {
  const modeText =
    data.mode === "ai"
      ? "AI 已生成"
      : data.mode === "local_fallback"
        ? "已使用本地兜底"
        : "本地拆分";
  resultMeta.textContent = `${modeText} · ${data.segments.length} 段 · ${formatDuration(
    data.total_duration_seconds,
  )}`;

  if (data.warning) {
    showNotice(data.warning);
  } else {
    showNotice("");
  }

  segmentsEl.classList.remove("empty");
  segmentsEl.innerHTML = data.segments
    .map(
      (segment) => `
        <article class="segment">
          <div class="timebox">
            <strong>#${escapeHtml(segment.index)}</strong>
            <span>${escapeHtml(segment.start)} - ${escapeHtml(segment.end)}</span>
            <span>${escapeHtml(segment.duration_seconds)} 秒</span>
            <span>${escapeHtml(segment.image_label || "")}</span>
            <span>尾帧 ${escapeHtml(segment.output_tail_frame_label || "")}</span>
          </div>
          <div>
            <div class="segment-head">
              <span class="tag">${escapeHtml(segment.image_label || "")}人物</span>
              ${
                segment.previous_tail_frame_label
                  ? `<span class="tag warm">承接 ${escapeHtml(segment.previous_tail_frame_label)}</span>`
                  : `<span class="tag">开场</span>`
              }
              <button class="mini-copy" type="button" data-copy-index="${escapeHtml(segment.index)}">复制本段豆包</button>
            </div>
            <p class="copy">${escapeHtml(segment.copy)}</p>
            <span class="subtitle">${escapeHtml(segment.subtitle)}</span>
            <div class="detail-grid">
              <div class="detail"><b>画面</b><br />${escapeHtml(segment.visual)}</div>
              <div class="detail"><b>环境</b><br />${escapeHtml(segment.environment || "")}</div>
              <div class="detail"><b>衔接</b><br />${escapeHtml(segment.continuity || "")}</div>
              <div class="detail"><b>声音</b><br />${escapeHtml(segment.audio)}</div>
            </div>
            <pre class="prompt-box">${escapeHtml(segment.doubao_prompt || "")}</pre>
          </div>
        </article>
      `,
    )
    .join("");
}

function showNotice(message, isError = false) {
  notice.hidden = !message;
  notice.textContent = message;
  notice.classList.toggle("error", isError);
}

function setLoading(isLoading) {
  buttons.generate.disabled = isLoading;
  buttons.generate.textContent = isLoading ? "生成中..." : "生成文案";
}

async function copyScript() {
  if (!lastResult) {
    showNotice("还没有可复制的脚本。", true);
    return;
  }
  const text = lastResult.segments
    .map((segment) => `${segment.start}-${segment.end} ${segment.copy}`)
    .join("\n");
  await navigator.clipboard.writeText(text);
  showNotice("口播脚本已复制。");
}

async function copyDoubao() {
  if (!lastResult) {
    showNotice("还没有可复制的豆包提示词。", true);
    return;
  }
  const text =
    lastResult.full_doubao_prompts ||
    lastResult.segments.map((segment) => segment.doubao_prompt).join("\n\n");
  await navigator.clipboard.writeText(text);
  showNotice("豆包提示词已复制。");
}

async function copyOneDoubao(index) {
  if (!lastResult) {
    showNotice("还没有可复制的豆包提示词。", true);
    return;
  }
  const segment = lastResult.segments.find((item) => String(item.index) === String(index));
  if (!segment) {
    showNotice("没有找到这一段。", true);
    return;
  }
  await navigator.clipboard.writeText(segment.doubao_prompt || "");
  showNotice(`第 ${segment.index} 段豆包提示词已复制。`);
}

function downloadJson() {
  if (!lastResult) {
    showNotice("还没有可导出的结果。", true);
    return;
  }
  const blob = new Blob([JSON.stringify(lastResult, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `clip-copy-${Date.now()}.json`;
  anchor.click();
  URL.revokeObjectURL(url);
}

function formatDuration(seconds) {
  const value = Number(seconds || 0);
  if (value < 60) {
    return `${value.toFixed(value % 1 === 0 ? 0 : 1)} 秒`;
  }
  const minutes = Math.floor(value / 60);
  const rest = Math.round(value % 60);
  return `${minutes} 分 ${rest} 秒`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

loadConfig();
updateStats();

Object.values(fields).forEach((field) => {
  field.addEventListener("input", updateStats);
  field.addEventListener("change", updateStats);
});

buttons.generate.addEventListener("click", generate);
buttons.fillDemo.addEventListener("click", () => {
  fields.sourceText.value = demoText;
  updateStats();
});
buttons.copyDoubao.addEventListener("click", copyDoubao);
buttons.copyScript.addEventListener("click", copyScript);
buttons.downloadJson.addEventListener("click", downloadJson);
segmentsEl.addEventListener("click", (event) => {
  const button = event.target.closest("[data-copy-index]");
  if (!button) {
    return;
  }
  copyOneDoubao(button.dataset.copyIndex);
});
