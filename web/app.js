// Personal Super-Agent Workbench Frontend Controller (Zero External CDN Dependencies)

const state = {
  overview: null,
  voiceTab: 'style', // 'style' | 'pairs'
  activeScriptPath: '',
  originalDraftSnapshot: '',
  activeScriptData: null,
  scriptLoadSeq: 0,
  activeVariant: 'full',
  activeWikiPath: 'USER.md',
  themeTags: [],
  selectedOralTags: new Set(),
  activeWikiTag: '',
  wikiSearchQuery: '',
  wikiTreeCache: null,
  trendsData: null,
  activeTrendCat: '全部',
  tpScrolling: false,
  tpTimer: null,
};

async function api(path, options = {}) {
  const opts = {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  };
  if (opts.body && typeof opts.body !== 'string') {
    opts.body = JSON.stringify(opts.body);
  }
  const resp = await fetch(path, opts);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `请求失败 (${resp.status})`);
  }
  return data;
}

function toast(message) {
  const wrap = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = message;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

function escapeHtml(raw) {
  return String(raw || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function formatTeleprompterHtml(text) {
  let html = escapeHtml(text);
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\[(停顿[^\]]*|换气)\]/g, '<span class="tp-pause">[$1]</span>');
  return html;
}

function toLiveTeleprompterText(plainText) {
  const trimmed = String(plainText || '').trim();
  if (!trimmed) return '';
  if (/\[(停顿[^\]]*|换气)\]/.test(trimmed)) return trimmed;
  return trimmed
    .split(/\n{2,}/)
    .map((para) =>
      para
        .trim()
        .replace(/([。！？])/g, '$1 [换气]\n')
        .replace(/\n{2,}/g, '\n')
        .trim()
    )
    .filter(Boolean)
    .join('\n\n');
}

function isFullEditorDirty() {
  const editorVal = document.getElementById('script-full-editor').value.trim();
  const snapshot = (state.originalDraftSnapshot || '').trim();
  return editorVal !== snapshot;
}

function resolveTeleprompterPayload() {
  const editorVal = document.getElementById('script-full-editor').value.trim();
  const topic = (state.activeScriptData && state.activeScriptData.topic) || '当前编辑文稿';

  // If the user edited or pasted text in the editor, always prioritize their live text
  if (editorVal && (!state.activeScriptData || isFullEditorDirty())) {
    return {
      raw: toLiveTeleprompterText(editorVal),
      label: state.activeScriptData ? `提词器 · ${topic}（已同步编辑框修改）` : '提词器 · 编辑框文稿',
    };
  }

  // If viewing the 30s hook tab (and editor wasn't modified), open the hook in teleprompter
  if (state.activeVariant === 'hook' && state.activeScriptData && state.activeScriptData.short_hook_script) {
    return {
      raw: toLiveTeleprompterText(state.activeScriptData.short_hook_script),
      label: `提词器 · ${topic}（30秒钩子）`,
    };
  }

  const savedTp = state.activeScriptData && state.activeScriptData.teleprompter_script;
  if (savedTp) {
    return {
      raw: savedTp,
      label: `提词器 · ${topic}`,
    };
  }

  return {
    raw: editorVal ? toLiveTeleprompterText(editorVal) : '',
    label: `提词器 · ${topic}`,
  };
}

function renderWikiMarkdown(text) {
  let html = escapeHtml(text);
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(
    /\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|([^\[\]]*))?\]\]/g,
    (_, target, alias) => {
      const label = alias || target;
      return `<button type="button" class="wikilink-chip" data-wikilink="${escapeHtml(target.trim())}">[[${escapeHtml(label.trim())}]]</button>`;
    }
  );
  return html;
}

// ─── Navigation & Theme ──────────────────────────────────────────────────────

function initNavigation() {
  const savedTheme = localStorage.getItem('pagent-theme') || 'dark';
  document.documentElement.setAttribute('data-theme', savedTheme);

  document.getElementById('theme-toggle-btn').addEventListener('click', () => {
    const cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', cur);
    localStorage.setItem('pagent-theme', cur);
  });

  document.querySelectorAll('.nav-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      const view = btn.dataset.view;
      switchMainView(view);
    });
  });
}

function switchMainView(view) {
  document.querySelectorAll('.nav-tab').forEach((b) => {
    b.classList.toggle('active', b.dataset.view === view);
  });
  document.querySelectorAll('.view-panel').forEach((panel) => {
    panel.classList.toggle('hidden', panel.id !== `view-${view}`);
  });
  if (view === 'trends') {
    loadLatestTrends();
  } else if (view === 'wiki') {
    loadThemeTags();
    loadWikiTree();
    loadTodos();
    if (state.activeWikiPath) loadWikiDoc(state.activeWikiPath);
  } else if (view === 'settings') {
    loadSettingsForm();
  }
}

// ─── Overview & Top Metrics ──────────────────────────────────────────────────

async function refreshOverview() {
  const data = await api('/api/overview');
  state.overview = data;

  const badge = document.getElementById('llm-mode-badge');
  const offlineHint = document.getElementById('oral-offline-hint');
  if (data.llm.live) {
    badge.className = 'badge badge-success';
    badge.textContent = `大模型在线 · ${data.llm.worker_model}`;
    if (offlineHint) offlineHint.classList.add('hidden');
  } else {
    badge.className = 'badge badge-warning';
    badge.textContent = '离线模式（可在「模型设置」填 Key）';
    if (offlineHint) offlineHint.classList.remove('hidden');
  }

  const tierMap = { emerging: '初学阶段', established: '已熟悉你的风格', validated: '深度契合' };
  document.getElementById('stat-voice-tier').textContent = tierMap[data.voice.confidence] || data.voice.confidence;
  document.getElementById('stat-voice-samples').textContent = `已学 ${data.voice.sample_count} 篇样本 · 建议句长 ${data.voice.avg_clause_target} 字`;
  document.getElementById('stat-scripts').textContent = String(data.stats.scripts);
  document.getElementById('stat-unread').textContent = String(data.stats.articles);
  const artTotalEl = document.getElementById('stat-articles-total');
  if (artTotalEl) artTotalEl.textContent = `其中未读 ${data.stats.unread_articles} 篇 · 支持按标签筛选`;
  document.getElementById('stat-ideas-principles').textContent = `${data.stats.ideas} / ${data.stats.principles}`;
  document.getElementById('stat-passthrough').textContent = `${data.runtime.direct_passthrough_count} 次`;
  document.getElementById('stat-router-evals').textContent = `任务派发 ${data.runtime.router_eval_count} 次`;
  document.getElementById('oral-cpm-input').value = data.llm.speaking_cpm;

  syncVoiceEditor();
  renderRuntimePanel(data.runtime);
}

