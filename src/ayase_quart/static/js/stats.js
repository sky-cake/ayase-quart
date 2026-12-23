const max_boards = 1;
const board_buttons = [...document.querySelectorAll('.board-toggle')];
const active_boards = new Set();
const board_requests = new Map();
const clear_button = document.getElementById('clear-all');
const stats_chart_panel = document.getElementById('stats-chart');
const stats_canvas = stats_chart_panel.querySelector('canvas');
const chart_status = stats_chart_panel.querySelector('[role="status"]');
const post_count_format = new Intl.NumberFormat();
const coverage_format = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 });
let chart;
let chart_palette;
let chart_revision = 0;

function apply_chart_theme() {
    const style = getComputedStyle(document.documentElement);
    chart_palette = style.colorScheme === 'light'
        ? ['#1f69a2', '#ad2735', '#26752d', '#7550a3', '#a55204']
        : ['#70b9f6', '#ff8990', '#79ce80', '#c4a3f4', '#ffb171'];
    Chart.defaults.color = style.getPropertyValue('--color-text').trim();
    Chart.defaults.borderColor = getComputedStyle(stats_chart_panel).borderTopColor;
    chart?.update('none');
}

function thin_month_ticks(scale) {
    const max_ticks = Math.max(2, Math.min(8, Math.floor(scale.width / 75)));
    const last = scale.ticks.length - 1;
    if (scale.ticks.length <= max_ticks) return;

    const ticks = [];
    for (let index = 0; index < max_ticks; index++) {
        ticks.push(scale.ticks[Math.round(index * last / (max_ticks - 1))]);
    }
    scale.ticks = ticks;
}

function create_activity_chart() {
    function format_post_tick(value) {
        return post_count_format.format(value);
    }

    function format_coverage_tick(value) {
        return coverage_format.format(value);
    }

    function format_tooltip(item) {
        const formatter = item.dataset.yAxisID === 'coverage' ? coverage_format : post_count_format;
        return `${item.dataset.label}: ${formatter.format(item.parsed.y)}`;
    }

    return new Chart(stats_canvas, {
        type: 'line',
        data: { labels: [], datasets: [] },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            scales: {
                x: {
                    grid: { display: false },
                    afterBuildTicks: thin_month_ticks,
                    ticks: { autoSkip: false, maxRotation: 0 },
                },
                y: {
                    position: 'left',
                    beginAtZero: true,
                    title: { display: true, text: 'Archived posts' },
                    ticks: { callback: format_post_tick, precision: 0 },
                },
                coverage: {
                    position: 'right',
                    min: 0,
                    max: 1,
                    title: { display: true, text: 'Estimated coverage' },
                    ticks: { callback: format_coverage_tick },
                    grid: { drawOnChartArea: false },
                },
            },
            plugins: {
                legend: { labels: { usePointStyle: true } },
                tooltip: { mode: 'index', intersect: false, callbacks: { label: format_tooltip } }
            }
        }
    });
}

async function request_board_stats(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`Stats request failed: ${response.status}`);
    const data = await response.json();
    if (!Array.isArray(data)) throw new Error('Invalid stats response');
    return data;
}

async function fetch_board_stats(button) {
    const board = button.dataset.board;
    if (!board_requests.has(board)) {
        board_requests.set(board, request_board_stats(button.dataset.statsUrl));
    }
    const request = board_requests.get(board);
    try {
        return { board, data: await request };
    } catch {
        if (board_requests.get(board) === request) board_requests.delete(board);
        return { board, data: null };
    }
}

function get_plot_months(month_set, now = new Date()) {
    const current_month = now.getUTCFullYear() * 12 + now.getUTCMonth();
    let first_month = current_month + 1;
    for (const month of month_set) {
        if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) continue;
        const [year, month_number] = month.split('-').map(Number);
        first_month = Math.min(first_month, year * 12 + month_number - 1);
    }

    const months = new Set();
    for (let index = first_month; index <= current_month; index++) {
        const year = String(Math.floor(index / 12)).padStart(4, '0');
        const month = String(index % 12 + 1).padStart(2, '0');
        months.add(`${year}-${month}`);
    }
    return months;
}

