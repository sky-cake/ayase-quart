const SITE_THEME_STORAGE_KEY = 'ayase-quart.theme';

function restore_site_theme() {
    try {
        const saved_theme = localStorage.getItem(SITE_THEME_STORAGE_KEY);
        if (saved_theme) {
            document.documentElement.dataset.theme = saved_theme;
        }
    } catch {
        // The default palette works when storage is unavailable.
    }
}

function init_site_theme_picker() {
    const picker = document.getElementById('theme-picker');
    const select = document.getElementById('site-theme');
    const root = document.documentElement;

    function sync_theme_selection() {
        select.value = root.dataset.theme || select.value;
        if (select.selectedIndex === -1) {
            select.selectedIndex = 0;
        }
        root.dataset.theme = select.value;
    }

    function apply_selected_theme() {
        root.dataset.theme = select.value;
        try {
            localStorage.setItem(SITE_THEME_STORAGE_KEY, select.value);
        } catch {
            // Keep the preview working even if the choice cannot be saved.
        }
        document.dispatchEvent(new Event('site-theme-change'));
    }

    function handle_theme_page_show(event) {
        if (event.persisted) {
            restore_site_theme();
            sync_theme_selection();
            document.dispatchEvent(new Event('site-theme-change'));
        }
    }

    sync_theme_selection();
    select.addEventListener('input', apply_selected_theme);
    window.addEventListener('pageshow', handle_theme_page_show);
    picker.hidden = false;
}

restore_site_theme();
document.addEventListener('DOMContentLoaded', init_site_theme_picker);