async function loadThemeTags() {
  try {
    const data = await api('/api/wiki/tags');
    state.themeTags = data.tags || [];
    renderOralTagPicker();
    renderWikiTagFilterChips();
  } catch (err) {
    // non-fatal
  }
}

function renderOralTagPicker() {
  const box = document.getElementById('oral-tag-picker');
  if (!box) return;
  if (!state.themeTags.length) {
    box.innerHTML = '<span class="muted-xs">暂无主题标签（在素材库入库文稿后自动显示）</span>';
    return;
  }
  box.innerHTML = state.themeTags
    .map((item) => {
      const active = state.selectedOralTags.has(item.tag) ? 'active' : '';
      return `<button type="button" class="chip oral-tag-chip ${active}" data-oral-tag="${escapeHtml(item.tag)}">${escapeHtml(item.tag)}<span class="chip-count">${item.count}</span></button>`;
    })
    .join('');

  box.querySelectorAll('[data-oral-tag]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const tag = btn.dataset.oralTag;
      if (state.selectedOralTags.has(tag)) {
        state.selectedOralTags.delete(tag);
      } else {
        state.selectedOralTags.add(tag);
      }
      renderOralTagPicker();
      renderOralTagMatches();
    });
  });
  renderOralTagMatches();
}

function renderOralTagMatches() {
  const preview = document.getElementById('oral-tag-matches');
  if (!preview) return;
  const chosen = Array.from(state.selectedOralTags);
  if (!chosen.length) {
    preview.classList.add('hidden');
    preview.innerHTML = '';
    return;
  }
  // Collect docs matching all chosen tags first, or any chosen tag as fallback
  const docByPath = new Map();
  const hitCount = new Map();
  state.themeTags.forEach((t) => {
    if (!state.selectedOralTags.has(t.tag)) return;
    (t.docs || []).forEach((d) => {
      docByPath.set(d.rel_path, d);
      hitCount.set(d.rel_path, (hitCount.get(d.rel_path) || 0) + 1);
    });
  });
  const sortedDocs = Array.from(docByPath.values()).sort(
    (a, b) => (hitCount.get(b.rel_path) || 0) - (hitCount.get(a.rel_path) || 0)
  );
  const topDocs = sortedDocs.slice(0, 5);
  const linksHtml = topDocs
    .map(
      (d) =>
        `<button type="button" class="wikilink-chip" data-preview-doc="${escapeHtml(d.rel_path)}">${escapeHtml(d.title.slice(0, 26))}</button>`
    )
    .join('');

  preview.classList.remove('hidden');
  preview.innerHTML =
    `<span>已选 <strong>${escapeHtml(chosen.join(' + '))}</strong>，命中 <strong>${sortedDocs.length}</strong> 篇本地文稿，将优先参考：</span>` +
    linksHtml;

  preview.querySelectorAll('[data-preview-doc]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeWikiPath = btn.dataset.previewDoc;
      switchMainView('wiki');
    });
  });
}

function renderWikiTagFilterChips() {
  const box = document.getElementById('wiki-tag-filter-chips');
  if (!box) return;
  const allBtn = `<button type="button" class="chip ${state.activeWikiTag === '' ? 'active' : ''}" data-wiki-tag="">全部文稿</button>`;
  const tagBtns = state.themeTags
    .map(
      (item) =>
        `<button type="button" class="chip ${state.activeWikiTag === item.tag ? 'active' : ''}" data-wiki-tag="${escapeHtml(item.tag)}">${escapeHtml(item.tag)}<span class="chip-count">${item.count}</span></button>`
    )
    .join('');
  box.innerHTML = allBtn + tagBtns;

  box.querySelectorAll('[data-wiki-tag]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeWikiTag = btn.dataset.wikiTag;
      renderWikiTagFilterChips();
      loadWikiTree();
    });
  });
}

function syncVoiceEditor() {
  if (!state.overview) return;
  const editor = document.getElementById('voice-profile-editor');
  editor.value =
    state.voiceTab === 'style'
      ? state.overview.voice.style_raw
      : state.overview.voice.golden_pairs_raw;
}

// ─── View 1: Oral Studio ─────────────────────────────────────────────────────

