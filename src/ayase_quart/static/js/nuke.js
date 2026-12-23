const nuke_toggle = document.getElementById('nuke_toggle');
const nuke_confirm = document.getElementById('nuke_confirm');
const nuke_remove_thread = document.getElementById('nuke_remove_thread');
const nuke_backup = document.getElementById('nuke_backup');
const nuke_results = document.getElementById('nuke_results');
const nuke_options = [nuke_confirm, nuke_remove_thread, nuke_backup, nuke_results];

function apply_nuke_mode() {
    document.body.classList.toggle('nuke-mode', nuke_toggle.checked);
    for (const checkbox of nuke_options) {
        checkbox.disabled = !nuke_toggle.checked;
    }
}

function save_nuke_mode() {
    sessionStorage.setItem('nuke_toggle', nuke_toggle.checked);
    apply_nuke_mode();
}

function save_nuke_option(event) {
    const checkbox = event.currentTarget;
    sessionStorage.setItem(checkbox.id, checkbox.checked);
}

async function on_nuke_response(form, response, remove_thread) {
    if (nuke_results.checked) {
        let message = 'Nuke request failed.';
        try {
            message = (await response.json()).message;
        } catch {}
        alert(message);
    }

    if (!response.ok) return;
    if (remove_thread) {
        const { board, num } = parse_nuke_action(form.getAttribute('action'));
        if (window.location.pathname === `/${board}/thread/${num}`) {
            window.location.assign(`/${board}/catalog`);
        } else {
            window.location.reload();
        }
    } else {
        remove_nuked_post(form);
    }
}

function parse_nuke_action(action) {
    // /nuke/<board>/<num>
    const parts = new URL(action, window.location.origin).pathname.split('/');
    return {board: parts[2], num: parts[3]};
}

function get_nuke_target_element(form) {
    const parsed = parse_nuke_action(form.getAttribute('action'));
    const el = document.querySelector(
        '[data-board="' + parsed.board + '"][data-num="' + parsed.num + '"]'
    );
    if (el) {
        return el;
    }
    // catalog, which doesn't need board specified
    return document.getElementById(parsed.num);
}

function remove_nuked_post(form) {
    const el = get_nuke_target_element(form);
    if (el) {
        el.remove();
    } else {
        location.reload();
    }
}

async function on_nuke_form_submit(e) {
    e.preventDefault();
    if (!nuke_toggle.checked) return;

    const form = e.target;
    const remove_thread = nuke_remove_thread.checked && form.dataset.op === '1';
    if (remove_thread || nuke_confirm.checked) {
        const target = remove_thread ? 'thread' : 'post';
        if (!window.confirm(`Delete this ${target} and all its media?`)) return;
    }

    const body = new FormData(form);
    if (remove_thread) body.set('remove_thread', '1');
    if (nuke_backup.checked) body.set('copy_to_deleted', '1');
    const button = e.submitter;
    if (button) button.disabled = true;
    try {
        const response = await fetch(form.action, {method: 'POST', body});
        await on_nuke_response(form, response, remove_thread);
    } catch {
        alert('Nuke request failed.');
    } finally {
        if (button) button.disabled = false;
    }
}

function bind_nuke_form(form) {
    form.addEventListener('submit', on_nuke_form_submit);
}

function init_nuke_mode() {
    if (!nuke_toggle || nuke_options.some(checkbox => !checkbox)) return;
    nuke_toggle.checked = sessionStorage.getItem('nuke_toggle') === 'true';
    nuke_toggle.addEventListener('change', save_nuke_mode);
    for (const checkbox of nuke_options) {
        const saved = sessionStorage.getItem(checkbox.id);
        checkbox.checked = saved === null ? checkbox.defaultChecked : saved === 'true';
        checkbox.addEventListener('change', save_nuke_option);
    }
    apply_nuke_mode();
    doc_query_all('.nukethreadform').forEach(bind_nuke_form);
}

init_nuke_mode();
