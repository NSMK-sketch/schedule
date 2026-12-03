const DAYS = [
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
];

const BELL = {
    regular: [
        "09:00–09:45 / 09:50–10:35",
        "10:45–11:30 / 11:35–12:20",
        "13:05–13:50 / 13:55–14:40",
        "14:50–15:35 / 15:40–16:25",
    ],
    monday: [
        "10:00–10:45 / 10:50–11:35",
        "11:45–12:30 / 12:35–13:20",
        "14:05–14:50 / 14:55–15:40",
        "15:50–16:35 / 16:40–17:25",
    ],
};

const STORAGE_KEY = "nsmk_student_group_id";
const SUBDIVISION_KEY = "nsmk_student_subdivision_id";

const state = {
    subdivisions: [],
    subdivisionId: "",
    groups: [],
    groupId: "",
    week: 1,
    lessons: [],
    group: null,
    substitutions: [],
    upcoming: [],
    today: null,
};

const $ = (selector) => document.querySelector(selector);

function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) =>
        ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;",
        })[char],
    );
}

function formatTeacher(fullName, shortName) {
    const parts = String(fullName || "")
        .trim()
        .split(/\s+/)
        .filter(Boolean);
    if (!parts.length) {
        return shortName || "";
    }
    const surname = parts[0];
    const initials = parts
        .slice(1)
        .map((part) => `${part[0].toUpperCase()}.`)
        .join("");
    return initials ? `${surname} ${initials}` : surname;
}

function bellTime(weekday, period) {
    const list = weekday === 1 ? BELL.monday : BELL.regular;
    return list[period - 1] || "";
}

