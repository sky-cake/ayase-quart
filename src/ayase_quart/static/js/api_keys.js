function replace_api_key_token_url() {
    const page = document.getElementById('api_key_token_page');
    if (!page) return;
    const target = page.getAttribute('data-api-keys-url');
    if (target) {
        window.history.replaceState(null, '', target);
    }
}

replace_api_key_token_url();