function draw_activity_chart(series, plot_months, failed) {
    const messages = [];
    if (failed.length) {
        messages.push(`Could not load ${failed.join(', ')}. Deselect and select again to retry.`);
    }
    const datasets = [];
    for (const metric of ['post_count', 'fraction']) {
        const coverage = metric === 'fraction';
        const missing = [];
        for (const [index, { board, data }] of series.entries()) {
            const values = new Map();
            for (const row of data) {
                if (plot_months.has(row.year_month) && Number.isFinite(row[metric])) {
                    values.set(row.year_month, row[metric]);
                }
            }
            if (!values.size) {
                missing.push(board);
                continue;
            }

            function plot_value(month) {
                return values.get(month) ?? (coverage ? null : 0);
            }

            function series_color() {
                return chart_palette[index];
            }

            datasets.push({
                label: `${board} · ${coverage ? 'Coverage' : 'Posts'}`,
                yAxisID: coverage ? 'coverage' : 'y',
                data: Array.from(plot_months, plot_value),
                borderColor: series_color,
                backgroundColor: series_color,
                borderWidth: 2,
                borderDash: coverage ? [5, 4] : [],
                pointStyle: coverage ? 'rectRot' : 'circle',
                pointRadius: 2,
            });
        }

        if (missing.length) {
            messages.push(`No ${coverage ? 'coverage data' : 'archived posts'} for ${missing.join(', ')}.`);
        }
    }

    chart_status.textContent = messages.join(' ');
    stats_canvas.parentElement.hidden = !datasets.length;
    if (!datasets.length) return;

    chart ??= create_activity_chart();
    chart.data.labels = [...plot_months];
    chart.data.datasets = datasets;
    chart.update();
}

async function update_activity_charts() {
    const revision = ++chart_revision;
    const has_selection = active_boards.size > 0;
    stats_chart_panel.hidden = !has_selection;
    stats_chart_panel.classList.toggle('stats-chart-loading', has_selection);
    if (!has_selection) {
        chart_status.textContent = '';
        return;
    }

    stats_canvas.parentElement.hidden = true;
    chart_status.textContent = 'Loading stats…';
    const results = await Promise.all([...active_boards].map(fetch_board_stats));
    if (revision !== chart_revision) return;

    stats_chart_panel.classList.remove('stats-chart-loading');
    const series = [];
    const failed = [];
    const month_set = new Set();
    for (const { board, data } of results) {
        if (data === null) {
            failed.push(board);
        } else {
            series.push({ board, data });
            for (const row of data) month_set.add(row.year_month);
        }
    }

    const plot_months = get_plot_months(month_set);
    draw_activity_chart(series, plot_months, failed);
}

function update_board_selection() {
    for (const button of board_buttons) {
        button.setAttribute('aria-pressed', String(active_boards.has(button)));
    }
    clear_button.disabled = active_boards.size === 0;
    update_activity_charts();
}

function toggle_stats_board(event) {
    const button = event.currentTarget;
    if (!active_boards.delete(button)) {
        if (active_boards.size >= max_boards) {
            const oldest = active_boards.values().next().value;
            active_boards.delete(oldest);
        }
        active_boards.add(button);
    }
    update_board_selection();
}

function clear_stats_boards() {
    active_boards.clear();
    update_board_selection();
}

function init_stats() {
    if (!board_buttons.length) return;
    if (typeof Chart !== 'function') {
        stats_chart_panel.hidden = false;
        chart_status.textContent = 'The chart could not load.';
        return;
    }

    apply_chart_theme();
    document.addEventListener('site-theme-change', apply_chart_theme);
    for (const button of board_buttons) {
        button.addEventListener('click', toggle_stats_board);
    }
    if (max_boards > 1 && board_buttons.length > 1) {
        clear_button.parentElement.hidden = false;
        clear_button.addEventListener('click', clear_stats_boards);
    }
}

init_stats();
