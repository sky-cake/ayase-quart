function is_checkbox_checked(checkbox) {
    return checkbox.checked;
}

function handle_select_all_click(event) {
    event.preventDefault();
    const checkboxes = document.querySelectorAll('input[name=permissions]');
    const allChecked = Array.from(checkboxes).every(is_checkbox_checked);
    for (const checkbox of checkboxes) {
        checkbox.checked = !allChecked;
    }
}

const select_all_button = document.getElementById('select_all');
if (select_all_button) {
    select_all_button.addEventListener('click', handle_select_all_click);
}

const is_admin_checkbox = document.querySelector('input[name="is_admin"]');
const permissions_group = document.getElementById('permissions_group');
const admin_permissions_note = document.getElementById('admin_permissions_note');

function apply_admin_permissions() {
    if (!is_admin_checkbox) return;
    const is_admin = is_admin_checkbox.checked;
    if (permissions_group) permissions_group.hidden = is_admin;
    if (admin_permissions_note) admin_permissions_note.hidden = !is_admin;
    for (const checkbox of document.querySelectorAll('input[name=permissions]')) {
        checkbox.disabled = is_admin;
    }
}

if (is_admin_checkbox) {
    is_admin_checkbox.addEventListener('change', apply_admin_permissions);
    apply_admin_permissions();
}