function initOralStudio() {
  // Upload local .md / .txt file into sample textarea
  document.getElementById('oral-file-input').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const text = await file.text();
    document.getElementById('oral-sample-content').value = text;
    const titleInput = document.getElementById('oral-sample-title');
    if (!titleInput.value.trim()) {
      titleInput.value = file.name.replace(/\.(md|txt)$/i, '');
    }
    toast(`已载入文件：${file.name}`);
  });

  document.getElementById('oral-ingest-btn').addEventListener('click', async () => {
    const btn = document.getElementById('oral-ingest-btn');
    const title = document.getElementById('oral-sample-title').value.trim();
    const content = document.getElementById('oral-sample-content').value.trim();
    const source_role = document.getElementById('oral-sample-role').value;
    if (!content) {
      toast('请先上传或粘贴口播样本文本');
      return;
    }
    btn.disabled = true;
    btn.textContent = '正在提炼声纹指标...';
    try {
      const res = await api('/api/oral/ingest', {
        method: 'POST',
        body: { title, content, source_role },
      });
      const box = document.getElementById('oral-ingest-result');
      box.classList.remove('hidden');
      box.innerHTML =
        `<strong>已入库：</strong><code>${escapeHtml(res.saved_rel_path)}</code><br/>` +
        `平均气口句长 <strong>${res.metrics.avg_clause_chars} 字</strong> · 短句占比 <strong>${Math.round(res.metrics.short_clause_ratio * 100)}%</strong><br/>` +
        `高频连接词：${escapeHtml((res.metrics.top_connectors || []).join('、') || '自然短句衔接')}`;
      document.getElementById('oral-sample-content').value = '';
      document.getElementById('oral-sample-title').value = '';
      await refreshOverview();
      toast('个人表达声纹档案已更新');
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '入库并更新个人声纹画像';
    }
  });

  // Switch between my-oral-style.md and golden-pairs.md
  document.getElementById('voice-tab-style').addEventListener('click', () => {
    state.voiceTab = 'style';
    document.getElementById('voice-tab-style').classList.add('active');
    document.getElementById('voice-tab-pairs').classList.remove('active');
    syncVoiceEditor();
  });
  document.getElementById('voice-tab-pairs').addEventListener('click', () => {
    state.voiceTab = 'pairs';
    document.getElementById('voice-tab-pairs').classList.add('active');
    document.getElementById('voice-tab-style').classList.remove('active');
    syncVoiceEditor();
  });

  document.getElementById('save-voice-profile-btn').addEventListener('click', async () => {
    const val = document.getElementById('voice-profile-editor').value;
    const body = state.voiceTab === 'style' ? { style_raw: val } : { golden_pairs_raw: val };
    try {
      await api('/api/oral/profile', { method: 'PUT', body });
      await refreshOverview();
      toast('声纹档案已保存');
    } catch (err) {
      toast(err.message);
    }
  });

  // Clear selected oral theme tags
  const clearTagsBtn = document.getElementById('clear-oral-tags-btn');
  if (clearTagsBtn) {
    clearTagsBtn.addEventListener('click', () => {
      state.selectedOralTags.clear();
      renderOralTagPicker();
    });
  }

  // Preset topic chips
  document.querySelectorAll('.topic-preset').forEach((chip) => {
    chip.addEventListener('click', () => {
      document.getElementById('oral-topic-input').value = chip.dataset.topic;
      if (chip.dataset.tags) {
        state.selectedOralTags = new Set(
          chip.dataset.tags
            .split(',')
            .map((t) => t.trim())
            .filter(Boolean)
        );
        renderOralTagPicker();
      }
    });
  });

  // Draft oral script
  const triggerDraft = async () => {
    const topic = document.getElementById('oral-topic-input').value.trim();
    const tags = Array.from(state.selectedOralTags);
    if (!topic && !tags.length) {
      toast('请先写一件想聊的小事，或至少勾选一个主题标签');
      return;
    }
    const duration_minutes = parseFloat(document.getElementById('oral-minutes-input').value) || 5.0;
    const chars_per_minute = parseInt(document.getElementById('oral-cpm-input').value, 10) || 220;
    const btn = document.getElementById('oral-draft-btn');
    btn.disabled = true;
    btn.textContent = '正在参考所选素材并写稿...';
    try {
      const bundle = await api('/api/oral/draft', {
        method: 'POST',
        body: { topic, duration_minutes, chars_per_minute, tags },
      });
      renderActiveScript({
        rel_path: bundle.rel_path,
        topic: bundle.topic,
        outline_card: bundle.outline_card,
        full_script: bundle.full_script,
        teleprompter_script: bundle.teleprompter_script,
        short_hook_script: bundle.short_hook_script,
        referenced_wiki_paths: bundle.referenced_wiki_paths,
        audit: bundle.audit,
        status: 'draft',
      });
      document.getElementById('oral-evolve-result').classList.add('hidden');
      await loadOralScriptsList();
      await refreshOverview();
      toast('已生成多版本专属口播稿');
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '生成专属口播稿';
    }
  };

  document.getElementById('oral-draft-btn').addEventListener('click', triggerDraft);
  document.getElementById('oral-topic-input').addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey || !e.shiftKey) && e.key === 'Enter') {
      e.preventDefault();
      triggerDraft();
    }
  });

  // Variant subtabs
  document.querySelectorAll('.script-variant-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      state.activeVariant = tab.dataset.variant;
      document.querySelectorAll('.script-variant-tab').forEach((t) => {
        t.classList.toggle('active', t === tab);
      });
      ['full', 'teleprompter', 'hook', 'refs'].forEach((v) => {
        document.getElementById(`variant-pane-${v}`).classList.toggle('hidden', v !== state.activeVariant);
      });
    });
  });

  // Live-sync teleprompter preview when the user edits the full script editor
  document.getElementById('script-full-editor').addEventListener('input', () => {
    const val = document.getElementById('script-full-editor').value.trim();
    const tpText =
      !isFullEditorDirty() && state.activeScriptData && state.activeScriptData.teleprompter_script
        ? state.activeScriptData.teleprompter_script
        : toLiveTeleprompterText(val);
    document.getElementById('script-teleprompter-view').innerHTML = formatTeleprompterHtml(tpText);
  });

  // Copy button
  document.getElementById('copy-script-btn').addEventListener('click', async () => {
    let textToCopy = document.getElementById('script-full-editor').value;
    if (state.activeVariant === 'teleprompter') {
      textToCopy =
        isFullEditorDirty() || !state.activeScriptData
          ? toLiveTeleprompterText(textToCopy)
          : state.activeScriptData.teleprompter_script;
    } else if (state.activeVariant === 'hook' && state.activeScriptData) {
      textToCopy = state.activeScriptData.short_hook_script;
    }
    if (!textToCopy) {
      toast('当前没有可复制的文稿');
      return;
    }
    await navigator.clipboard.writeText(textToCopy);
    toast('已复制到剪贴板');
  });

  // Diff Evolution button
  document.getElementById('oral-evolve-btn').addEventListener('click', async () => {
    const edited_final = document.getElementById('script-full-editor').value.trim();
    if (!edited_final) {
      toast('请先生成或加载一篇口播稿');
      return;
    }
    const original_draft = state.originalDraftSnapshot || edited_final;
    const btn = document.getElementById('oral-evolve-btn');
    btn.disabled = true;
    btn.textContent = '正在比对改稿差异...';
    try {
      const res = await api('/api/oral/evolve', {
        method: 'POST',
        body: {
          script_rel_path: state.activeScriptPath,
          original_draft,
          edited_final,
        },
      });
      state.originalDraftSnapshot = edited_final;
      if (res.script) {
        state.activeScriptData.teleprompter_script = res.script.teleprompter_script;
        document.getElementById('script-teleprompter-view').innerHTML = formatTeleprompterHtml(
          res.script.teleprompter_script
        );
      }
      const box = document.getElementById('oral-evolve-result');
      box.classList.remove('hidden');
      const obsItems = (res.observations_updated || [])
        .map((o) => `<li>[${escapeHtml(o.tier)} · 累计 ${o.count} 次] ${escapeHtml(o.description)}</li>`)
        .join('');
      const promoted = (res.newly_validated || []).length
        ? `<br/><strong>本次正式晋升为 Validated 核心声纹规则：${res.newly_validated.length} 条！</strong>`
        : '';
      box.innerHTML =
        `<strong>定稿已保存！</strong> 单句平均长度变化：<code>${res.avg_clause_delta >= 0 ? '+' : ''}${res.avg_clause_delta} 字</code>` +
        (obsItems ? `<ul style="margin-top:6px;padding-left:18px;">${obsItems}</ul>` : '（本次未检测到显著句式替换，定稿已归档）') +
        promoted;
      await loadOralScriptsList();
      await refreshOverview();
      toast('定稿已保存并回写个人声纹库');
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '保存定稿并反哺声纹（Diff 进化）';
    }
  });
}

