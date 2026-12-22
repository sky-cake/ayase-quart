const maxBoards = 5;
const activeBoards = new Set();
const boardDataCache = new Map();
const boardColorAssignments = new Map();
let chart;

const light_chart_palette = [
    '#1f69a2', '#ad2735', '#26752d', '#7550a3', '#a55204',
    '#80534a', '#127778', '#5f6470', '#696a0b', '#a04479',
];
const dark_chart_palette = [
    '#70b9f6', '#ff8990', '#79ce80', '#c4a3f4', '#ffb171',
    '#da9d85', '#63d2d4', '#abb3c1', '#d6da6d', '#ef9fce',
];
let chart_palette = dark_chart_palette;

function apply_chart_theme() {
    const style = getComputedStyle(document.documentElement);
    chart_palette = style.colorScheme === 'light' ? light_chart_palette : dark_chart_palette;
    Chart.defaults.color = style.getPropertyValue('--color-text').trim();
    Chart.defaults.borderColor = getComputedStyle(document.getElementById('activityChart')).borderTopColor;
    if (chart) {
        chart.update('none');
    }
}

function get_board_color_index(board) {
    if (!boardColorAssignments.has(board)) {
        const nextColorIndex = boardColorAssignments.size % chart_palette.length;
        boardColorAssignments.set(board, nextColorIndex);
    }
    return boardColorAssignments.get(board);
}

function filter_chart_legend_item(item) {
    return !item.text.startsWith('%');
}

function get_chart_title_text() {
    return 'Archive Posts per Month';
}

function random_sort_order() {
    return 0.5 - Math.random();
}

function initChart() {
    const ctx = document.getElementById('activityChart').getContext('2d');
    chart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: [],
            datasets: []
        },
        options: {
            plugins: {
                legend: {
                    display: true,
                    position: 'top',
                    labels: {
                        usePointStyle: true,
                        pointStyle: 'rect',
                        filter: filter_chart_legend_item
                    }
                },
                tooltip: {
                    mode: 'index',
                    intersect: false
                },
                title: {
                    display: true,
                        text: get_chart_title_text
                }
            },
            responsive: true,
            scales: {
                x: { title: { display: true, text: 'Month' } },
                y: {
                    beginAtZero: true,
                    title: { display: true, text: 'Post Count •' }
                },
                y1: {
                    beginAtZero: true,
                    position: 'right',
                    title: { display: true, text: 'Fraction of Posts ✷' },
                    min: 0,
                    max: 1.1
                }
            }
        }
    });
}

async function fetchBoardData(board) {
    if (boardDataCache.has(board)) {
        return boardDataCache.get(board);
    }
    showLoading(true);

    try {
        const response = await fetch(`/stats/${board}`);
        const data = await response.json();
        boardDataCache.set(board, data);
        return data;
    } catch {
        return null;
    } finally {
        showLoading(false);
    }
}

function populateDatasets(board, data, allMonths, datasets) {
    const monthMap = new Map();
    for (const item of data) {
        monthMap.set(item.year_month, {
            postCount: parseInt(item.post_count),
            fraction: parseFloat(item.fraction)
        });
    }

    const postCounts = [];
    const fractions = [];

    for (const month of allMonths) {
        const entry = monthMap.get(month);
        postCounts.push(entry ? entry.postCount : 0);
        fractions.push(entry ? entry.fraction : null);
    }

    const color_index = get_board_color_index(board);

    function get_board_series_color() {
        return chart_palette[color_index];
    }

    datasets.push({
        label: `${board}`,
        data: postCounts,
        backgroundColor: get_board_series_color,
        borderColor: get_board_series_color,
        fill: false,
        stepped: "middle"
    });

    datasets.push({
        label: `% of ${board}`,
        data: fractions,
        type: 'scatter',
        backgroundColor: get_board_series_color,
        borderColor: get_board_series_color,
        pointStyle: 'star',
        radius: 5,
        hoverRadius: 7,
        yAxisID: 'y1',
        spanGaps: true,
        order: 2,
        showLine: false
    });
}

async function updateChart() {
    const allMonthsSet = new Set();
    const boardDataArray = [];

    for (const board of activeBoards) {
        const data = await fetchBoardData(board);
        if (!data) {
            return;
        }
        for (const item of data) {
            allMonthsSet.add(item.year_month);
        }
        boardDataArray.push({ board, data });
    }

    const allMonths = Array.from(allMonthsSet).sort();
    const datasets = [];

    for (const { board, data } of boardDataArray) {
        populateDatasets(board, data, allMonths, datasets);
    }

    chart.data.labels = allMonths;
    chart.data.datasets = datasets;
    chart.update();
}

function showLoading(state) {
    document.getElementById('loading').style.display = state ? 'block' : 'none';
}

function handleBoardToggleClick(event) {
    const button = event.currentTarget;
    const board = button.dataset.board;

    if (activeBoards.has(board)) {
        activeBoards.delete(board);
        button.classList.add('form_btn');
    } else {
        if (activeBoards.size >= maxBoards) {
            alert(`You can only compare up to ${maxBoards} boards at a time.`);
            return;
        }
        activeBoards.add(board);
        button.classList.remove('form_btn');
    }

    updateChart();
}

function clearAllButtons() {
    activeBoards.clear();
    boardColorAssignments.clear();

    for (const button of doc_query_all('.board-toggle')) {
        button.classList.add('form_btn');
    }
}

async function handleSelectRandomClick() {
    clearAllButtons();
    const buttons = Array.from(doc_query_all('.board-toggle'));
    const shuffled = [...buttons].sort(random_sort_order);
    const selected = shuffled.slice(0, maxBoards);

    for (const button of selected) {
        const board = button.dataset.board;
        activeBoards.add(board);
        button.classList.remove('form_btn');
    }

    await updateChart();
}

function handleClearAllClick() {
    clearAllButtons();
    updateChart();
}

function initButtons() {
    const buttons = doc_query_all('.board-toggle');
    for (const button of buttons) {
        button.addEventListener('click', handleBoardToggleClick);
    }

    document.getElementById('select-random').addEventListener('click', handleSelectRandomClick);
    document.getElementById('clear-all').addEventListener('click', handleClearAllClick);
}

apply_chart_theme();
initChart();
initButtons();
document.addEventListener('site-theme-change', apply_chart_theme);
