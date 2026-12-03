/* myDuit Shared Frontend Logic (Vanilla JS, no inline script execution needed) */

(function () {
    "use strict";

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function getLocalTodayStr() {
        const now = new Date();
        const y = now.getFullYear();
        const m = String(now.getMonth() + 1).padStart(2, "0");
        const d = String(now.getDate()).padStart(2, "0");
        return `${y}-${m}-${d}`;
    }

    function formatRupiah(amount) {
        const num = Number(amount) || 0;
        const hasFraction = Math.abs(num % 1) > 0.001;
        return (
            "Rp" +
            new Intl.NumberFormat("id-ID", {
                minimumFractionDigits: hasFraction ? 2 : 0,
                maximumFractionDigits: hasFraction ? 2 : 0,
            }).format(num)
        );
    }

    function readJsonScript(id, fallback) {
        const el = document.getElementById(id);
        if (!el) return fallback;
        try {
            return JSON.parse(el.textContent);
        } catch (err) {
            console.error("Failed parsing JSON script:", id, err);
            return fallback;
        }
    }

    const allTransactions = readJsonScript("transactionData", []);

    // --- MODALS ---

    function openModal(modalId) {
        const modal = document.getElementById(modalId);
        if (modal) modal.classList.add("open");
    }

    function closeModal(modalId) {
        const modal = document.getElementById(modalId);
        if (modal) modal.classList.remove("open");
    }

    document.addEventListener("click", (e) => {
        const openBtn = e.target.closest("[data-open-modal]");
        if (openBtn) {
            openModal(openBtn.getAttribute("data-open-modal"));
            return;
        }

        const closeBtn = e.target.closest("[data-close-modal]");
        if (closeBtn) {
            closeModal(closeBtn.getAttribute("data-close-modal"));
            return;
        }

        if (e.target.classList.contains("modal") && e.target.classList.contains("open")) {
            e.target.classList.remove("open");
        }
    });

    // --- CUSTOM DROPDOWNS ---

    function selectDropdownValue(selectEl, value) {
        if (!selectEl) return;
        const targetInputId = selectEl.getAttribute("data-dropdown-target");
        const typeTargetId = selectEl.getAttribute("data-dropdown-type-target");
        const triggerContent = selectEl.querySelector(".trigger-content");
        const options = selectEl.querySelectorAll(".custom-option");

        let matched = null;
        options.forEach((opt) => {
            if (String(opt.dataset.value) === String(value)) {
                matched = opt;
            }
        });

        if (matched && triggerContent) {
            triggerContent.innerHTML = "";
            Array.from(matched.childNodes).forEach((node) => {
                triggerContent.appendChild(node.cloneNode(true));
            });
            if (targetInputId) {
                const input = document.getElementById(targetInputId);
                if (input) input.value = matched.dataset.value || "";
            }
            if (typeTargetId && matched.dataset.type) {
                const typeInput = document.getElementById(typeTargetId);
                if (typeInput) typeInput.value = matched.dataset.type;
            }
        }
    }

    function initCustomDropdowns() {
        document.querySelectorAll(".custom-select").forEach((selectEl) => {
            const trigger = selectEl.querySelector(".custom-select__trigger");
            if (!trigger) return;

            trigger.addEventListener("click", (e) => {
                e.stopPropagation();
                document.querySelectorAll(".custom-select.open").forEach((other) => {
                    if (other !== selectEl) other.classList.remove("open");
                });
                selectEl.classList.toggle("open");
            });

            selectEl.querySelectorAll(".custom-option").forEach((opt) => {
                opt.addEventListener("click", () => {
                    selectEl.classList.remove("open");
                    if (!opt.dataset.value) return;
                    selectDropdownValue(selectEl, opt.dataset.value);
                });
            });
        });

        document.addEventListener("click", (e) => {
            if (!e.target.closest(".custom-select")) {
                document.querySelectorAll(".custom-select.open").forEach((s) => s.classList.remove("open"));
            }
        });
    }

    // --- TRANSACTION MODAL (ADD, EDIT, QUICK CATEGORY) ---

    function setTransType(type) {
        const typeInput = document.getElementById("transTypeInput");
        if (typeInput) typeInput.value = type;

        document.querySelectorAll("#transactionModal [data-trans-type]").forEach((btn) => {
            btn.classList.remove("active", "expense", "income");
            if (btn.getAttribute("data-trans-type") === type) {
                btn.classList.add("active", type === "Expense" ? "expense" : "income");
            }
        });

        document.querySelectorAll("#categoryGridList .cat-item").forEach((item) => {
            if (item.id === "openCreateCategoryBtn") {
                item.style.display = "flex";
                return;
            }
            const matches = item.classList.contains(`cat-type-${type}`);
            item.style.display = matches ? "flex" : "none";
            if (!matches) {
                const radio = item.querySelector("input[type='radio']");
                if (radio) radio.checked = false;
            }
        });
    }

    function showTransactionView() {
        const vTrans = document.getElementById("viewTransactionForm");
        const vCat = document.getElementById("viewAddCategory");
        const title = document.getElementById("modalTitle");
        const form = document.getElementById("addTransForm");
        if (vCat) vCat.style.display = "none";
        if (vTrans) vTrans.style.display = "block";
        if (title && form) {
            title.textContent = form.dataset.mode === "edit" ? "Edit Transaction" : "Add Transaction";
        }
    }

    function showCreateCategoryView() {
        const vTrans = document.getElementById("viewTransactionForm");
        const vCat = document.getElementById("viewAddCategory");
        const title = document.getElementById("modalTitle");
        if (vTrans) vTrans.style.display = "none";
        if (vCat) vCat.style.display = "block";
        if (title) title.textContent = "Create Category";
    }

    function openAddTransactionModal() {
        const modal = document.getElementById("transactionModal");
        const form = document.getElementById("addTransForm");
        if (!modal || !form) return;

        form.dataset.mode = "add";
        form.action = modal.dataset.addAction;
        document.getElementById("transSubmitBtn").textContent = "Save Transaction";
        document.getElementById("transAmountInput").value = "";
        document.getElementById("transNameInput").value = "";
        document.getElementById("transNotesInput").value = "";
        document.getElementById("transDateInput").value = getLocalTodayStr();

        const walletHidden = document.getElementById("selectedTransWalletId");
        if (walletHidden) walletHidden.value = "";
        const walletTrigger = document.querySelector("#walletSelectTrans .trigger-content");
        if (walletTrigger) walletTrigger.textContent = "Select Wallet";

        document.querySelectorAll("#categoryGridList input[name='category_id']").forEach((r) => {
            r.checked = false;
        });

        setTransType("Expense");
        showTransactionView();
        openModal("transactionModal");
    }

    function openEditTransactionModal(tx) {
        const modal = document.getElementById("transactionModal");
        const form = document.getElementById("addTransForm");
        if (!modal || !form) return;

        form.dataset.mode = "edit";
        form.action = `/edit_transaction/${tx.id}`;
        document.getElementById("transSubmitBtn").textContent = "Update Transaction";
        document.getElementById("transAmountInput").value = tx.amount_str || String(tx.amount);
        document.getElementById("transNameInput").value = tx.name || "";
        document.getElementById("transNotesInput").value = tx.notes || "";
        document.getElementById("transDateInput").value = tx.date || getLocalTodayStr();

        setTransType(tx.type === "Income" ? "Income" : "Expense");

        const walletSelect = document.getElementById("walletSelectTrans");
        if (walletSelect && tx.wallet_id) {
            selectDropdownValue(walletSelect, tx.wallet_id);
        }

        if (tx.category_id) {
            const radio = document.querySelector(
                `#categoryGridList input[name="category_id"][value="${tx.category_id}"]`
            );
            if (radio) radio.checked = true;
        }

        showTransactionView();
        openModal("transactionModal");
    }

    function initTransactionModal() {
        const modal = document.getElementById("transactionModal");
        if (!modal) return;

        document.addEventListener("click", (e) => {
            if (e.target.closest("[data-open-transaction-modal]")) {
                openAddTransactionModal();
            }
        });

        modal.querySelectorAll("[data-trans-type]").forEach((btn) => {
            btn.addEventListener("click", () => setTransType(btn.getAttribute("data-trans-type")));
        });

        const openCatBtn = document.getElementById("openCreateCategoryBtn");
        if (openCatBtn) openCatBtn.addEventListener("click", showCreateCategoryView);

        const backBtn = document.getElementById("backToTransBtn");
        if (backBtn) backBtn.addEventListener("click", showTransactionView);

        modal.querySelectorAll("[data-icon-pick]").forEach((btn) => {
            btn.addEventListener("click", () => {
                modal.querySelectorAll("[data-icon-pick]").forEach((b) => b.classList.remove("selected"));
                btn.classList.add("selected");
                document.getElementById("newCatIcon").value = btn.getAttribute("data-icon-pick");
            });
        });

        const saveCatBtn = document.getElementById("saveNewCatBtn");
        if (saveCatBtn) {
            saveCatBtn.addEventListener("click", async () => {
                const nameInput = document.getElementById("newCatName");
                const name = (nameInput.value || "").trim();
                const type = document.getElementById("transTypeInput").value;
                const icon = document.getElementById("newCatIcon").value;
                const color = document.getElementById("newCatColor").value;

                if (!name) {
                    alert("Please enter a category name.");
                    return;
                }

                try {
                    const res = await fetch("/api/add_category_ajax", {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json",
                            "X-CSRFToken": getCsrfToken(),
                        },
                        body: JSON.stringify({
                            category_name: name,
                            type: type,
                            icon_class: icon,
                            color_code: color,
                        }),
                    });

                    const data = await res.json();
                    if (!res.ok || data.status !== "success") {
                        alert(data.message || "Failed to add category.");
                        return;
                    }

                    // Build new category node safely using DOM APIs (no innerHTML with user strings)
                    const grid = document.getElementById("categoryGridList");
                    const label = document.createElement("label");
                    label.className = `cat-item cat-type-${data.type}`;
                    label.style.display = "flex";

                    const radio = document.createElement("input");
                    radio.type = "radio";
                    radio.name = "category_id";
                    radio.value = String(data.category_id);
                    radio.className = "cat-input";
                    radio.checked = true;

                    const circle = document.createElement("div");
                    circle.className = "cat-circle";
                    circle.style.color = data.color;
                    const iconEl = document.createElement("i");
                    iconEl.className = data.icon;
                    circle.appendChild(iconEl);

                    const span = document.createElement("span");
                    span.className = "cat-name";
                    span.textContent = data.name;

                    label.appendChild(radio);
                    label.appendChild(circle);
                    label.appendChild(span);

                    grid.insertBefore(label, document.getElementById("openCreateCategoryBtn"));
                    nameInput.value = "";
                    showTransactionView();
                } catch (err) {
                    alert("Network error while creating category.");
                }
            });
        }

        const transForm = document.getElementById("addTransForm");
        if (transForm) {
            transForm.addEventListener("submit", (e) => {
                const walletVal = document.getElementById("selectedTransWalletId").value;
                const catChecked = transForm.querySelector('input[name="category_id"]:checked');
                if (!walletVal) {
                    e.preventDefault();
                    alert("Please select a wallet.");
                    return;
                }
                if (!catChecked) {
                    e.preventDefault();
                    alert("Please select a category.");
                }
            });
        }
    }

    // --- CALENDAR & DAILY TRANSACTIONS ---

    let currentViewDate = new Date();
    let selectedDateStr = getLocalTodayStr();

    function renderAllCalendars() {
        renderCalendar("desktop-calendar-container", "desktopDailyList", "desktopSelectedDate");
        renderCalendar("mobile-calendar-container", "mobileDailyList", "mobileSelectedDate");
    }

    function renderCalendar(containerId, listId, titleId) {
        const container = document.getElementById(containerId);
        if (!container) return;

        const year = currentViewDate.getFullYear();
        const month = currentViewDate.getMonth();
        const months = [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December"
        ];
        const dayNames = ["S", "M", "T", "W", "T", "F", "S"];
        const firstDay = new Date(year, month, 1).getDay();
        const lastDate = new Date(year, month + 1, 0).getDate();
        const todayStr = getLocalTodayStr();

        container.innerHTML = "";
        const widget = document.createElement("div");
        widget.className = "calendar-widget";

        // Header
        const header = document.createElement("div");
        header.className = "cal-header";

        const label = document.createElement("span");
        label.className = "month-label";
        label.textContent = `${months[month]} ${year}`;

        const navs = document.createElement("div");
        navs.className = "cal-navs";

        const prevBtn = document.createElement("button");
        prevBtn.type = "button";
        prevBtn.className = "cal-nav-btn";
        prevBtn.setAttribute("aria-label", "Previous month");
        const prevIcon = document.createElement("i");
        prevIcon.className = "fas fa-chevron-left";
        prevBtn.appendChild(prevIcon);
        prevBtn.addEventListener("click", () => {
            currentViewDate.setMonth(currentViewDate.getMonth() - 1);
            renderAllCalendars();
        });

        const nextBtn = document.createElement("button");
        nextBtn.type = "button";
        nextBtn.className = "cal-nav-btn";
        nextBtn.setAttribute("aria-label", "Next month");
        const nextIcon = document.createElement("i");
        nextIcon.className = "fas fa-chevron-right";
        nextBtn.appendChild(nextIcon);
        nextBtn.addEventListener("click", () => {
            currentViewDate.setMonth(currentViewDate.getMonth() + 1);
            renderAllCalendars();
        });

        navs.appendChild(prevBtn);
        navs.appendChild(nextBtn);
        header.appendChild(label);
        header.appendChild(navs);
        widget.appendChild(header);

        // Day headers
        const daysRow = document.createElement("div");
        daysRow.className = "cal-days";
        dayNames.forEach((d) => {
            const span = document.createElement("span");
            span.textContent = d;
            daysRow.appendChild(span);
        });
        widget.appendChild(daysRow);

        // Dates grid
        const datesGrid = document.createElement("div");
        datesGrid.className = "cal-dates";

        for (let i = 0; i < firstDay; i++) {
            const empty = document.createElement("div");
            empty.className = "date-num empty";
            datesGrid.appendChild(empty);
        }

        for (let day = 1; day <= lastDate; day++) {
            const dStr = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "date-num";
            btn.textContent = String(day);

            if (dStr === todayStr) btn.classList.add("today");
            if (allTransactions.some((t) => t.date === dStr)) btn.classList.add("has-trans");
            if (dStr === selectedDateStr) btn.classList.add("selected");

            btn.addEventListener("click", () => {
                selectedDateStr = dStr;
                renderAllCalendars();
            });

            datesGrid.appendChild(btn);
        }

        widget.appendChild(datesGrid);
        container.appendChild(widget);

        loadTransactionsForDate(selectedDateStr, listId, titleId);
    }

    function loadTransactionsForDate(dateStr, listId, titleId) {
        const list = document.getElementById(listId);
        const title = document.getElementById(titleId);
        if (!list) return;

        if (title) {
            title.textContent = dateStr === getLocalTodayStr() ? `Today (${dateStr})` : dateStr;
        }

        list.innerHTML = "";
        const filtered = allTransactions.filter((t) => t.date === dateStr);

        if (filtered.length === 0) {
            const emptyMsg = document.createElement("p");
            emptyMsg.style.textAlign = "center";
            emptyMsg.style.padding = "18px 0";
            emptyMsg.textContent = "No transactions on this date.";
            list.appendChild(emptyMsg);
            return;
        }

        const csrfToken = getCsrfToken();

        filtered.forEach((t) => {
            const item = document.createElement("div");
            item.className = "trans-item";

            const left = document.createElement("div");
            left.className = "t-left";

            const iconBox = document.createElement("div");
            iconBox.className = "t-icon";
            const icon = document.createElement("i");
            icon.className = t.icon || "fas fa-wallet";
            iconBox.appendChild(icon);

            const info = document.createElement("div");
            info.className = "t-info";
            const h4 = document.createElement("h4");
            h4.textContent = t.name;
            const p = document.createElement("p");
            p.textContent = t.notes ? `${t.category} • ${t.notes}` : `${t.category} • ${t.wallet}`;
            info.appendChild(h4);
            info.appendChild(p);

            left.appendChild(iconBox);
            left.appendChild(info);

            const right = document.createElement("div");
            right.className = "t-right";

            const amt = document.createElement("div");
            amt.className = `t-amount ${t.type === "Income" ? "inc" : "exp"}`;
            amt.textContent = `${t.type === "Income" ? "+" : "-"} ${formatRupiah(t.amount)}`;

            const editBtn = document.createElement("button");
            editBtn.type = "button";
            editBtn.className = "icon-action-btn";
            editBtn.title = "Edit transaction";
            const editIcon = document.createElement("i");
            editIcon.className = "fas fa-pen";
            editBtn.appendChild(editIcon);
            editBtn.addEventListener("click", () => openEditTransactionModal(t));

            const delForm = document.createElement("form");
            delForm.method = "POST";
            delForm.action = `/delete_transaction/${t.id}`;
            delForm.style.margin = "0";
            delForm.addEventListener("submit", (e) => {
                if (!confirm("Delete this transaction?")) e.preventDefault();
            });

            const csrfInput = document.createElement("input");
            csrfInput.type = "hidden";
            csrfInput.name = "csrf_token";
            csrfInput.value = csrfToken;

            const delBtn = document.createElement("button");
            delBtn.type = "submit";
            delBtn.className = "icon-action-btn delete";
            delBtn.title = "Delete transaction";
            const trashIcon = document.createElement("i");
            trashIcon.className = "fas fa-trash";
            delBtn.appendChild(trashIcon);

            delForm.appendChild(csrfInput);
            delForm.appendChild(delBtn);

            right.appendChild(amt);
            right.appendChild(editBtn);
            right.appendChild(delForm);

            item.appendChild(left);
            item.appendChild(right);
            list.appendChild(item);
        });
    }

    // --- DASHBOARD & WALLET CHARTS ---

    function renderCategoryRankingWidget() {
        const ctxPie = document.getElementById("categoryPieChart");
        const legendCont = document.getElementById("sideLegend");
        const barsCont = document.getElementById("bottomBars");
        if (!ctxPie) return;

        const expenseByCategory = {};
        let totalExp = 0;
        allTransactions.forEach((t) => {
            if (t.type === "Expense") {
                expenseByCategory[t.category] = (expenseByCategory[t.category] || 0) + Number(t.amount);
                totalExp += Number(t.amount);
            }
        });

        const sortedCats = Object.keys(expenseByCategory).sort(
            (a, b) => expenseByCategory[b] - expenseByCategory[a]
        );
        const pieColors = ["#59239C", "#7E3FCE", "#A855F7", "#C4B5FD", "#E9D5FF", "#DDD6FE"];

        if (sortedCats.length === 0) {
            if (legendCont) {
                legendCont.innerHTML = "";
                const msg = document.createElement("p");
                msg.textContent = "No expenses recorded yet.";
                msg.style.textAlign = "center";
                legendCont.appendChild(msg);
            }
            return;
        }

        if (typeof Chart !== "undefined") {
            new Chart(ctxPie, {
                type: "doughnut",
                data: {
                    labels: sortedCats,
                    datasets: [
                        {
                            data: sortedCats.map((k) => expenseByCategory[k]),
                            backgroundColor: pieColors,
                            borderWidth: 0,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    cutout: "70%",
                },
            });
        }

        if (legendCont && barsCont) {
            legendCont.innerHTML = "";
            barsCont.innerHTML = "";

            sortedCats.forEach((cat, i) => {
                const pct = totalExp > 0 ? Math.round((expenseByCategory[cat] / totalExp) * 100) : 0;
                const color = pieColors[i % pieColors.length];

                if (i < 3) {
                    const row = document.createElement("div");
                    row.className = "side-legend-item";
                    const dot = document.createElement("div");
                    dot.className = "legend-color-dot";
                    dot.style.background = color;
                    const txt = document.createElement("div");
                    txt.textContent = cat;
                    row.appendChild(dot);
                    row.appendChild(txt);
                    legendCont.appendChild(row);
                }

                if (i < 4) {
                    const barItem = document.createElement("div");
                    barItem.className = "bar-item";

                    const barInfo = document.createElement("div");
                    barInfo.className = "bar-info";
                    const nameSpan = document.createElement("span");
                    nameSpan.textContent = cat;
                    const pctSpan = document.createElement("span");
                    pctSpan.textContent = `${pct}%`;
                    barInfo.appendChild(nameSpan);
                    barInfo.appendChild(pctSpan);

                    const bg = document.createElement("div");
                    bg.className = "progress-bar-bg";
                    const fill = document.createElement("div");
                    fill.className = "progress-bar-fill";
                    fill.style.width = `${pct}%`;
                    fill.style.background = color;
                    bg.appendChild(fill);

                    barItem.appendChild(barInfo);
                    barItem.appendChild(bg);
                    barsCont.appendChild(barItem);
                }
            });
        }
    }

    function initDashboardBarChart() {
        const ctxBar = document.getElementById("expenseBarChart");
        const periodSelect = document.getElementById("chartPeriod");
        if (!ctxBar || typeof Chart === "undefined") return;

        const yearlyData = readJsonScript("yearlyExpenses", new Array(12).fill(0));
        const monthlyDailyMap = readJsonScript("monthlyDailyExpenses", {});
        let barChart = null;

        function renderPeriod(period) {
            let labels;
            let values;
            if (period === "monthly") {
                const now = new Date();
                const daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
                labels = Array.from({ length: daysInMonth }, (_, idx) => String(idx + 1));
                values = labels.map((day) => Number(monthlyDailyMap[day] || 0));
            } else {
                labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
                values = yearlyData;
            }

            if (barChart) barChart.destroy();
            barChart = new Chart(ctxBar, {
                type: "bar",
                data: {
                    labels: labels,
                    datasets: [
                        {
                            label: "Expenses",
                            data: values,
                            backgroundColor: "#59239C",
                            borderRadius: 5,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                        y: { beginAtZero: true, grid: { borderDash: [5, 5] } },
                        x: { grid: { display: false } },
                    },
                },
            });
        }

        renderPeriod(periodSelect ? periodSelect.value : "yearly");
        if (periodSelect) {
            periodSelect.addEventListener("change", () => renderPeriod(periodSelect.value));
        }
    }

    // --- REPORTS PAGE ---

    function initReportsPage() {
        const root = document.getElementById("reportsPageRoot");
        if (!root) return;

        const now = new Date();
        const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        const filterState = {
            type: "Expense",
            month: now.getMonth(),
            year: Number(root.dataset.currentYear) || now.getFullYear(),
        };

        let pieChart = null;
        let barChart = null;

        function updateLabel() {
            const label = document.getElementById("currentFilterLabel");
            if (label) {
                label.textContent = `${filterState.type} • ${monthNames[filterState.month]} ${filterState.year}`;
            }
        }

        function renderReport() {
            const prefix = `${filterState.year}-${String(filterState.month + 1).padStart(2, "0")}`;
            const filtered = allTransactions.filter(
                (t) => t.type === filterState.type && (t.date || "").startsWith(prefix)
            );

            // Pie Chart
            const catTotals = {};
            let totalAmt = 0;
            filtered.forEach((t) => {
                const amt = Number(t.amount);
                catTotals[t.category] = (catTotals[t.category] || 0) + amt;
                totalAmt += amt;
            });

            const sortedCats = Object.keys(catTotals).sort((a, b) => catTotals[b] - catTotals[a]);
            const colors = ["#59239C", "#7E3FCE", "#A855F7", "#C4B5FD", "#E9D5FF", "#F3E8FF"];
            const pieCtx = document.getElementById("reportPieChart");

            if (pieCtx && typeof Chart !== "undefined") {
                if (pieChart) pieChart.destroy();
                pieChart = new Chart(pieCtx, {
                    type: "doughnut",
                    data: {
                        labels: sortedCats,
                        datasets: [{ data: sortedCats.map((c) => catTotals[c]), backgroundColor: colors, borderWidth: 0 }],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { legend: { display: false } },
                        cutout: "70%",
                    },
                });
            }

            const legendEl = document.getElementById("reportLegend");
            if (legendEl) {
                legendEl.innerHTML = "";
                if (sortedCats.length === 0) {
                    const p = document.createElement("p");
                    p.textContent = "No transactions for this period.";
                    p.style.textAlign = "center";
                    legendEl.appendChild(p);
                } else {
                    sortedCats.forEach((cat, i) => {
                        const val = catTotals[cat];
                        const pct = totalAmt > 0 ? ((val / totalAmt) * 100).toFixed(1) : "0.0";
                        const box = document.createElement("div");
                        box.className = "legend-box";

                        const dot = document.createElement("div");
                        dot.className = "legend-dot";
                        dot.style.background = colors[i % colors.length];

                        const info = document.createElement("div");
                        info.className = "legend-info";
                        const nameSpan = document.createElement("span");
                        nameSpan.className = "l-name";
                        nameSpan.textContent = cat;
                        const valSpan = document.createElement("span");
                        valSpan.className = "l-val";
                        valSpan.textContent = `${pct}%`;

                        info.appendChild(nameSpan);
                        info.appendChild(valSpan);
                        box.appendChild(dot);
                        box.appendChild(info);
                        legendEl.appendChild(box);
                    });
                }
            }

            // Daily Bar Chart
            const daysInMonth = new Date(filterState.year, filterState.month + 1, 0).getDate();
            const dailyLabels = Array.from({ length: daysInMonth }, (_, i) => i + 1);
            const dailyData = new Array(daysInMonth).fill(0);

            filtered.forEach((t) => {
                const dayPart = Number((t.date || "").split("-")[2]);
                if (dayPart >= 1 && dayPart <= daysInMonth) {
                    dailyData[dayPart - 1] += Number(t.amount);
                }
            });

            const barCtx = document.getElementById("reportBarChart");
            if (barCtx && typeof Chart !== "undefined") {
                if (barChart) barChart.destroy();
                barChart = new Chart(barCtx, {
                    type: "bar",
                    data: {
                        labels: dailyLabels,
                        datasets: [
                            {
                                label: filterState.type,
                                data: dailyData,
                                backgroundColor: filterState.type === "Expense" ? "#e31a1a" : "#05cd99",
                                borderRadius: 4,
                            },
                        ],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { legend: { display: false } },
                        scales: {
                            y: { beginAtZero: true, grid: { borderDash: [5, 5] } },
                            x: { grid: { display: false } },
                        },
                    },
                });
            }
        }

        function initMonthGrid() {
            const grid = document.getElementById("monthGrid");
            if (!grid) return;
            grid.innerHTML = "";
            monthNames.forEach((m, idx) => {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "m-btn" + (idx === filterState.month ? " active" : "");
                btn.textContent = m;
                btn.addEventListener("click", () => {
                    filterState.month = idx;
                    grid.querySelectorAll(".m-btn").forEach((b) => b.classList.remove("active"));
                    btn.classList.add("active");
                });
                grid.appendChild(btn);
            });
        }

        document.querySelectorAll("[data-report-filter-type]").forEach((btn) => {
            btn.addEventListener("click", () => {
                const type = btn.getAttribute("data-report-filter-type");
                filterState.type = type;
                document.querySelectorAll("[data-report-filter-type]").forEach((b) => {
                    b.classList.remove("active", "expense", "income");
                });
                btn.classList.add("active", type === "Expense" ? "expense" : "income");
            });
        });

        const yearDisplay = document.getElementById("filterYearDisplay");
        const prevYear = document.getElementById("filterYearPrev");
        const nextYear = document.getElementById("filterYearNext");
        if (prevYear) {
            prevYear.addEventListener("click", () => {
                filterState.year -= 1;
                if (yearDisplay) yearDisplay.textContent = String(filterState.year);
            });
        }
        if (nextYear) {
            nextYear.addEventListener("click", () => {
                filterState.year += 1;
                if (yearDisplay) yearDisplay.textContent = String(filterState.year);
            });
        }

        const applyBtn = document.getElementById("applyReportFilterBtn");
        if (applyBtn) {
            applyBtn.addEventListener("click", () => {
                updateLabel();
                renderReport();
                closeModal("filterModal");
            });
        }

        initMonthGrid();
        updateLabel();
        renderReport();
    }

    // --- WALLET, CATEGORIES, PROFILE & SHARED CONTROLS ---

    function initWalletPage() {
        const assetsCol = document.getElementById("assetsColumn");
        const toggleBtn = document.getElementById("toggleWalletEditBtn");
        const cancelBtn = document.getElementById("cancelWalletEditBtn");
        const deleteBtn = document.getElementById("confirmWalletDeleteBtn");
        const deleteForm = document.getElementById("deleteAssetsForm");
        const addWalletForm = document.getElementById("addWalletForm");

        if (toggleBtn && assetsCol) {
            toggleBtn.addEventListener("click", () => assetsCol.classList.toggle("edit-mode"));
        }
        if (cancelBtn && assetsCol) {
            cancelBtn.addEventListener("click", () => assetsCol.classList.remove("edit-mode"));
        }
        if (deleteBtn && deleteForm) {
            deleteBtn.addEventListener("click", () => {
                const checked = deleteForm.querySelectorAll(".delete-check:checked");
                if (checked.length === 0) {
                    alert("Select at least one wallet.");
                    return;
                }
                if (confirm("Wallets with history will be archived; empty wallets will be deleted. Continue?")) {
                    deleteForm.submit();
                }
            });
        }
        if (addWalletForm) {
            addWalletForm.addEventListener("submit", (e) => {
                if (!document.getElementById("selectedWalletName").value) {
                    e.preventDefault();
                    alert("Please choose a wallet provider.");
                }
            });
        }
    }

    function initCategoriesPage() {
        const form = document.getElementById("categoryManageForm");
        if (!form) return;

        const iconSelector = document.getElementById("catPageIconSelector");
        const iconInput = document.getElementById("catFormIcon");
        const resetBtn = document.getElementById("catFormResetBtn");

        function setSelectedIcon(iconClass) {
            iconInput.value = iconClass;
            if (!iconSelector) return;
            iconSelector.querySelectorAll("[data-cat-page-icon]").forEach((btn) => {
                btn.classList.toggle("selected", btn.getAttribute("data-cat-page-icon") === iconClass);
            });
        }

        if (iconSelector) {
            iconSelector.querySelectorAll("[data-cat-page-icon]").forEach((btn) => {
                btn.addEventListener("click", () => {
                    setSelectedIcon(btn.getAttribute("data-cat-page-icon"));
                });
            });
        }

        document.querySelectorAll(".btn-edit-category").forEach((btn) => {
            btn.addEventListener("click", () => {
                document.getElementById("catFormTitle").textContent = "Edit Category";
                document.getElementById("catFormAction").value = "edit";
                document.getElementById("catFormId").value = btn.dataset.id;
                document.getElementById("catFormName").value = btn.dataset.name;
                document.getElementById("catFormType").value = btn.dataset.type;
                document.getElementById("catFormType").disabled = true;
                document.getElementById("catFormColor").value = btn.dataset.color;
                document.getElementById("catFormSubmitBtn").textContent = "Update Category";
                setSelectedIcon(btn.dataset.icon);
                if (resetBtn) resetBtn.style.display = "inline-flex";
                form.scrollIntoView({ behavior: "smooth", block: "center" });
            });
        });

        if (resetBtn) {
            resetBtn.addEventListener("click", () => {
                document.getElementById("catFormTitle").textContent = "Add Category";
                document.getElementById("catFormAction").value = "create";
                document.getElementById("catFormId").value = "";
                document.getElementById("catFormName").value = "";
                document.getElementById("catFormType").disabled = false;
                document.getElementById("catFormColor").value = "#59239C";
                document.getElementById("catFormSubmitBtn").textContent = "Save Category";
                resetBtn.style.display = "none";
            });
        }
    }

    function initProfilePage() {
        const avatarInput = document.getElementById("selectedAvatarInput");
        const fileInput = document.getElementById("fileInput");
        const uploadPreview = document.getElementById("uploadPreview");
        const previewImg = document.getElementById("previewImg");
        const fileNameDisplay = document.getElementById("fileNameDisplay");

        document.querySelectorAll("[data-static-avatar]").forEach((btn) => {
            btn.addEventListener("click", () => {
                document.querySelectorAll("[data-static-avatar]").forEach((b) => b.classList.remove("selected"));
                btn.classList.add("selected");
                if (avatarInput) avatarInput.value = btn.getAttribute("data-static-avatar");
                if (fileInput) fileInput.value = "";
                if (uploadPreview) uploadPreview.style.display = "none";
            });
        });

        if (fileInput) {
            fileInput.addEventListener("change", () => {
                if (fileInput.files && fileInput.files[0]) {
                    document.querySelectorAll("[data-static-avatar]").forEach((b) => b.classList.remove("selected"));
                    if (avatarInput) avatarInput.value = "";
                    const reader = new FileReader();
                    reader.onload = (ev) => {
                        if (previewImg) previewImg.src = ev.target.result;
                        if (uploadPreview) uploadPreview.style.display = "flex";
                        if (fileNameDisplay) fileNameDisplay.textContent = fileInput.files[0].name;
                    };
                    reader.readAsDataURL(fileInput.files[0]);
                }
            });
        }
    }

    function initSharedControls() {
        const toggleBalBtn = document.getElementById("toggleBalanceBtn");
        const balanceEl = document.getElementById("balanceValue");
        const eyeIcon = document.getElementById("eyeIcon");
        if (toggleBalBtn && balanceEl) {
            toggleBalBtn.addEventListener("click", () => {
                const real = balanceEl.getAttribute("data-val") || balanceEl.textContent;
                if (balanceEl.textContent.includes("*")) {
                    balanceEl.textContent = real;
                    if (eyeIcon) eyeIcon.className = "fas fa-eye";
                } else {
                    balanceEl.textContent = "********";
                    if (eyeIcon) eyeIcon.className = "fas fa-eye-slash";
                }
            });
        }

        document.querySelectorAll(".confirm-delete-form").forEach((form) => {
            form.addEventListener("submit", (e) => {
                const msg = form.dataset.confirm || "Are you sure?";
                if (!confirm(msg)) e.preventDefault();
            });
        });
    }

    document.addEventListener("DOMContentLoaded", () => {
        initCustomDropdowns();
        initTransactionModal();
        initSharedControls();
        renderAllCalendars();
        renderCategoryRankingWidget();
        initDashboardBarChart();
        initReportsPage();
        initWalletPage();
        initCategoriesPage();
        initProfilePage();
    });
})();