async function loadOralScriptsList() {
  const data = await api('/api/oral/scripts');
  const container = document.getElementById('oral-scripts-list');
  if (!data.items.length) {
    container.innerHTML = '<p class="muted-xs pad-sm">尚无脚本，在右侧输入任意主题生成第一篇吧。</p>';
    return;
  }
  container.innerHTML = data.items
    .map(
      (item) => `
      <div class="list-row ${item.rel_path === state.activeScriptPath ? 'active' : ''}" data-script-path="${escapeHtml(item.rel_path)}">
        <div class="row-between">
          <strong>${escapeHtml(item.topic)}</strong>
          <span class="badge ${item.status === 'finalized' ? 'badge-success' : 'badge-neutral'}">${escapeHtml(item.status)}</span>
        </div>
        <span class="muted-xs">${item.char_count} 字 · 约 ${item.estimated_seconds} 秒 · ${escapeHtml(item.created_at)}</span>
      </div>`
    )
    .join('');

  container.querySelectorAll('[data-script-path]').forEach((row) => {
    row.addEventListener('click', async () => {
      const seq = ++state.scriptLoadSeq;
      const doc = await api(`/api/oral/script?path=${encodeURIComponent(row.dataset.scriptPath)}`);
      if (seq !== state.scriptLoadSeq) return;
      renderActiveScript({
        rel_path: doc.rel_path,
        topic: doc.meta.topic || doc.rel_path,
        outline_card: doc.outline_card,
        full_script: doc.full_script,
        teleprompter_script: doc.teleprompter_script,
        short_hook_script: doc.short_hook_script,
        referenced_wiki_paths: Array.isArray(doc.meta.wiki_refs) ? doc.meta.wiki_refs : [],
        audit: {
          estimated_seconds: doc.meta.estimated_seconds || 0,
          char_count: doc.meta.char_count || doc.full_script.length,
          banned_hits_removed: [],
          passed: true,
        },
        audit_markdown: doc.audit_markdown,
        status: doc.meta.status || 'draft',
      });
      await loadOralScriptsList();
    });
  });
}

function renderActiveScript(bundle) {
  state.activeScriptPath = bundle.rel_path;
  state.originalDraftSnapshot = bundle.full_script;
  state.activeScriptData = bundle;

  document.getElementById('active-script-title').textContent = `口播脚本：${bundle.topic}`;
  document.getElementById('active-script-outline').textContent = bundle.outline_card || bundle.rel_path;

  const audit = bundle.audit || {};
  const badgesEl = document.getElementById('active-script-badges');
  badgesEl.innerHTML =
    `<span class="badge badge-info">约 ${audit.estimated_seconds || 0} 秒 (${audit.char_count || 0} 字)</span>` +
    `<span class="badge ${bundle.status === 'finalized' ? 'badge-success' : 'badge-neutral'}">${escapeHtml(bundle.status || 'draft')}</span>` +
    (audit.banned_hits_removed && audit.banned_hits_removed.length
      ? `<span class="badge badge-warning">已自动净化 ${audit.banned_hits_removed.length} 处 AI 套话</span>`
      : '<span class="badge badge-success">零 AI 违禁词</span>');

  document.getElementById('script-full-editor').value = bundle.full_script || '';
  document.getElementById('script-teleprompter-view').innerHTML = formatTeleprompterHtml(
    bundle.teleprompter_script || bundle.full_script || ''
  );
  document.getElementById('script-hook-view').textContent = bundle.short_hook_script || '';

  const refs = (bundle.referenced_wiki_paths || [])
    .map(
      (p) =>
        `<button type="button" class="wikilink-chip" data-jump-doc="${escapeHtml(p)}">${escapeHtml(p)}</button>`
    )
    .join(' ');
  document.getElementById('script-refs-view').innerHTML =
    `<strong>串联的个人知识库节点：</strong> ${refs || '无直接历史条目（纯声纹模板生成）'}\n\n` +
    `<strong>文稿归档路径：</strong> <code>vault/${escapeHtml(bundle.rel_path)}</code>\n\n` +
    escapeHtml(bundle.audit_markdown || '');

  document.querySelectorAll('[data-jump-doc]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeWikiPath = btn.dataset.jumpDoc;
      switchMainView('wiki');
    });
  });
}

// ─── Teleprompter Modal ──────────────────────────────────────────────────────

function initTeleprompter() {
  const modal = document.getElementById('teleprompter-modal');
  const stage = document.getElementById('teleprompter-scroll-stage');
  const content = document.getElementById('teleprompter-stage-content');
  const playBtn = document.getElementById('tp-play-btn');
  const speedRange = document.getElementById('tp-speed-range');
  const fontRange = document.getElementById('tp-fontsize-range');
  const widthRange = document.getElementById('tp-width-range');
  const widthValue = document.getElementById('tp-width-value');
  const posRange = document.getElementById('tp-pos-range');
  const posValue = document.getElementById('tp-pos-value');

  const stopScroll = () => {
    state.tpScrolling = false;
    playBtn.textContent = '开始自动滚屏';
    if (state.tpTimer) {
      clearInterval(state.tpTimer);
      state.tpTimer = null;
    }
  };

  document.getElementById('open-teleprompter-btn').addEventListener('click', () => {
    const { raw, label } = resolveTeleprompterPayload();
    if (!raw) {
      toast('请先生成或输入一篇口播稿再打开提词器');
      return;
    }
    const titleEl = document.getElementById('tp-title');
    if (titleEl) titleEl.textContent = label;
    content.innerHTML = formatTeleprompterHtml(raw);
    modal.classList.remove('hidden');
    stage.scrollTop = 0;
  });

  playBtn.addEventListener('click', () => {
    if (state.tpScrolling) {
      stopScroll();
    } else {
      state.tpScrolling = true;
      playBtn.textContent = '暂停滚屏';
      state.tpTimer = setInterval(() => {
        const step = Number(speedRange.value) * 0.45;
        stage.scrollTop += step;
      }, 30);
    }
  });

  document.getElementById('tp-reset-btn').addEventListener('click', () => {
    stage.scrollTop = 0;
  });

  fontRange.addEventListener('input', () => {
    content.style.fontSize = `${fontRange.value}px`;
  });

  const applyLayout = () => {
    const pct = Number(widthRange.value);
    const pos = posRange ? Number(posRange.value) : 50;
    const leftMargin = ((100 - pct) * pos) / 100;
    content.style.width = `${pct}%`;
    content.style.maxWidth = `${pct}%`;
    content.style.marginLeft = `${leftMargin.toFixed(1)}%`;
    content.style.marginRight = '0';
    widthValue.textContent = `${pct}%`;
    if (posValue) {
      if (pos === 0) posValue.textContent = '最左';
      else if (pos < 45) posValue.textContent = `偏左 ${pos}%`;
      else if (pos <= 55) posValue.textContent = '居中';
      else if (pos < 100) posValue.textContent = `偏右 ${pos}%`;
      else posValue.textContent = '最右';
    }
    localStorage.setItem('pagent-tp-width', String(pct));
    localStorage.setItem('pagent-tp-pos', String(pos));
  };

  const savedWidth = localStorage.getItem('pagent-tp-width');
  const savedPos = localStorage.getItem('pagent-tp-pos');
  if (savedWidth) widthRange.value = savedWidth;
  if (savedPos && posRange) posRange.value = savedPos;

  widthRange.addEventListener('input', applyLayout);
  if (posRange) posRange.addEventListener('input', applyLayout);
  applyLayout();

  const closeModal = () => {
    stopScroll();
    modal.classList.add('hidden');
  };
  document.getElementById('tp-close-btn').addEventListener('click', closeModal);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.classList.contains('hidden')) {
      closeModal();
    }
  });
}

