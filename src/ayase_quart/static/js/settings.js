const SETTINGS_KEY = 'aq_settings';
const SETTINGS_EXAMPLE_TIMESTAMP = new Date(2000, 11, 31, 23, 59).getTime() / 1000;

const FONT_FAMILY_FALLBACKS = new Map([
	['trebuchet', 'sans-serif'],
	['tahoma', 'system-ui'],
	['verdana', 'system-ui'],
	['georgia', 'serif'],
	['palatino', 'serif'],
	['courier', 'monospace'],
]);

const DEFAULT_SETTINGS = {
	font_family: 'sans-serif',
	font_size: 12,
	display_relative_time: true,
	display_time: true,
	show_datetime: true,
	show_account_nav: true,
	kurobaex_mode: true,
	thumb_size: 150,
	show_media_hover: true,
	autoplay_videos: true,
	mute_videos: false,
	target_flash: true,
	highlight_search_text: true,
};

let temporary_settings = null;

function get_settings() {
	if (temporary_settings) {
		return { ...temporary_settings };
	}
	try {
		const stored = JSON.parse(localStorage.getItem(SETTINGS_KEY));
		const settings = Object.assign({}, DEFAULT_SETTINGS, stored || {});
		settings.font_family = FONT_FAMILY_FALLBACKS.get(settings.font_family) ?? settings.font_family;
		return settings;
	} catch {
		return Object.assign({}, DEFAULT_SETTINGS);
	}
}

function save_settings(settings) {
	try {
		localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
		temporary_settings = null;
		return true;
	} catch {
		temporary_settings = settings;
		return false;
	}
}

function apply_appearance_settings(settings) {
	const root = document.documentElement;
	root.dataset.fontFamily = settings.font_family;
	document.body.style.fontSize = `${settings.font_size}pt`;
	root.style.setProperty('--thumb-size', `${settings.thumb_size}px`);
}

function apply_navigation_settings(settings) {
	for (const nav of document.querySelectorAll('.site-banner-nav')) {
		for (const group of nav.children) {
			if (group.classList.contains('site-account-nav')) {
				group.hidden = !settings.show_account_nav;
			}
		}
		let has_visible_group = false;
		for (const group of nav.children) {
			if (group.classList.contains('site-nav-group') && !group.hidden) {
				has_visible_group = true;
			}
		}
		nav.hidden = !has_visible_group;
	}
}

function apply_settings(settings = get_settings()) {
	apply_appearance_settings(settings);
	apply_navigation_settings(settings);
	document.documentElement.classList.toggle('target_flash_on', !!settings.target_flash);
	document.documentElement.classList.toggle('search_highlight_on', !!settings.highlight_search_text);
}

function read_settings_size(input, fallback) {
	return input.value && input.validity.valid ? input.valueAsNumber : fallback;
}

function preview_settings_size(event) {
	const input = event.target;
	if (input.type === 'number') {
		const settings = get_settings();
		settings[input.name] = read_settings_size(input, settings[input.name]);
		apply_appearance_settings(settings);
	}
}

function step_settings_control(control, direction) {
	let value_label;
	if (control instanceof HTMLSelectElement) {
		const count = control.options.length;
		control.selectedIndex = (control.selectedIndex + direction + count) % count;
		value_label = control.selectedOptions[0].text;
	} else {
		const current = Number.isNaN(control.valueAsNumber) ? Number(control.defaultValue) : control.valueAsNumber;
		const next = current + direction;
		control.value = Math.min(Number(control.max), Math.max(Number(control.min), next));
		value_label = control.value;
	}

	control.dispatchEvent(new Event('input', { bubbles: true }));
	control.dispatchEvent(new Event('change', { bubbles: true }));
	document.getElementById('settings_step_status').textContent = `${control.labels[0].textContent}: ${value_label}`;
}

function handle_settings_arrow_click(event) {
	const button = event.target.closest('[data-setting-step]');
	if (button) {
		const control = document.getElementById(button.getAttribute('aria-controls'));
		step_settings_control(control, Number(button.dataset.settingStep));
	}
}