async function api(url) {
    const response = await fetch(url, { credentials: "same-origin" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(data.error || "Не удалось загрузить данные.");
    }
    return data;
}

function readGroupFromUrl() {
    const params = new URLSearchParams(window.location.search);
    return params.get("group") || params.get("group_id") || "";
}

function writeGroupToUrl(groupId) {
    const url = new URL(window.location.href);
    if (groupId) {
        url.searchParams.set("group", groupId);
    } else {
        url.searchParams.delete("group");
        url.searchParams.delete("group_id");
    }
    window.history.replaceState({}, "", url);
}

function queryWithSubdivision(path) {
    const joiner = path.includes("?") ? "&" : "?";
    return `${path}${joiner}subdivision_id=${encodeURIComponent(state.subdivisionId)}`;
}

function fillSubdivisions() {
    const select = $("#subdivision-select");
    select.innerHTML = '<option value="">Выберите подразделение…</option>';
    state.subdivisions.forEach((item) => {
        const option = document.createElement("option");
        option.value = String(item.id);
        option.textContent = item.name;
        select.append(option);
    });
    const exists = state.subdivisions.some((item) => String(item.id) === state.subdivisionId);
    if (!exists) {
        state.subdivisionId = "";
    }
    select.value = state.subdivisionId;
}

function fillGroups() {
    const select = $("#group-select");
    const previous = String(state.groupId || "");
    select.innerHTML = '<option value="">Выберите группу…</option>';

    const byCourse = new Map();
    state.groups.forEach((group) => {
        const course = Number(group.course) || 1;
        if (!byCourse.has(course)) {
            byCourse.set(course, []);
        }
        byCourse.get(course).push(group);
    });

    [...byCourse.keys()]
        .sort((a, b) => a - b)
        .forEach((course) => {
            const optgroup = document.createElement("optgroup");
            optgroup.label = `${course} курс`;
            byCourse
                .get(course)
                .sort((a, b) => String(a.name).localeCompare(String(b.name), "ru"))
                .forEach((group) => {
                    const option = document.createElement("option");
                    option.value = String(group.id);
                    option.textContent = group.name;
                    optgroup.append(option);
                });
            select.append(optgroup);
        });

    const exists = state.groups.some((group) => String(group.id) === previous);
    select.value = exists ? previous : "";
    if (!exists) {
        state.groupId = "";
    }
}

function sheetsForDay(day) {
    return (state.substitutions || []).filter(
        (sheet) => Number(sheet.week) === Number(state.week) && Number(sheet.weekday) === day,
    );
}

function coveredPeriods(day) {
    const covered = new Set();
    sheetsForDay(day).forEach((sheet) => {
        (sheet.rows || []).forEach((row) => {
            (row.periods || []).forEach((period) => covered.add(Number(period)));
        });
    });
    return covered;
}

function lessonCard(day, lesson) {
    const teacher1 = formatTeacher(lesson.teacher_name, lesson.teacher_short);
    const teacher2 = lesson.teacher2_name
        ? formatTeacher(lesson.teacher2_name, lesson.teacher2_short)
        : "";
    const teacher = teacher2 ? `${teacher1} / ${teacher2}` : teacher1;
    const rooms = [lesson.classroom_name || null, lesson.classroom2_name || null].filter(Boolean);
    const color = lesson.subject_color || "#a01914";
    return `
        <article class="lesson-row">
            <div class="lesson-period">
                <b>${esc(lesson.period)}</b>
                <small>${esc(bellTime(day, Number(lesson.period)))}</small>
            </div>
            <div class="lesson-body" style="--lesson-color:${esc(color)}">
                <div class="lesson-subject">${esc(lesson.subject_name || "Предмет не назначен")}</div>
                <div class="lesson-teacher">${esc(teacher)}</div>
                ${
                    rooms.length
                        ? `<div class="lesson-meta"><span class="chip chip-room">ауд. ${esc(rooms.join(" / "))}</span></div>`
                        : ""
                }
            </div>
        </article>
    `;
}

function changeCard(day, row) {
    const periods = (row.periods || []).map(Number).filter((period) => period > 0);
    const label = periods.join(",") || row.periods_label || "";
    const times = periods.map((period) => bellTime(day, period)).filter(Boolean);
    const instead = [row.old_subject, row.absent_teacher].filter(Boolean).join(", ");
    const subject = row.cancelled ? "Занятие снято" : row.new_subject || "Предмет не указан";
    return `
        <article class="lesson-row is-change">
            <div class="lesson-period">
                <b>${esc(label)}</b>
                <small>${esc(times.join(" / "))}</small>
            </div>
            <div class="lesson-body" style="--lesson-color:#a01914">
                <div class="lesson-flags">
                    <span class="change-badge${row.cancelled ? " is-off" : ""}">${row.cancelled ? "Снято" : "Замена"}</span>
                </div>
                <div class="lesson-subject">${esc(subject)}</div>
                ${row.new_teacher ? `<div class="lesson-teacher">${esc(row.new_teacher)}</div>` : ""}
                ${
                    row.new_room
                        ? `<div class="lesson-meta"><span class="chip chip-room">ауд. ${esc(row.new_room)}</span></div>`
                        : ""
                }
                ${
                    instead
                        ? `<div class="lesson-instead">${row.cancelled ? "было" : "вместо"}: ${esc(instead)}</div>`
                        : ""
                }
            </div>
        </article>
    `;
}

function renderSchedule() {
    const root = $("#schedule-root");
    if (!state.groupId) {
        root.innerHTML = `
            <div class="empty-state">
                <p>Выберите свою группу — расписание откроется ниже.</p>
            </div>
        `;
        return;
    }

    const hasLessons = state.lessons.length > 0;
    const hasCurrent = (state.substitutions || []).some(
        (sheet) => Number(sheet.week) === Number(state.week),
    );
    if (!hasLessons && !hasCurrent) {
        root.innerHTML = `
            <div class="empty-state">
                <p>На эту неделю занятий нет.</p>
            </div>
        `;
        return;
    }

    const byDay = new Map();
    for (let day = 1; day <= 6; day += 1) {
        byDay.set(day, []);
    }
    state.lessons.forEach((lesson) => {
        const day = Number(lesson.weekday);
        if (byDay.has(day)) {
            byDay.get(day).push(lesson);
        }
    });

    const todayWeekday = Number(state.today && state.today.weekday);
    const parts = [];
    scheduleDayOrder().forEach((day) => {
        const lessons = byDay
            .get(day)
            .slice()
            .sort((a, b) => Number(a.period) - Number(b.period));
        const covered = coveredPeriods(day);
        const items = [];
        lessons.forEach((lesson) => {
            if (covered.has(Number(lesson.period))) {
                return;
            }
            items.push({
                period: Number(lesson.period),
                html: lessonCard(day, lesson),
            });
        });
        sheetsForDay(day).forEach((sheet) => {
            (sheet.rows || []).forEach((row) => {
                const periods = (row.periods || []).map(Number);
                items.push({
                    period: periods.length ? Math.min(...periods) : 99,
                    html: changeCard(day, row),
                });
            });
        });
        const isToday = day === todayWeekday;
        if (!items.length && !isToday) {
            return;
        }
        items.sort((a, b) => a.period - b.period);
        const body = items.length
            ? items.map((item) => item.html).join("")
            : `<p class="day-empty">Занятий нет</p>`;

        parts.push(`
            <section class="day-block${isToday ? " is-today" : ""}">
                <header class="day-head">
                    <b>${esc(dayHeading(day))}</b>
                </header>
                <div class="day-lessons">${body}</div>
            </section>
        `);
    });

    const empty = `<div class="empty-state"><p>На эту неделю занятий нет.</p></div>`;
    root.innerHTML = parts.length ? parts.join("") : empty;
}

async function loadSchedule() {
    const root = $("#schedule-root");
    if (!state.groupId) {
        state.group = null;
        state.lessons = [];
        state.substitutions = [];
        state.upcoming = [];
        renderSchedule();
        return;
    }

    root.innerHTML = `<div class="loading-state">Загрузка расписания…</div>`;
    try {
        const data = await api(
            queryWithSubdivision(
                `/api/public/schedule?group_id=${encodeURIComponent(state.groupId)}&week=${state.week}`,
            ),
        );
        state.group = data.group;
        state.lessons = data.lessons || [];
        state.substitutions = data.substitutions || [];
        state.upcoming = data.upcoming_substitutions || [];
        renderSchedule();
        document.title = `Расписание ${data.group.name} — НСМК`;
    } catch (error) {
        state.group = null;
        state.lessons = [];
        state.substitutions = [];
        state.upcoming = [];
        root.innerHTML = `<div class="error-state">${esc(error.message)}</div>`;
    }
}

function scheduleDayOrder() {
    const weekday = Number(state.today && state.today.weekday);
    if (weekday < 1 || weekday > 6) {
        return [1, 2, 3, 4, 5, 6];
    }
    const order = [];
    for (let offset = 0; offset < 6; offset += 1) {
        order.push(((weekday - 1 + offset) % 6) + 1);
    }
    return order;
}

function dayHeading(day) {
    const today = state.today;
    const name = DAYS[day - 1];
    if (!today || Number(today.weekday) !== day) {
        return name;
    }
    const currentWeek = today.week == null
        ? Number(state.week) === 1
        : Number(today.week) === Number(state.week);
    if (currentWeek && today.date_label) {
        return `${today.weekday_label}, ${today.date_label}`;
    }
    return today.weekday_label || name;
}

function applyWeekFromCalendar(data) {
    const week = data && (data.week === 1 || data.week === 2) ? data.week : 1;
    state.week = week;
    document.querySelectorAll(".week-btn").forEach((button) => {
        button.classList.toggle("active", Number(button.dataset.week) === week);
    });
}

async function loadCalendar() {
    if (!state.subdivisionId) {
        state.today = null;
        applyWeekFromCalendar(null);
        return;
    }
    const data = await api(queryWithSubdivision("/api/public/calendar"));
    state.today = data;
    applyWeekFromCalendar(data);
}

function setWeek(week) {
    state.week = week;
    document.querySelectorAll(".week-btn").forEach((button) => {
        button.classList.toggle("active", Number(button.dataset.week) === week);
    });
    loadSchedule();
}

function startParamText(value) {
    if (typeof value === "string") {
        return value.trim();
    }
    if (value && typeof value === "object") {
        return String(value.value || value.payload || value.start_param || "").trim();
    }
    return "";
}

function subdivisionIdFromStartParam(startParam) {
    const match = /^s_(\d+)$/.exec(startParam || "");
    if (!match) {
        return "";
    }
    const subdivisionId = match[1];
    return state.subdivisions.some((item) => String(item.id) === subdivisionId)
        ? subdivisionId
        : "";
}

function groupIdFromStartParam(startParam) {
    const match = /^g_(\d+)$/.exec(startParam || "");
    if (!match) {
        return "";
    }
    const groupId = match[1];
    return state.groups.some((group) => String(group.id) === groupId) ? groupId : "";
}

async function readMaxLaunch() {
    const webApp = window.WebApp;
    const initData = webApp && typeof webApp.initData === "string" ? webApp.initData.trim() : "";
    if (!initData) {
        return "";
    }

    const response = await fetch("/api/public/max/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ init_data: initData }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) {
        throw new Error(data.error || "Не удалось подтвердить запуск из MAX.");
    }

    const fromApp = startParamText(webApp.initDataUnsafe && webApp.initDataUnsafe.start_param);
    return startParamText(data.start_param) || fromApp;
}

async function setSubdivision(subdivisionId) {
    state.subdivisionId = subdivisionId ? String(subdivisionId) : "";
    if (state.subdivisionId) {
        localStorage.setItem(SUBDIVISION_KEY, state.subdivisionId);
    } else {
        localStorage.removeItem(SUBDIVISION_KEY);
    }
    $("#subdivision-select").value = state.subdivisionId;
    await loadCalendar();
    state.groups = state.subdivisionId
        ? await api(queryWithSubdivision("/api/public/groups"))
        : [];
    const previousGroup = state.groupId;
    fillGroups();
    if (state.groupId !== previousGroup) {
        if (state.groupId) {
            localStorage.setItem(STORAGE_KEY, state.groupId);
        } else {
            localStorage.removeItem(STORAGE_KEY);
        }
        writeGroupToUrl(state.groupId);
    }
    await loadSchedule();
}

function setGroup(groupId) {
    state.groupId = groupId ? String(groupId) : "";
    if (state.groupId) {
        localStorage.setItem(STORAGE_KEY, state.groupId);
    } else {
        localStorage.removeItem(STORAGE_KEY);
    }
    writeGroupToUrl(state.groupId);
    $("#group-select").value = state.groupId;
    loadSchedule();
}

async function init() {
    let startParam = "";
    try {
        startParam = await readMaxLaunch();
    } catch (error) {
        $("#schedule-root").innerHTML =
            `<div class="error-state">${esc(error.message)}</div>`;
        return;
    }

    const fromUrl = readGroupFromUrl();
    const fromStorage = localStorage.getItem(STORAGE_KEY) || "";

    try {
        state.subdivisions = await api("/api/public/subdivisions");
    } catch (error) {
        $("#schedule-root").innerHTML =
            `<div class="error-state">${esc(error.message)}</div>`;
        return;
    }

    const fromStartSubdivision = subdivisionIdFromStartParam(startParam);
    const storedSubdivision = localStorage.getItem(SUBDIVISION_KEY) || "";
    state.subdivisionId =
        fromStartSubdivision ||
        (state.subdivisions.some((item) => String(item.id) === storedSubdivision)
            ? storedSubdivision
            : "") ||
        (state.subdivisions[0] ? String(state.subdivisions[0].id) : "");
    if (state.subdivisionId) {
        localStorage.setItem(SUBDIVISION_KEY, state.subdivisionId);
    }
    fillSubdivisions();

    try {
        state.groups = state.subdivisionId
            ? await api(queryWithSubdivision("/api/public/groups"))
            : [];
    } catch (error) {
        $("#schedule-root").innerHTML =
            `<div class="error-state">${esc(error.message)}</div>`;
        return;
    }

    fillGroups();
    const fromStart = groupIdFromStartParam(startParam);
    state.groupId = fromStart || fromUrl || fromStorage || "";

    $("#subdivision-select").addEventListener("change", (event) => {
        setSubdivision(event.target.value).catch((error) => {
            $("#schedule-root").innerHTML =
                `<div class="error-state">${esc(error.message)}</div>`;
        });
    });
    $("#group-select").addEventListener("change", (event) => {
        setGroup(event.target.value);
    });

    document.querySelectorAll(".week-btn").forEach((button) => {
        button.addEventListener("click", () => {
            setWeek(Number(button.dataset.week));
        });
    });

    try {
        await loadCalendar();
    } catch (error) {
        $("#schedule-root").innerHTML =
            `<div class="error-state">${esc(error.message)}</div>`;
        return;
    }

    if (state.groupId) {
        $("#group-select").value = state.groupId;
        writeGroupToUrl(state.groupId);
        await loadSchedule();
    } else {
        renderSchedule();
    }
}

init();