// ─── View 2: Super-agent Console ─────────────────────────────────────────────

function initConsole() {
  document.querySelectorAll('.chat-quick').forEach((chip) => {
    chip.addEventListener('click', () => {
      const inp = document.getElementById('chat-input');
      inp.value = chip.dataset.prefix;
      inp.focus();
    });
  });

  const sendMsg = async () => {
    const inp = document.getElementById('chat-input');
    const text = inp.value.trim();
    if (!text) return;
    const thread_id = document.getElementById('chat-thread-input').value.trim() || 'daily-main';
    const addressed_to_agent = document.getElementById('chat-addressed-chk').checked;
    inp.value = '';

    try {
      const res = await api('/api/chat/send', {
        method: 'POST',
        body: { text, thread_id, addressed_to_agent },
      });
      renderChatHistory(res.history);
      renderRuntimePanel(res.runtime);
      await refreshOverview();
      await loadOralScriptsList();
    } catch (err) {
      toast(err.message);
    }
  };

  document.getElementById('chat-send-btn').addEventListener('click', sendMsg);
  document.getElementById('chat-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMsg();
    }
  });

  document.getElementById('nudge-unread-btn').addEventListener('click', async () => {
    const res = await api('/api/runtime/nudge', { method: 'POST', body: { mode: 'unread' } });
    if (res.ok) {
      renderChatHistory(res.history);
      toast('已推送今日未读收藏提醒');
    } else {
      toast(res.message);
    }
  });

  document.getElementById('nudge-principle-btn').addEventListener('click', async () => {
    const res = await api('/api/runtime/nudge', { method: 'POST', body: { mode: 'principle' } });
    if (res.ok) {
      renderChatHistory(res.history);
      toast('已推送个人原则提醒');
    } else {
      toast(res.message);
    }
  });
}

function renderChatHistory(history) {
  const stream = document.getElementById('chat-messages');
  if (!history || !history.length) return;
  stream.innerHTML = history
    .map((msg) => {
      if (msg.role === 'user') {
        return `
          <div class="chat-bubble user">
            <div class="chat-meta"><span>你 · Thread: ${escapeHtml(msg.thread_id)}</span></div>
            <div>${escapeHtml(msg.text)}</div>
          </div>`;
      }
      const jumpBtn = msg.artifact_path
        ? `<button type="button" class="wikilink-chip" data-open-artifact="${escapeHtml(msg.artifact_path)}">查看产物: ${escapeHtml(msg.artifact_path)}</button>`
        : '';
      return `
        <div class="chat-bubble agent">
          <div class="chat-meta">
            <span class="badge badge-info">${escapeHtml(msg.purpose || 'reply')}</span>
            <span>Thread: ${escapeHtml(msg.thread_id)}</span>
          </div>
          <div>${escapeHtml(msg.text)}</div>
          ${jumpBtn ? `<div style="margin-top:6px;">${jumpBtn}</div>` : ''}
        </div>`;
    })
    .join('');
  stream.scrollTop = stream.scrollHeight;

  stream.querySelectorAll('[data-open-artifact]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const path = btn.dataset.openArtifact;
      if (path.startsWith('writing/scripts/')) {
        const doc = await api(`/api/oral/script?path=${encodeURIComponent(path)}`);
        renderActiveScript({
          rel_path: doc.rel_path,
          topic: doc.meta.topic || doc.rel_path,
          outline_card: doc.outline_card,
          full_script: doc.full_script,
          teleprompter_script: doc.teleprompter_script,
          short_hook_script: doc.short_hook_script,
          referenced_wiki_paths: doc.meta.wiki_refs || [],
          audit: { estimated_seconds: doc.meta.estimated_seconds || 0, char_count: doc.meta.char_count || 0 },
          status: doc.meta.status || 'draft',
        });
        switchMainView('oral');
      } else {
        state.activeWikiPath = path;
        switchMainView('wiki');
      }
    });
  });
}

function renderRuntimePanel(runtime) {
  if (!runtime) return;
  document.getElementById('console-policy-badge').textContent = `主动策略: ${runtime.proactive_mode}`;
  const list = document.getElementById('tickets-list');
  if (!runtime.tickets || !runtime.tickets.length) {
    list.innerHTML = '<p class="muted-xs pad-sm">暂无活跃工单，在左侧发送「写口播：...」即可创建隔离工单。</p>';
    return;
  }
  list.innerHTML = runtime.tickets
    .map((t) => {
      const th = (t.threads && t.threads[0]) || 'daily-main';
      return `
        <div class="list-row" data-bind-thread="${escapeHtml(th)}">
          <div class="row-between">
            <strong>${escapeHtml(t.ticket_id)} · ${escapeHtml(t.kind)}</strong>
            <span class="badge ${t.stage === 'ended' ? 'badge-neutral' : 'badge-success'}">${escapeHtml(t.stage)}</span>
          </div>
          <span class="muted-xs">${escapeHtml(t.topic_or_title)}</span>
          <span class="muted-xs">订阅 Thread: <code>${escapeHtml(th)}</code>（点击绑定直通追问）</span>
        </div>`;
    })
    .join('');

  list.querySelectorAll('[data-bind-thread]').forEach((row) => {
    row.addEventListener('click', () => {
      document.getElementById('chat-thread-input').value = row.dataset.bindThread;
      document.getElementById('chat-input').focus();
      toast(`已切换到工单订阅通道 ${row.dataset.bindThread}，后续消息将直通该 Worker`);
    });
  });
}