function handle_settings_arrow_key(event) {
	if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') {
		return;
	}
	if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
		return;
	}

	const target = event.target;
	if (!(target instanceof HTMLSelectElement) && !target.matches('[data-setting-step]')) {
		return;
	}
	const control = target instanceof HTMLSelectElement ? target : document.getElementById(target.getAttribute('aria-controls'));
	event.preventDefault();
	step_settings_control(control, event.key === 'ArrowLeft' ? -1 : 1);
}

function close_settings_panel() {
	document.getElementById('settings_open').focus();
	document.getElementById('settings_dropdown').open = false;
}

function read_time_settings() {
	return {
		display_relative_time: document.getElementById('settings_relative_time').checked,
		display_time: document.getElementById('settings_display_time').checked,
		show_datetime: document.getElementById('settings_show_datetime').checked,
	};
}

function update_settings_time_preview() {
	const settings = read_time_settings();
	const display_time = document.getElementById('settings_display_time');
	const disabled = !settings.show_datetime;
	display_time.disabled = disabled;
	display_time.closest('.settings_field').classList.toggle('disabled', disabled);

	const preview = document.getElementById('settings_time_preview');
	preview.innerHTML = format_timestamp(SETTINGS_EXAMPLE_TIMESTAMP, undefined, false, settings) || 'Timestamp hidden';
}

function handle_settings_toggle(event) {
	const dropdown = event.currentTarget;
	const settings = get_settings();
	apply_settings(settings);
	if (!dropdown.open) {
		return;
	}

	for (const control of dropdown.querySelectorAll('input[name], select[name]')) {
		if (control.type === 'checkbox') {
			control.checked = settings[control.name];
		} else {
			control.value = settings[control.name];
			if (!control.value) {
				control.value = DEFAULT_SETTINGS[control.name];
			}
		}
	}
	update_settings_time_preview();
}

function handle_settings_change(event) {
	const control = event.target;
	const name = control.name;
	if (!name) {
		return;
	}

	const settings = get_settings();
	let value = control.value;
	if (control.type === 'number') {
		value = read_settings_size(control, settings[name]);
		control.value = value;
	} else if (control.type === 'checkbox') {
		value = control.checked;
	}
	if (value === settings[name]) {
		return;
	}

	settings[name] = value;
	const saved = save_settings(settings);
	apply_settings(settings);

	if (control.closest('#settings_time')) {
		update_settings_time_preview();
		if (typeof update_datetimes === 'function') { update_datetimes(); }
	}
	if (saved && name === 'kurobaex_mode' && typeof kuroba_init === 'function') {
		location.reload();
	}
}

function handle_settings_outside_click(event) {
	const dropdown = document.getElementById('settings_dropdown');
	if (dropdown.open && !dropdown.contains(event.target)) {
		if (dropdown.contains(document.activeElement)) {
			document.activeElement.blur();
		}
		dropdown.open = false;
	}
}

function handle_settings_keydown(event) {
	if (event.key === 'Escape' && !event.defaultPrevented && document.getElementById('settings_dropdown').open) {
		event.preventDefault();
		close_settings_panel();
	}
}

function restore_settings_on_page_show(event) {
	if (event.persisted) {
		document.getElementById('settings_dropdown').open = false;
		apply_settings();
	}
}

function init_settings() {
	const dropdown = document.getElementById('settings_dropdown');
	if (!dropdown) {
		return;
	}

	dropdown.addEventListener('toggle', handle_settings_toggle);
	const panel = document.getElementById('settings_panel');
	panel.addEventListener('change', handle_settings_change);
	panel.addEventListener('click', handle_settings_arrow_click);
	panel.addEventListener('keydown', handle_settings_arrow_key);
	document.getElementById('settings_appearance').addEventListener('input', preview_settings_size);
	document.addEventListener('click', handle_settings_outside_click);
	document.addEventListener('keydown', handle_settings_keydown);
	window.addEventListener('pageshow', restore_settings_on_page_show);
	dropdown.hidden = false;
}

apply_settings();
init_settings();
