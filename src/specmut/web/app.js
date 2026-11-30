(() => {
  const I18N = {
    ru: {
      brandSubtitle: "Генератор API-тестов и AST-мутатор",
      btnViewTests: "Код тестов",
      btnCopyReport: "Отчёт MD",
      configTitle: "Параметры запуска",
      configSubtitle: "Настройка целевого сервиса и мутаций",
      secTarget: "Целевой проект",
      lblPreset: "Готовый профиль",
      presetDemoFull: "Demo API (полный набор тестов)",
      presetDemoNaive: "Demo API (только Happy-Path)",
      presetDemoLive: "Demo API (своя LLM модель)",
      presetCustom: "Внешний REST API проект",
      lblSpec: "Спецификация OpenAPI",
      hintSpec: "URL или локальный путь к openapi.json",
      lblTargets: "Файлы для мутаций",
      hintTargets: "Python-файлы или папки через запятую",
      lblAppImport: "Точка входа ASGI",
      secValidation: "Генерация и критерии",
      lblGenerator: "Режим генератора",
      modeMockFull: "Встроенный шаблон (негативные и граничные)",
      modeMockNaive: "Встроенный шаблон (только 200 OK)",
      modeLiveLlm: "OpenAI-совместимый API / Ollama",
      lblGate: "Порог качества (%)",
      lblWorkers: "Потоки (Workers)",
      secAdvanced: "Дополнительные параметры",
      lblRoot: "Корень проекта",
      lblMaxMutants: "Лимит мутантов",
      lblRunCmd: "Команда запуска сервера",
      btnRun: "Запустить проверку",
      stageIdle: "ОЖИДАНИЕ",
      stageRunning: "ВЫПОЛНЕНИЕ",
      stageCompleted: "ЗАВЕРШЕНО",
      stageFailed: "ОШИБКА",
      stageIdleHint: "Укажите параметры слева и запустите проверку",
      kpiScore: "Mutation Score",
      gateWaiting: "Не запускалось",
      gateRunning: "Выполняется...",
      specNotLoaded: "Спецификация не загружена",
      kpiKilled: "Поймано мутантов",
      kpiSurvived: "Выжило мутантов",
      kpiSurvivedHint: "Пропущенные тестами поломки",
      kpiBugs: "Баги в исходнике",
      opTitle: "Эффективность по AST-операторам",
      opSubtitle: "Доля пойманных мутаций по типам проверок",
      opEmpty: "Запустите проверку для анализа операторов.",
      triageTitle: "Найденные баги до мутаций",
      triageSubtitle: "Ошибки в исходном коде целевого сервиса",
      triageEmpty: "Дефекты на исходном коде не обнаружены.",
      inspectorTitle: "Инспектор мутаций и diff",
      inspectorSubtitle: "Детальный просмотр изменений AST и пробелов в тестах",
      tabAll: "Все",
      tabSurvived: "Выжившие",
      tabKilled: "Пойманные",
      searchPlaceholder: "Поиск по файлу, оператору или строке...",
      feedEmpty: "Мутанты ещё не запускались. Нажмите «Запустить проверку» на левой панели.",
      modalTitle: "Сгенерированный набор pytest",
      btnCopyCode: "Скопировать код",
      btnRefineAll: "Закрыть все пробелы",
      btnRefineOne: "Дописать тест",
      toastCodeCopied: "Код тестов скопирован в буфер обмена",
      toastRefined: "Тесты дополнены — добавлено проверок:",
      toastMdCopied: "Markdown-отчёт скопирован в буфер обмена",
      toastJobFailed: "Ошибка выполнения пайплайна",
      errSpecRequired: "Укажите URL или путь к openapi.json",
      errTargetRequired: "Укажите хотя бы один файл или папку",
      maxMutantsPlaceholder: "Все",
      btnHistory: "История",
      lblBuildCmd: "Команда сборки (опционально)",
      btnRerunCompare: "Проверить прирост (A/B)",
      historyTitle: "История проверок (SQLite)",
      historySubtitle: "Выберите один запуск для просмотра или два для A/B сравнения",
      btnCompareTwo: "Сравнить (A/B)",
      btnLoadRun: "Открыть",
      abBadge: "A/B СРАВНЕНИЕ",
      abBefore: "До доработки",
      abAfter: "После доработки",
      abDelta: "Прирост Score",
      historyEmpty: "История проверок пока пуста.",
    },
    en: {
      brandSubtitle: "OpenAPI Test Generator & AST Mutator",
      btnViewTests: "Test Code",
      btnCopyReport: "MD Report",
      configTitle: "Run Configuration",
      configSubtitle: "Target service and mutation settings",
      secTarget: "Target Project",
      lblPreset: "Quick Preset",
      presetDemoFull: "Demo API (Full Adversarial Suite)",
      presetDemoNaive: "Demo API (Happy-Path Only)",
      presetDemoLive: "Demo API (Live LLM Model)",
      presetCustom: "External REST API Project",
      lblSpec: "OpenAPI Specification",
      hintSpec: "URL or local path to openapi.json",
      lblTargets: "Target Python Files",
      hintTargets: "Comma-separated files or directories",
      lblAppImport: "ASGI Entrypoint",
      secValidation: "Generation & Thresholds",
      lblGenerator: "Generator Engine",
      modeMockFull: "Built-in Suite (Negative & Boundary)",
      modeMockNaive: "Built-in Suite (200 OK Only)",
      modeLiveLlm: "OpenAI-Compatible API / Ollama",
      lblGate: "Quality Gate (%)",
      lblWorkers: "Workers",
      secAdvanced: "Advanced Options",
      lblRoot: "Project Root",
      lblMaxMutants: "Max Mutants",
      lblRunCmd: "Custom Server Command",
      btnRun: "Run Validation",
      stageIdle: "IDLE",
      stageRunning: "RUNNING",
      stageCompleted: "COMPLETED",
      stageFailed: "FAILED",
      stageIdleHint: "Configure parameters on the left and start validation",
      kpiScore: "Mutation Score",
      gateWaiting: "Not Started",
      gateRunning: "Running...",
      specNotLoaded: "No specification loaded",
      kpiKilled: "Mutants Killed",
      kpiSurvived: "Mutants Survived",
      kpiSurvivedHint: "Faults missed by test suite",
      kpiBugs: "Baseline Defects",
      opTitle: "AST Operator Efficiency",
      opSubtitle: "Kill ratio broken down by mutation class",
      opEmpty: "Run validation to inspect operator efficiency.",
      triageTitle: "Baseline Bug Triage",
      triageSubtitle: "Defects caught on unmodified source code",
      triageEmpty: "No baseline defects found in target code.",
      inspectorTitle: "Mutant Diff Inspector",
      inspectorSubtitle: "Inspect synthesized AST patches and coverage gaps",
      tabAll: "All",
      tabSurvived: "Survived",
      tabKilled: "Killed",
      searchPlaceholder: "Filter by file, operator, or line...",
      feedEmpty: "No mutants evaluated yet. Click Run Validation on the left panel.",
      modalTitle: "Generated Pytest Suite",
      btnCopyCode: "Copy Code",
      btnRefineAll: "Cover All Gaps",
      btnRefineOne: "Add Test",
      toastCodeCopied: "Generated pytest code copied to clipboard",
      toastRefined: "Suite updated — tests added:",
      toastMdCopied: "Markdown report copied to clipboard",
      toastJobFailed: "Pipeline execution failed",
      errSpecRequired: "OpenAPI spec URL or file path is required",
      errTargetRequired: "Provide at least one target file or folder",
      maxMutantsPlaceholder: "All",
      btnHistory: "History",
      lblBuildCmd: "Build Command (Optional)",
      btnRerunCompare: "Re-run & Compare (A/B)",
      historyTitle: "Run History (SQLite)",
      historySubtitle: "Load a previous run or pick two runs for A/B comparison",
      btnCompareTwo: "Compare (A/B)",
      btnLoadRun: "Load",
      abBadge: "A/B COMPARISON",
      abBefore: "Before Refinement",
      abAfter: "After Refinement",
      abDelta: "Score Delta",
      historyEmpty: "No saved runs in history yet.",
    },
  };

  const state = {
    lang: localStorage.getItem("specmut_lang") || "ru",
    theme: localStorage.getItem("specmut_theme") || "dark",
    preset: "demo_mock",
    engineMode: "mock_full",
    filter: "all",
    search: "",
    mutants: [],
    currentJob: null,
    activeStream: null,
    timerInterval: null,
    startedAt: 0,
  };

  const PRESETS = {
    demo_mock: {
      spec: "tests/fixtures/sample_openapi.json",
      targets: "demo_app/main.py, demo_app/service.py",
      app: "demo_app.main:app",
      root: ".",
      engine: "mock_full",
    },
    demo_naive: {
      spec: "tests/fixtures/sample_openapi.json",
      targets: "demo_app/main.py, demo_app/service.py",
      app: "demo_app.main:app",
      root: ".",
      engine: "mock_naive",
    },
    demo_live: {
      spec: "tests/fixtures/sample_openapi.json",
      targets: "demo_app/main.py, demo_app/service.py",
      app: "demo_app.main:app",
      root: ".",
      engine: "live_llm",
    },
    custom: {
      spec: "http://127.0.0.1:8000/openapi.json",
      targets: "app/routes.py, app/services.py",
      app: "app.main:app",
      root: ".",
      engine: "live_llm",
    },
  };

  const $ = (id) => document.getElementById(id);

  function t(key) {
    return (I18N[state.lang] && I18N[state.lang][key]) || I18N.ru[key] || key;
  }

  function applyTheme(theme, triggerEl = null) {
    state.theme = theme;
    localStorage.setItem("specmut_theme", theme);

    const commitTheme = () => {
      document.documentElement.setAttribute("data-theme", theme);
    };

    const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!triggerEl || !document.startViewTransition || prefersReduced) {
      document.documentElement.classList.add("theme-fallback");
      commitTheme();
      setTimeout(() => document.documentElement.classList.remove("theme-fallback"), 360);
      return;
    }

    const rect = triggerEl.getBoundingClientRect();
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y)
    );

    const transition = document.startViewTransition(commitTheme);
    transition.ready.then(() => {
      document.documentElement.animate(
        {
          clipPath: [
            `circle(0px at ${x}px ${y}px)`,
            `circle(${endRadius}px at ${x}px ${y}px)`,
          ],
        },
        {
          duration: 460,
          easing: "cubic-bezier(0.22, 1, 0.36, 1)",
          pseudoElement: "::view-transition-new(root)",
        }
      );
    });
  }

  function applyLanguage(lang) {
    state.lang = lang;
    document.documentElement.lang = lang;
    localStorage.setItem("specmut_lang", lang);

    const langSwitch = $("langSwitch");
    if (langSwitch) langSwitch.dataset.active = lang;

    document.querySelectorAll(".seg-btn[data-lang]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === lang);
    });

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.dataset.i18n;
      el.textContent = t(key);
    });

    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.dataset.i18nPlaceholder;
      el.setAttribute("placeholder", t(key));
    });

    $("maxMutants").setAttribute("placeholder", t("maxMutantsPlaceholder"));

    // Sync active dropdown labels
    ["preset", "engineMode"].forEach((key) => {
      const root = document.querySelector(`.custom-select[data-select="${key}"]`);
      const selectedOpt = root?.querySelector(".custom-select-option.selected");
      if (selectedOpt) {
        root.querySelector(".custom-select-value").textContent = selectedOpt.textContent;
      }
    });
  }

  function showToast(message) {
    const container = $("toastContainer");
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.innerHTML = `
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
        <polyline points="20 6 9 17 4 12" />
      </svg>
      <span>${escapeHtml(message)}</span>
    `;
    container.appendChild(toast);
    setTimeout(() => {
      toast.classList.add("hiding");
      setTimeout(() => toast.remove(), 250);
    }, 2800);
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function renderDiffHtml(diffText) {
    if (!diffText) return "";
    return diffText
      .split("\n")
      .map((line) => {
        let cls = "ctx";
        if (line.startsWith("+") && !line.startsWith("+++")) cls = "add";
        else if (line.startsWith("-") && !line.startsWith("---")) cls = "del";
        else if (line.startsWith("@@")) cls = "hunk";
        return `<span class="diff-line ${cls}">${escapeHtml(line)}</span>`;
      })
      .join("");
  }

  function setCustomSelectValue(selectKey, value) {
    const root = document.querySelector(`.custom-select[data-select="${selectKey}"]`);
    if (!root) return;
    const options = root.querySelectorAll(".custom-select-option");
    options.forEach((opt) => {
      const isMatch = opt.dataset.value === value;
      opt.classList.toggle("selected", isMatch);
      if (isMatch) {
        root.querySelector(".custom-select-value").textContent = opt.textContent;
      }
    });
    state[selectKey] = value;

    if (selectKey === "engineMode") {
      $("llmConfigDrawer").classList.toggle("open", value === "live_llm");
    }
  }

  function initCustomSelects() {
    document.querySelectorAll(".custom-select").forEach((selectEl) => {
      const key = selectEl.dataset.select;
      const trigger = selectEl.querySelector(".custom-select-trigger");

      trigger.addEventListener("click", (e) => {
        e.stopPropagation();
        const wasOpen = selectEl.classList.contains("open");
        document.querySelectorAll(".custom-select.open").forEach((el) => el.classList.remove("open"));
        if (!wasOpen) selectEl.classList.add("open");
      });

      selectEl.querySelectorAll(".custom-select-option").forEach((opt) => {
        opt.addEventListener("click", () => {
          const val = opt.dataset.value;
          setCustomSelectValue(key, val);
          selectEl.classList.remove("open");

          if (key === "preset" && PRESETS[val]) {
            const p = PRESETS[val];
            $("specSource").value = p.spec;
            $("targetPaths").value = p.targets;
            $("appImport").value = p.app;
            $("projectRoot").value = p.root;
            setCustomSelectValue("engineMode", p.engine);
          }
        });
      });
    });

    document.addEventListener("click", () => {
      document.querySelectorAll(".custom-select.open").forEach((el) => el.classList.remove("open"));
    });
  }

  function initCustomSteppers() {
    document.querySelectorAll("[data-stepper]").forEach((wrapper) => {
      const input = wrapper.querySelector(".stepper-input");
      const decBtn = wrapper.querySelector('.stepper-btn[data-action="dec"]');
      const incBtn = wrapper.querySelector('.stepper-btn[data-action="inc"]');
      const min = Number(wrapper.dataset.min ?? 0);
      const max = Number(wrapper.dataset.max ?? 100);
      const step = Number(wrapper.dataset.step ?? 1);
      const allowEmpty = wrapper.dataset.allowEmpty === "true";

      const clamp = (raw) => {
        const cleaned = String(raw).replace(/[^\d]/g, "");
        if (!cleaned && allowEmpty) return "";
        const num = cleaned ? Number(cleaned) : min;
        return String(Math.max(min, Math.min(max, num)));
      };

      const syncButtons = () => {
        const raw = input.value.trim();
        const isEmpty = raw === "";
        const num = isEmpty ? null : Number(raw);
        decBtn.disabled = !isEmpty && num <= min;
        incBtn.disabled = !isEmpty && num >= max;
      };

      const changeBy = (delta) => {
        let next;
        if (input.value.trim() === "") {
          next = delta > 0 ? min : max;
        } else {
          next = Number(input.value) + delta;
        }
        input.value = String(Math.max(min, Math.min(max, next)));
        syncButtons();
        input.classList.remove("bump");
        void input.offsetWidth;
        input.classList.add("bump");
        setTimeout(() => input.classList.remove("bump"), 180);
      };

      let holdTimeout = null;
      let holdInterval = null;

      const stopHold = () => {
        clearTimeout(holdTimeout);
        clearInterval(holdInterval);
        holdTimeout = null;
        holdInterval = null;
      };

      const startHold = (delta) => {
        changeBy(delta);
        holdTimeout = setTimeout(() => {
          holdInterval = setInterval(() => changeBy(delta), 60);
        }, 380);
      };

      [decBtn, incBtn].forEach((btn) => {
        const delta = btn.dataset.action === "inc" ? step : -step;
        btn.addEventListener("pointerdown", (e) => {
          if (btn.disabled) return;
          e.preventDefault();
          startHold(delta);
          const onRelease = () => {
            stopHold();
            window.removeEventListener("pointerup", onRelease);
            window.removeEventListener("pointercancel", onRelease);
          };
          window.addEventListener("pointerup", onRelease);
          window.addEventListener("pointercancel", onRelease);
        });
      });

      input.addEventListener("input", () => {
        input.value = input.value.replace(/[^\d]/g, "");
        syncButtons();
      });

      input.addEventListener("blur", () => {
        input.value = clamp(input.value);
        syncButtons();
      });

      input.addEventListener("keydown", (e) => {
        if (e.key === "ArrowUp") {
          e.preventDefault();
          changeBy(step);
        } else if (e.key === "ArrowDown") {
          e.preventDefault();
          changeBy(-step);
        }
      });

      syncButtons();
    });
  }

  function updateScoreRing(score, passed) {
    const circumference = 207.35;
    const clamped = Math.max(0, Math.min(100, Number(score) || 0));
    const offset = circumference - (clamped / 100) * circumference;
    const circle = $("scoreRingCircle");
    circle.style.strokeDashoffset = String(offset);

    if (score === null || score === undefined) {
      $("scoreRingText").textContent = "0%";
      circle.style.stroke = "var(--accent)";
      return;
    }

    $("scoreRingText").textContent = `${Math.round(clamped)}%`;
    circle.style.stroke = passed ? "var(--emerald)" : "var(--rose)";
  }

  function renderOperatorBreakdown(breakdown) {
    const list = $("operatorList");
    if (!breakdown || breakdown.length === 0) {
      list.innerHTML = `<div class="empty-state compact">${escapeHtml(t("opEmpty"))}</div>`;
      return;
    }

    list.innerHTML = breakdown
      .map((op) => {
        const color = op.score >= 80 ? "var(--emerald)" : op.score >= 50 ? "var(--amber)" : "var(--rose)";
        return `
          <div class="op-row">
            <div class="op-row-head">
              <span class="op-name mono">${escapeHtml(op.operator)}</span>
              <span class="op-stats mono">${op.killed}/${op.total} (${op.score.toFixed(1)}%)</span>
            </div>
            <div class="op-bar-bg">
              <div class="op-bar-fill" style="width: ${op.score}%; background: ${color}"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderBaselineTriage(failures) {
    const list = $("triageList");
    if (!failures || failures.length === 0) {
      list.innerHTML = `<div class="empty-state compact">${escapeHtml(t("triageEmpty"))}</div>`;
      return;
    }

    list.innerHTML = failures
      .map(
        (bug) => `
        <div class="triage-item">
          <div class="triage-head mono">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
            <span>${escapeHtml(bug.test_name)}</span>
          </div>
          <div class="triage-msg">${escapeHtml(bug.message)}</div>
        </div>
      `
      )
      .join("");
  }

  function renderMutantFeed() {
    const feed = $("mutantFeed");
    const query = state.search.trim().toLowerCase();

    const filtered = state.mutants.filter((m) => {
      if (state.filter === "survived" && m.status !== "survived") return false;
      if (state.filter === "killed" && m.status !== "killed" && m.status !== "timeout") return false;
      if (query) {
        const haystack = `${m.mutant_id} ${m.relative_file}:${m.lineno} ${m.operator} ${m.description}`.toLowerCase();
        if (!haystack.includes(query)) return false;
      }
      return true;
    });

    const survivedCount = state.mutants.filter((m) => m.status === "survived").length;
    const killedCount = state.mutants.filter((m) => m.status === "killed" || m.status === "timeout").length;
    $("countAll").textContent = String(state.mutants.length);
    $("countSurvived").textContent = String(survivedCount);
    $("countKilled").textContent = String(killedCount);

    if (state.mutants.length === 0) {
      feed.innerHTML = `
        <div class="empty-state">
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
            <polyline points="16 18 22 12 16 6" />
            <polyline points="8 6 2 12 8 18" />
          </svg>
          <p>${escapeHtml(t("feedEmpty"))}</p>
        </div>
      `;
      return;
    }

    if (filtered.length === 0) {
      feed.innerHTML = `<div class="empty-state compact">${escapeHtml(t("searchPlaceholder"))}</div>`;
      return;
    }

    feed.innerHTML = filtered
      .map(
        (m, idx) => `
        <article class="mutant-card ${escapeHtml(m.status)}" style="--stagger: ${Math.min(idx, 12)}">
          <div class="mutant-card-head">
            <div class="mutant-meta">
              <span class="mutant-id mono">${escapeHtml(m.mutant_id)}</span>
              <span class="status-pill ${escapeHtml(m.status)}">${escapeHtml(m.status)}</span>
              <span class="op-tag mono">${escapeHtml(m.operator)}</span>
              <span class="mutant-loc mono">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                  <polyline points="14 2 14 8 20 8" />
                </svg>
                ${escapeHtml(m.relative_file)}:${m.lineno}
              </span>
            </div>
            <div class="mutant-meta">
              ${
                m.status === "survived" && state.currentJob
                  ? `<button type="button" class="btn btn-secondary btn-compact" data-refine-id="${escapeHtml(m.mutant_id)}">
                      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
                        <line x1="12" y1="5" x2="12" y2="19" />
                        <line x1="5" y1="12" x2="19" y2="12" />
                      </svg>
                      <span>${escapeHtml(t("btnRefineOne"))}</span>
                    </button>`
                  : ""
              }
              <span class="mutant-loc mono">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <circle cx="12" cy="12" r="10" />
                  <polyline points="12 6 12 12 16 14" />
                </svg>
                ${m.duration_sec.toFixed(2)}s
              </span>
            </div>
          </div>
          <div class="mutant-desc">${escapeHtml(m.description)}</div>
          <pre class="diff-block mono">${renderDiffHtml(m.diff)}</pre>
        </article>
      `
      )
      .join("");
  }

  function updateLiveMetrics(completed, total) {
    const killed = state.mutants.filter((m) => m.status === "killed" || m.status === "timeout").length;
    const survived = state.mutants.filter((m) => m.status === "survived").length;
    const timeouts = state.mutants.filter((m) => m.status === "timeout").length;

    $("killedValue").textContent = String(killed);
    $("survivedValue").textContent = String(survived);
    $("timeoutHint").textContent =
      state.lang === "ru"
        ? `Включая ${timeouts} таймаутов`
        : `Includes ${timeouts} timeout${timeouts === 1 ? "" : "s"}`;
    $("progressCounter").textContent = `${completed} / ${total}`;

    const pct = total > 0 ? Math.min(100, (completed / total) * 100) : 0;
    $("progressFill").style.width = `${pct}%`;

    if (completed > 0) {
      const liveScore = (killed / completed) * 100;
      const gate = Number($("minScore").value) || 80;
      updateScoreRing(liveScore, liveScore >= gate);
    }
  }

  function applyCompletedJob(job) {
    state.currentJob = job;
    clearInterval(state.timerInterval);
    $("runBtn").disabled = false;

    if (job.status === "failed") {
      $("stageBadge").className = "stage-badge failed";
      $("stageBadge").textContent = t("stageFailed");
      $("stageText").textContent = job.error || t("toastJobFailed");
      showToast(t("toastJobFailed"));
      return;
    }

    const report = job.report;
    if (!report) return;

    const s = report.summary;
    state.mutants = s.results || [];
    updateLiveMetrics(s.total_mutants, s.total_mutants);
    updateScoreRing(s.mutation_score, report.passed_threshold);

    const gateBadge = $("gateBadge");
    gateBadge.className = `gate-badge ${report.passed_threshold ? "pass" : "fail"}`;
    gateBadge.textContent = report.passed_threshold
      ? `PASS (>= ${report.min_score_threshold}%)`
      : `FAIL (< ${report.min_score_threshold}%)`;

    $("specMetaHint").textContent = `${report.spec_title} (${report.model_used})`;
    $("baselineBugsValue").textContent = String((s.baseline_failures || []).length);
    $("testsCountHint").textContent =
      state.lang === "ru"
        ? `${report.generated_tests_count} тестов сгенерировано`
        : `${report.generated_tests_count} test functions generated`;

    $("stageBadge").className = "stage-badge completed";
    $("stageBadge").textContent = t("stageCompleted");
    $("stageText").textContent =
      state.lang === "ru"
        ? `Проверено мутантов: ${s.total_mutants} | Итоговый балл: ${s.mutation_score.toFixed(2)}%`
        : `Evaluated ${s.total_mutants} AST mutants | Score: ${s.mutation_score.toFixed(2)}%`;

    renderOperatorBreakdown(report.operator_breakdown);
    renderBaselineTriage(s.baseline_failures);
    renderMutantFeed();

    $("viewTestsBtn").disabled = !job.generated_code;
    $("copyMarkdownBtn").disabled = !job.markdown_report;
    const hasSurvived = (s.results || []).some((m) => m.status === "survived");
    $("refineAllBtn").hidden = !hasSurvived;
    $("rerunCompareBtn").hidden = true;
    if (job.parent_job_id && job.status === "completed") {
      fetchAndRenderAB(job.parent_job_id, job.job_id);
    }
  }

  function validateForm() {
    let valid = true;
    const specEl = $("specSource");
    const targetEl = $("targetPaths");

    if (!specEl.value.trim()) {
      specEl.classList.add("invalid");
      $("specSourceError").textContent = t("errSpecRequired");
      valid = false;
    } else {
      specEl.classList.remove("invalid");
      $("specSourceError").textContent = "";
    }

    if (!targetEl.value.trim()) {
      targetEl.classList.add("invalid");
      $("targetPathsError").textContent = t("errTargetRequired");
      valid = false;
    } else {
      targetEl.classList.remove("invalid");
      $("targetPathsError").textContent = "";
    }

    return valid;
  }

  async function startPipeline(e) {
    e.preventDefault();
    if (!validateForm()) return;

    if (state.activeStream) {
      state.activeStream.close();
      state.activeStream = null;
    }

    state.mutants = [];
    state.currentJob = null;
    renderMutantFeed();
    renderOperatorBreakdown([]);
    renderBaselineTriage([]);
    updateScoreRing(null, false);

    $("runBtn").disabled = true;
    $("viewTestsBtn").disabled = true;
    $("copyMarkdownBtn").disabled = true;
    $("gateBadge").className = "gate-badge neutral";
    $("gateBadge").textContent = t("gateRunning");
    $("stageBadge").className = "stage-badge running";
    $("stageBadge").textContent = t("stageRunning");
    $("stageText").textContent =
      state.lang === "ru"
        ? "Чтение OpenAPI и генерация тестов..."
        : "Parsing OpenAPI & generating test suite...";
    $("progressFill").style.width = "5%";

    state.startedAt = performance.now();
    clearInterval(state.timerInterval);
    state.timerInterval = setInterval(() => {
      const sec = (performance.now() - state.startedAt) / 1000;
      $("elapsedTimer").textContent = `${sec.toFixed(1)}s`;
    }, 100);

    const targets = $("targetPaths")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const maxMutRaw = $("maxMutants").value.trim();
    const isLiveLlm = state.engineMode === "live_llm";

    const payload = {
      spec_source: $("specSource").value.trim(),
      target_paths: targets,
      app_import: $("appImport").value.trim() || "demo_app.main:app",
      project_root: $("projectRoot").value.trim() || ".",
      run_cmd: $("runCmd").value.trim() || null,
      min_score: Number($("minScore").value) || 80,
      workers: Number($("workersCount").value) || 4,
      mock_llm: !isLiveLlm,
      mock_mode: state.engineMode === "mock_naive" ? "naive" : "full",
      max_mutants: maxMutRaw ? Number(maxMutRaw) : null,
      llm_base_url: isLiveLlm && $("llmBaseUrl").value.trim() ? $("llmBaseUrl").value.trim() : null,
      llm_model: isLiveLlm && $("llmModel").value.trim() ? $("llmModel").value.trim() : null,
      llm_api_key: isLiveLlm && $("llmApiKey").value.trim() ? $("llmApiKey").value.trim() : null,
      sync: false,
      run_cmd: $("runCmd").value.trim() || null,
      build_cmd: $("buildCmd").value.trim() || null,
    };

    try {
      const resp = await fetch("/jobs/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const job = await resp.json();
      subscribeToJobStream(job.job_id);
    } catch (err) {
      clearInterval(state.timerInterval);
      $("runBtn").disabled = false;
      $("stageBadge").className = "stage-badge failed";
      $("stageBadge").textContent = t("stageFailed");
      $("stageText").textContent = err.message;
    }
  }

  function subscribeToJobStream(jobId) {
    const es = new EventSource(`/jobs/${jobId}/stream`);
    state.activeStream = es;

    es.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "status") {
        $("stageText").textContent = msg.stage || "";
        updateLiveMetrics(msg.completed || 0, msg.total || 0);
      } else if (msg.type === "mutant") {
        $("stageText").textContent = msg.stage || "";
        state.mutants.push(msg.mutant);
        updateLiveMetrics(msg.completed, msg.total);
        renderMutantFeed();
      } else if (msg.type === "done") {
        es.close();
        state.activeStream = null;
        applyCompletedJob(msg.job);
      }
    };

    es.onerror = () => {
      es.close();
      state.activeStream = null;
    };
  }

  function initInteractions() {
    applyTheme(state.theme);
    initCustomSelects();
    initCustomSteppers();
    applyLanguage(state.lang);

    $("themeToggleBtn").addEventListener("click", (e) => {
      applyTheme(state.theme === "dark" ? "light" : "dark", e.currentTarget);
    });

    document.querySelectorAll(".seg-btn[data-lang]").forEach((btn) => {
      btn.addEventListener("click", () => applyLanguage(btn.dataset.lang));
    });

    $("advancedToggleBtn").addEventListener("click", () => {
      const acc = $("advancedAccordion");
      const isOpen = acc.classList.toggle("open");
      $("advancedToggleBtn").setAttribute("aria-expanded", String(isOpen));
    });

    $("pipelineForm").addEventListener("submit", startPipeline);

    document.querySelectorAll(".filter-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll(".filter-tab").forEach((tEl) => tEl.classList.remove("active"));
        tab.classList.add("active");
        state.filter = tab.dataset.filter;
        renderMutantFeed();
      });
    });

    $("mutantSearch").addEventListener("input", (e) => {
      state.search = e.target.value;
      renderMutantFeed();
    });

    $("viewTestsBtn").addEventListener("click", () => {
      if (!state.currentJob || !state.currentJob.generated_code) return;
      $("generatedCodeBlock").textContent = state.currentJob.generated_code;
      $("modalSubtitle").textContent = `${state.currentJob.job_id}.py`;
      $("testsModal").classList.add("open");
    });

    $("closeModalBtn").addEventListener("click", () => {
      $("testsModal").classList.remove("open");
    });

    $("testsModal").addEventListener("click", (e) => {
      if (e.target === $("testsModal")) $("testsModal").classList.remove("open");
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && $("testsModal").classList.contains("open")) {
        $("testsModal").classList.remove("open");
      }
    });

    $("copyCodeBtn").addEventListener("click", async () => {
      if (!state.currentJob?.generated_code) return;
      await navigator.clipboard.writeText(state.currentJob.generated_code);
      showToast(t("toastCodeCopied"));
    });

    $("copyMarkdownBtn").addEventListener("click", async () => {
      if (!state.currentJob?.markdown_report) return;
      await navigator.clipboard.writeText(state.currentJob.markdown_report);
      showToast(t("toastMdCopied"));
    });

    async function requestRefinement(mutantIds, triggerBtn) {
      if (!state.currentJob) return;
      if (triggerBtn) triggerBtn.disabled = true;
      const isLiveLlm = state.engineMode === "live_llm";

      try {
        const resp = await fetch(`/jobs/${state.currentJob.job_id}/refine`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mutant_ids: mutantIds,
            mock_llm: !isLiveLlm,
            llm_base_url: isLiveLlm && $("llmBaseUrl").value.trim() ? $("llmBaseUrl").value.trim() : null,
            llm_model: isLiveLlm && $("llmModel").value.trim() ? $("llmModel").value.trim() : null,
            llm_api_key: isLiveLlm && $("llmApiKey").value.trim() ? $("llmApiKey").value.trim() : null,
          }),
        });
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status}`);
        }
        const data = await resp.json();
        state.currentJob.generated_code = data.generated_code;
        $("testsCountHint").textContent =
          state.lang === "ru"
            ? `${data.total_tests_count} тестов сгенерировано`
            : `${data.total_tests_count} test functions generated`;
        showToast(`${t("toastRefined")} ${data.added_tests_count}`);

        $("generatedCodeBlock").textContent = data.generated_code;
        $("modalSubtitle").textContent = `${state.currentJob.job_id}.py`;
        $("testsModal").classList.add("open");
        $("rerunCompareBtn").hidden = false;
      } catch (err) {
        showToast(`${t("toastJobFailed")}: ${err.message}`);
      } finally {
        if (triggerBtn) triggerBtn.disabled = false;
      }
    }

    $("refineAllBtn").addEventListener("click", (e) => {
      requestRefinement(null, e.currentTarget);
    });

    $("mutantFeed").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-refine-id]");
      if (!btn) return;
      requestRefinement([btn.dataset.refineId], btn);
    });
  }

  initInteractions();

  async function fetchAndRenderAB(baseId, targetId) {
    try {
      const resp = await fetch(`/jobs/compare/${baseId}/${targetId}`);
      if (!resp.ok) return;
      const ab = await resp.json();
      $("abJobPair").textContent = `${ab.base_job_id} -> ${ab.target_job_id}`;
      $("abBeforeScore").textContent = `${ab.before_score.toFixed(2)}%`;
      $("abAfterScore").textContent = `${ab.after_score.toFixed(2)}%`;
      $("abBeforeTests").textContent =
        state.lang === "ru" ? `${ab.before_tests} тестов` : `${ab.before_tests} tests`;
      $("abAfterTests").textContent =
        state.lang === "ru" ? `${ab.after_tests} тестов` : `${ab.after_tests} tests`;

      const sign = ab.delta_score > 0 ? "+" : "";
      const pill = $("abDeltaPill");
      pill.textContent = `${sign}${ab.delta_score.toFixed(2)}%`;
      pill.classList.toggle("negative", ab.delta_score < 0);

      $("abKilledSummary").textContent =
        state.lang === "ru"
          ? `Добито мутантов: ${ab.newly_killed_ids.length}`
          : `Newly killed: ${ab.newly_killed_ids.length}`;

      const chips = $("abNewlyKilledList");
      chips.innerHTML = ab.newly_killed_ids
        .map((id) => `<span class="ab-chip">+ ${escapeHtml(id)}</span>`)
        .join("");

      $("abComparisonCard").hidden = false;
    } catch {
      // Ignore comparison fetch error
    }
  }

  $("closeAbBtn").addEventListener("click", () => {
    $("abComparisonCard").hidden = true;
  });

  $("rerunCompareBtn").addEventListener("click", async () => {
    if (!state.currentJob) return;
    const parentId = state.currentJob.job_id;
    $("testsModal").classList.remove("open");
    $("rerunCompareBtn").hidden = true;

    state.mutants = [];
    renderMutantFeed();
    $("runBtn").disabled = true;
    $("stageBadge").className = "stage-badge running";
    $("stageBadge").textContent = t("stageRunning");
    $("stageText").textContent =
      state.lang === "ru"
        ? "Повторный прогон мутантов на обновлённых тестах..."
        : "Re-running mutants against refined test suite...";

    state.startedAt = performance.now();
    clearInterval(state.timerInterval);
    state.timerInterval = setInterval(() => {
      const sec = (performance.now() - state.startedAt) / 1000;
      $("elapsedTimer").textContent = `${sec.toFixed(1)}s`;
    }, 100);

    try {
      const resp = await fetch(`/jobs/${parentId}/rerun`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sync: false }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const newJob = await resp.json();
      subscribeToJobStream(newJob.job_id);
    } catch (err) {
      clearInterval(state.timerInterval);
      $("runBtn").disabled = false;
      showToast(`${t("toastJobFailed")}: ${err.message}`);
    }
  });

  const selectedHistoryIds = new Set();

  async function openHistoryModal() {
    selectedHistoryIds.clear();
    $("compareSelectedBtn").disabled = true;
    $("historyModal").classList.add("open");
    const list = $("historyList");

    try {
      const resp = await fetch("/jobs");
      const items = await resp.json();
      if (!items.length) {
        list.innerHTML = `<div class="empty-state compact">${escapeHtml(t("historyEmpty"))}</div>`;
        return;
      }
      list.innerHTML = items
        .map(
          (item) => `
          <div class="history-row">
            <div class="history-left">
              <input type="checkbox" class="history-check" data-hist-check="${escapeHtml(item.job_id)}" />
              <div class="history-info">
                <div class="history-top">
                  <span class="mutant-id mono">${escapeHtml(item.job_id)}</span>
                  <span class="status-pill ${item.passed_threshold ? "killed" : "survived"}">
                    ${item.mutation_score.toFixed(1)}%
                  </span>
                  <span class="op-tag mono">${escapeHtml(item.model_used)}</span>
                  ${item.parent_job_id ? `<span class="op-tag mono">from ${escapeHtml(item.parent_job_id)}</span>` : ""}
                </div>
                <span class="kpi-hint">${escapeHtml(item.spec_title)} • ${escapeHtml(item.created_at.slice(0, 19).replace("T", " "))}</span>
              </div>
            </div>
            <div class="history-right">
              <button type="button" class="btn btn-secondary btn-compact" data-load-job="${escapeHtml(item.job_id)}">
                ${escapeHtml(t("btnLoadRun"))}
              </button>
            </div>
          </div>
        `
        )
        .join("");
    } catch {
      list.innerHTML = `<div class="empty-state compact">${escapeHtml(t("historyEmpty"))}</div>`;
    }
  }

  $("historyBtn").addEventListener("click", openHistoryModal);
  $("closeHistoryBtn").addEventListener("click", () => $("historyModal").classList.remove("open"));
  $("historyModal").addEventListener("click", (e) => {
    if (e.target === $("historyModal")) $("historyModal").classList.remove("open");
  });

  $("historyList").addEventListener("change", (e) => {
    const cb = e.target.closest("[data-hist-check]");
    if (!cb) return;
    const id = cb.dataset.histCheck;
    if (cb.checked) selectedHistoryIds.add(id);
    else selectedHistoryIds.delete(id);
    $("compareSelectedBtn").disabled = selectedHistoryIds.size !== 2;
  });

  $("historyList").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-load-job]");
    if (!btn) return;
    const resp = await fetch(`/jobs/${btn.dataset.loadJob}`);
    if (!resp.ok) return;
    const job = await resp.json();
    $("historyModal").classList.remove("open");
    $("abComparisonCard").hidden = true;
    applyCompletedJob(job);
  });

  $("compareSelectedBtn").addEventListener("click", async () => {
    if (selectedHistoryIds.size !== 2) return;
    const [firstId, secondId] = Array.from(selectedHistoryIds);
    $("historyModal").classList.remove("open");
    await fetchAndRenderAB(secondId, firstId);
  });
})();