// ─── View 3: LLM-Wiki & Vault Browser ────────────────────────────────────────

function initWikiView() {
  const doCapture = async () => {
    const kind = document.getElementById('wiki-capture-kind').value;
    const inp = document.getElementById('wiki-capture-input');
    const text = inp.value.trim();
    if (!text) return;
    const res = await api('/api/wiki/capture', { method: 'POST', body: { kind, text } });
    inp.value = '';
    toast(`已记入 ${res.rel_path}`);
    state.activeWikiPath = res.rel_path;
    await loadWikiTree();
    await loadWikiDoc(res.rel_path);
    await loadTodos();
    await refreshOverview();
  };

  document.getElementById('wiki-capture-btn').addEventListener('click', doCapture);
  document.getElementById('wiki-capture-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      doCapture();
    }
  });

  document.getElementById('refresh-wiki-btn').addEventListener('click', () => {
    loadThemeTags();
    loadWikiTree();
    loadTodos();
  });

  const searchInp = document.getElementById('wiki-search-input');
  if (searchInp) {
    searchInp.addEventListener('input', () => {
      state.wikiSearchQuery = searchInp.value.trim().toLowerCase();
      renderWikiTreeFromCache();
    });
  }

  document.getElementById('article-file-input').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    document.getElementById('article-content-input').value = await file.text();
    const titleEl = document.getElementById('article-title-input');
    if (!titleEl.value.trim()) titleEl.value = file.name.replace(/\.(md|txt)$/i, '');
  });

  document.getElementById('article-ingest-btn').addEventListener('click', async () => {
    const title = document.getElementById('article-title-input').value.trim();
    const url = document.getElementById('article-url-input').value.trim();
    const content = document.getElementById('article-content-input').value.trim();
    if (!content) {
      toast('请先粘贴或导入外部文章内容');
      return;
    }
    const btn = document.getElementById('article-ingest-btn');
    btn.disabled = true;
    btn.textContent = '正在执行四步提炼...';
    try {
      const res = await api('/api/wiki/ingest-article', {
        method: 'POST',
        body: { title, url, content },
      });
      document.getElementById('article-title-input').value = '';
      document.getElementById('article-url-input').value = '';
      document.getElementById('article-content-input').value = '';
      state.activeWikiPath = res.rel_path;
      await loadWikiTree();
      await loadWikiDoc(res.rel_path);
      await refreshOverview();
      toast('文章已完成四步深加工并建立双链');
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '执行四步深加工入库';
    }
  });

  document.getElementById('run-lint-btn').addEventListener('click', async () => {
    const report = await api('/api/wiki/lint', { method: 'POST', body: {} });
    const entries = Object.entries(report.domain_distribution || {}).sort((a, b) => b[1] - a[1]);
    const maxCnt = Math.max(1, ...entries.map((e) => e[1]));
    const barsHtml = entries
      .map(
        ([dom, cnt]) => `
        <div class="bar-row">
          <span><code>${escapeHtml(dom)}</code></span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((cnt / maxCnt) * 100)}%"></div></div>
          <span>${cnt} 篇</span>
        </div>`
      )
      .join('');
    const brokenHtml = report.broken_wikilinks.length
      ? report.broken_wikilinks
          .map((b) => `<div>断链：<code>${escapeHtml(b.source)}</code> -> <code>[[${escapeHtml(b.target)}]]</code></div>`)
          .join('')
      : '<div style="color:var(--success);">全部 [[wikilink]] 双链完好，无断链</div>';

    document.getElementById('lint-result-box').innerHTML =
      `<div>共扫描 <strong>${report.total_markdown_files}</strong> 篇文档 · 未读收藏 <strong>${report.unread_articles.length}</strong> 篇</div>` +
      `<div class="stack-xs" style="margin-top:8px;">${barsHtml}</div>` +
      `<div style="margin-top:8px;">${brokenHtml}</div>`;
    toast('Wiki 月度体检已完成');
  });
}

async function loadWikiTree() {
  const qs = state.activeWikiTag ? `?tag=${encodeURIComponent(state.activeWikiTag)}` : '';
  const data = await api(`/api/wiki/tree${qs}`);
  state.wikiTreeCache = data.groups || {};
  renderWikiTreeFromCache();
}

function renderWikiTreeFromCache() {
  const groups = state.wikiTreeCache || {};
  const container = document.getElementById('wiki-tree-container');
  const domainNames = {
    sources: '播客与参考素材',
    writing: '已写好的口播稿',
    ideas: '我的灵感（人工保护）',
    craft: '我的说话风格档案',
    reflections: '个人清醒原则',
    root: '个人画像与全局规则',
    memory: '双链总索引',
    skills: '助手技能说明书',
    logs: '检查记录',
  };
  const order = ['sources', 'writing', 'ideas', 'craft', 'reflections', 'root', 'memory', 'skills', 'logs'];
  const keys = Object.keys(groups).sort(
    (a, b) => (order.indexOf(a) === -1 ? 99 : order.indexOf(a)) - (order.indexOf(b) === -1 ? 99 : order.indexOf(b))
  );

  const q = state.wikiSearchQuery || '';
  let shownCount = 0;

  const html = keys
    .map((dom) => {
      const filtered = (groups[dom] || []).filter((doc) => {
        if (!q) return true;
        const hay = `${doc.title || ''} ${doc.name || ''} ${doc.source || ''} ${(doc.themes || []).join(' ')}`.toLowerCase();
        return hay.includes(q);
      });
      if (!filtered.length) return '';
      shownCount += filtered.length;
      const items = filtered
        .map((doc) => {
          const themeStr = (doc.themes || []).slice(0, 2).join(' · ');
          const badge = doc.status === 'unread'
            ? '<span class="badge badge-info">未读</span>'
            : doc.badge && dom !== 'sources'
            ? `<span class="badge badge-warning">${escapeHtml(doc.badge)}</span>`
            : '';
          return `
            <div class="tree-item ${doc.rel_path === state.activeWikiPath ? 'active' : ''}" data-doc-path="${escapeHtml(doc.rel_path)}">
              <div style="min-width:0;flex:1;">
                <span style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(doc.title || doc.name)}</span>
                ${themeStr ? `<span class="tree-item-sub">${escapeHtml(themeStr)}</span>` : ''}
              </div>
              ${badge}
            </div>`;
        })
        .join('');
      const domLabel = domainNames[dom] || dom;
      return `<div class="tree-group-title">${escapeHtml(domLabel)} (${filtered.length})</div>${items}`;
    })
    .filter(Boolean)
    .join('');

  container.innerHTML = html || '<p class="muted-xs pad-sm">没有找到匹配该标签或关键词的文稿。</p>';

  const summaryEl = document.getElementById('wiki-filter-summary');
  if (summaryEl) {
    if (state.activeWikiTag || q) {
      summaryEl.textContent = `当前筛选：${state.activeWikiTag || '全部'}${q ? ` · 搜索“${q}”` : ''}，共找到 ${shownCount} 篇文稿`;
    } else {
      summaryEl.textContent = `共 ${shownCount} 篇本地文稿 · 点击任意标签可只看该主题`;
    }
  }

  container.querySelectorAll('[data-doc-path]').forEach((el) => {
    el.addEventListener('click', () => {
      state.activeWikiPath = el.dataset.docPath;
      renderWikiTreeFromCache();
      loadWikiDoc(state.activeWikiPath);
    });
  });
}

