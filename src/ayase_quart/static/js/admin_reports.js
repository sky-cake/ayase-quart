const report_checkboxes = document.querySelectorAll('.select_report');
report_checkboxes.forEach(uncheck_checkbox);

const select_all_checkboxes = document.querySelectorAll('#select_all');
select_all_checkboxes.forEach(uncheck_checkbox);

const bulk_action_dropdown = document.getElementById('bulk_action');
if (bulk_action_dropdown && bulk_action_dropdown.querySelector('option[value="post_hide"]')) {
    bulk_action_dropdown.value = 'post_hide';
}

function uncheck_checkbox(checkbox) {
    checkbox.checked = false;
}

function get_report_parent_id(checkbox) {
    return checkbox.getAttribute('data-report-id');
}

function handle_select_all_change() {
    const checkboxes = document.querySelectorAll('.select_report');
    for (const checkbox of checkboxes) {
        checkbox.checked = this.checked;
    }
}

async function apply_bulk_action() {
    const report_parent_ids = Array.from(document.querySelectorAll('.select_report:checked')).map(get_report_parent_id);
    if (!report_parent_ids.length) {
        alert('No reports selected!');
        return;
    }

    const csrf_token_element = document.getElementById('sct');
    if (!csrf_token_element || !csrf_token_element.value) {
        alert('No csrf token found on page!')
        return;
    }
    const csrf_token = csrf_token_element.value;

    const action_element = document.getElementById('bulk_action');
    if (!action_element || !action_element.value) {
        alert('Either action not found, or not selected');
        return;
    }
    const action = action_element.value;

    const response = await fetch(`/reports/bulk/${action}`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            report_parent_ids: report_parent_ids,
            sct: csrf_token,
        })
    })

    if (!response.ok) {
        alert(response.status);
    }

    location.reload(); // reload after receiving response
}

const select_all = document.getElementById('select_all');
if (select_all) {
    select_all.addEventListener('change', handle_select_all_change);
}

const apply_action = document.getElementById('apply_action');
if (apply_action) {
    apply_action.addEventListener('click', apply_bulk_action);
}

const report_help_button = document.getElementById('report_help_button');
const report_help_content = document.getElementById('report_help_content');

function toggle_report_help() {
    if (!report_help_button || !report_help_content) return;
    const expanded = report_help_button.getAttribute('aria-expanded') === 'true';
    report_help_button.setAttribute('aria-expanded', expanded ? 'false' : 'true');
    report_help_content.hidden = !report_help_content.hidden;
}

if (report_help_button) {
    report_help_button.addEventListener('click', toggle_report_help);
}