async function loadWikiDoc(relPath) {
  try {
    const doc = await api(`/api/wiki/doc?path=${encodeURIComponent(relPath)}`);
    state.activeWikiPath = doc.rel_path;
    document.getElementById('wiki-doc-title').textContent = doc.title;
    document.getElementById('wiki-doc-path').textContent = `vault/${doc.rel_path}`;

    const actions = document.getElementById('wiki-doc-actions');
    actions.innerHTML = '';
    if (doc.protection === 'human_only') {
      actions.innerHTML += '<span class="badge badge-warning">人工原创保护（AI 不会乱改）</span>';
    } else if (doc.protection === 'immutable') {
      actions.innerHTML += '<span class="badge badge-neutral">原始素材只读</span>';
    }
    const docThemes = Array.isArray(doc.meta && doc.meta.themes) ? doc.meta.themes : [];
    if (docThemes.length) {
      const draftLikeBtn = document.createElement('button');
      draftLikeBtn.className = 'btn btn-primary btn-sm';
      draftLikeBtn.textContent = '按这篇主题去写类似口播';
      draftLikeBtn.addEventListener('click', () => {
        state.selectedOralTags = new Set(docThemes);
        document.getElementById('oral-topic-input').value = `受《${doc.title}》启发，结合我的真实经历聊聊这个话题`;
        switchMainView('oral');
        renderOralTagPicker();
        document.getElementById('oral-topic-input').focus();
        toast(`已带入主题标签：${docThemes.join('、')}`);
      });
      actions.appendChild(draftLikeBtn);
    }
    if (doc.meta && (doc.meta.status === 'unread' || doc.meta.status === 'read')) {
      const nextStatus = doc.meta.status === 'unread' ? 'read' : 'unread';
      const btn = document.createElement('button');
      btn.className = 'btn btn-secondary btn-sm';
      btn.textContent = doc.meta.status === 'unread' ? '标记为已读消化 (read)' : '重标为未读 (unread)';
      btn.addEventListener('click', async () => {
        await api('/api/wiki/article-status', {
          method: 'POST',
          body: { rel_path: doc.rel_path, status: nextStatus },
        });
        await loadWikiDoc(doc.rel_path);
        await loadWikiTree();
        await refreshOverview();
        toast(`已更新阅读状态为 ${nextStatus}`);
      });
      actions.appendChild(btn);
    }

    const metaEntries = Object.entries(doc.meta || {});
    document.getElementById('wiki-doc-meta').innerHTML = metaEntries
      .map(([k, v]) => `<span class="badge badge-neutral">${escapeHtml(k)}: ${escapeHtml(Array.isArray(v) ? v.join(', ') : v)}</span>`)
      .join('');

    const bodyEl = document.getElementById('wiki-doc-body');
    bodyEl.innerHTML = renderWikiMarkdown(doc.body);

    const backlinksHtml = (doc.backlinks || []).length
      ? doc.backlinks
          .map(
            (b) =>
              `<button type="button" class="wikilink-chip" data-wikilink="${escapeHtml(b.rel_path)}">${escapeHtml(b.title)} (${escapeHtml(b.rel_path)})</button>`
          )
          .join(' ')
      : '<span class="muted-xs">暂无其他笔记反向引用此节点</span>';

    document.getElementById('wiki-doc-links').innerHTML =
      `<div class="muted-xs"><strong>反向链接（Backlinks · 谁引用了它）：</strong> ${backlinksHtml}</div>`;

    document.querySelectorAll('#view-wiki [data-wikilink]').forEach((chip) => {
      chip.addEventListener('click', () => {
        loadWikiDoc(chip.dataset.wikilink);
      });
    });
  } catch (err) {
    toast(err.message);
  }
}

async function loadTodos() {
  const data = await api('/api/wiki/todos');
  const box = document.getElementById('wiki-todos-list');
  if (!data.items.length) {
    box.innerHTML = '<span class="muted-xs">暂无待办条目</span>';
    return;
  }
  box.innerHTML = data.items
    .map(
      (item) => `
      <label class="todo-item ${item.done ? 'done' : ''}">
        <input type="checkbox" data-todo-line="${item.line_index}" ${item.done ? 'checked' : ''} />
        <span>${escapeHtml(item.text)}</span>
      </label>`
    )
    .join('');

  box.querySelectorAll('[data-todo-line]').forEach((chk) => {
    chk.addEventListener('change', async () => {
      await api('/api/wiki/todo-toggle', {
        method: 'POST',
        body: { line_index: Number(chk.dataset.todoLine), done: chk.checked },
      });
      await loadTodos();
      await refreshOverview();
    });
  });
}

// ─── View 4: Settings ────────────────────────────────────────────────────────

async function loadSettingsForm() {
  const s = await api('/api/settings');
  document.getElementById('set-base-url').value = s.base_url;
  document.getElementById('set-api-key').value = '';
  document.getElementById('set-key-hint').textContent = s.has_key ? `（已保存密钥 ${s.masked_key}）` : '（当前未配置）';
  document.getElementById('set-router-model').value = s.router_model;
  document.getElementById('set-worker-model').value = s.worker_model;
  document.getElementById('set-proactive-mode').value = s.proactive_mode;
  document.getElementById('set-speaking-cpm').value = s.speaking_cpm;
}

function initSettingsView() {
  document.querySelectorAll('.provider-preset').forEach((chip) => {
    chip.addEventListener('click', () => {
      document.getElementById('set-base-url').value = chip.dataset.url;
      document.getElementById('set-router-model').value = chip.dataset.router;
      document.getElementById('set-worker-model').value = chip.dataset.worker;
    });
  });

  document.getElementById('save-settings-btn').addEventListener('click', async () => {
    const payload = {
      base_url: document.getElementById('set-base-url').value.trim(),
      api_key: document.getElementById('set-api-key').value.trim(),
      router_model: document.getElementById('set-router-model').value.trim(),
      worker_model: document.getElementById('set-worker-model').value.trim(),
      proactive_mode: document.getElementById('set-proactive-mode').value,
      speaking_cpm: parseInt(document.getElementById('set-speaking-cpm').value, 10) || 220,
    };
    await api('/api/settings', { method: 'PUT', body: payload });
    await loadSettingsForm();
    await refreshOverview();
    const fb = document.getElementById('settings-feedback');
    fb.classList.remove('hidden');
    fb.textContent = '配置已安全保存至本地 config/agent.local.json（不会随 Git 提交上传）。';
    toast('设置已保存');
  });

  document.getElementById('test-llm-btn').addEventListener('click', async () => {
    const btn = document.getElementById('test-llm-btn');
    btn.disabled = true;
    btn.textContent = '正在探测连接...';
    const fb = document.getElementById('settings-feedback');
    fb.classList.remove('hidden');
    try {
      const res = await api('/api/settings/test-llm', {
        method: 'POST',
        body: {
          base_url: document.getElementById('set-base-url').value.trim(),
          api_key: document.getElementById('set-api-key').value.trim(),
          worker_model: document.getElementById('set-worker-model').value.trim(),
        },
      });
      fb.innerHTML = res.ok
        ? `<strong style="color:var(--success);">连通成功！</strong> 模型 <code>${escapeHtml(res.model)}</code> 返回：${escapeHtml(res.reply)}`
        : `<strong style="color:var(--warning);">未接通在线模型：</strong> ${escapeHtml(res.message)}（你仍可直接使用本地启发式模式）`;
    } catch (err) {
      fb.textContent = err.message;
    } finally {
      btn.disabled = false;
      btn.textContent = '测试大模型连通性';
    }
  });
}

// ─── View 1.5: Daily Trends Radar ────────────────────────────────────────────

function initTrendsView() {
  const btn = document.getElementById('refresh-trends-btn');
  if (!btn) return;
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    btn.textContent = '正在抓取 13 个平台实时热榜...';
    try {
      const data = await api('/api/trends/refresh', { method: 'POST', body: { per_category: 10 } });
      state.trendsData = data;
      renderTrendsView();
      toast(`已抓取最新热榜（共 ${data.total_raw} 条）并归档至 ${data.saved_rel_path}`);
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '一键抓取今日最新热榜';
    }
  });
}

async function loadLatestTrends() {
  try {
    const data = await api('/api/trends/latest');
    state.trendsData = data;
    renderTrendsView();
  } catch (err) {
    toast(err.message);
  }
}

function renderTrendsView() {
  const data = state.trendsData;
  const metaLine = document.getElementById('trends-meta-line');
  const tabsEl = document.getElementById('trends-cat-tabs');
  const gridEl = document.getElementById('trends-grid');
  if (!tabsEl || !gridEl) return;

  if (!data || !data.categories || !data.categories.length) {
    tabsEl.innerHTML = '<span class="muted-xs">还没有抓取今天的热榜，点右上角「一键抓取今日最新热榜」马上获取（约 2~3 秒）。</span>';
    gridEl.innerHTML = '';
    return;
  }

  metaLine.textContent = `最近抓取：${data.fetched_at} ｜ 聚合去重 ${data.total_raw} 条实时热搜（微博/抖音/B站/知乎/牛客/V2EX/掘金/少数派/澎湃/60s）`;

  const catNames = ['全部', ...data.categories.map((c) => c.name)];
  tabsEl.innerHTML = catNames
    .map((name) => {
      const active = state.activeTrendCat === name ? 'active' : '';
      const found = data.categories.find((c) => c.name === name);
      const cnt = found ? `<span class="chip-count">${found.count}</span>` : '';
      return `<button type="button" class="chip ${active}" data-trend-cat="${escapeHtml(name)}">${escapeHtml(name)}${cnt}</button>`;
    })
    .join('');

  tabsEl.querySelectorAll('[data-trend-cat]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeTrendCat = btn.dataset.trendCat;
      renderTrendsView();
    });
  });

  const blocks =
    state.activeTrendCat === '全部'
      ? data.categories
      : data.categories.filter((c) => c.name === state.activeTrendCat);

  gridEl.innerHTML = blocks
    .map((cat) => {
      const rowsHtml = (cat.items || [])
        .map((it, idx) => {
          const titleTag = it.url
            ? `<a class="trend-row-title" href="${escapeHtml(it.url)}" target="_blank" rel="noopener noreferrer">${idx + 1}. ${escapeHtml(it.title)}</a>`
            : `<span class="trend-row-title">${idx + 1}. ${escapeHtml(it.title)}</span>`;
          return `
            <div class="trend-row">
              <div class="trend-row-main">
                ${titleTag}
                <div class="trend-row-meta">来源：<code>${escapeHtml(it.source_name)}</code></div>
              </div>
              <button type="button" class="btn btn-secondary btn-sm trend-draft-btn"
                data-trend-title="${escapeHtml(it.title)}"
                data-trend-source="${escapeHtml(it.source_name)}"
                data-trend-theme="${escapeHtml(cat.theme_tag || '')}">
                拿去写口播
              </button>
            </div>`;
        })
        .join('');
      return `
        <section class="card">
          <div class="card-header">
            <h2>${escapeHtml(cat.name)} · Top ${cat.count}</h2>
            <span class="badge badge-info">对应素材标签：${escapeHtml(cat.theme_tag || cat.name)}</span>
          </div>
          <div class="card-body trend-card-list">
            ${rowsHtml || '<span class="muted-xs">暂无条目</span>'}
          </div>
        </section>`;
    })
    .join('');

  gridEl.querySelectorAll('.trend-draft-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const title = btn.dataset.trendTitle;
      const source = btn.dataset.trendSource;
      const theme = btn.dataset.trendTheme;
      document.getElementById('oral-topic-input').value = `结合今天${source}热搜「${title}」，从我的真实经历聊聊这个话题`;
      if (theme) {
        state.selectedOralTags = new Set([theme]);
        renderOralTagPicker();
      }
      switchMainView('oral');
      document.getElementById('oral-topic-input').focus();
      toast('已带入热搜选题与对应主题标签，直接点生成或发在聊天里让我写');
    });
  });
}

// ─── Bootstrap ───────────────────────────────────────────────────────────────

window.addEventListener('DOMContentLoaded', async () => {
  initNavigation();
  initOralStudio();
  initTrendsView();
  initTeleprompter();
  initConsole();
  initWikiView();
  initSettingsView();

  await refreshOverview();
  await loadThemeTags();
  await loadOralScriptsList();
});
