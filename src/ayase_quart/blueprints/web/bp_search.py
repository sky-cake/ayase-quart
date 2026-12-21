from time import perf_counter

from quart import flash
from jinja2 import Template
from quart_wtf import QuartForm
from wtforms import SelectChoice

from ...configs import app_conf, index_search_conf, search_plugins_conf, site_conf, vanilla_search_conf
from ...forms import REL_DATE_PRESETS, SearchFormFTS, SearchForm, SearchFormSQL
from ...moderation import fc
from ...posts.comments import html_comment, html_highlight
from ...posts.template_optimizer import (
    get_media_img_t,
    get_nuke_btn_t,
    render_wrapped_post_t,
    wrap_post_t
)
from ...search import get_posts_and_total_hits_fts, get_posts_and_total_hits_sql
from ...search.pagination import get_total_pages, template_pagination_links
from ...security import get_csrf_input
from ...templates import template_search
from ...perf import Perf
from ...plugins.i_search import search_plugins, intersect_search_plugin_results, SearchPlugin
from ...moderation.report import generate_report_form


class SearchHandler:
    form: SearchForm
    form_title: str = site_conf.name
    html_search_memo: str
    html_message_error: str
    enabled: bool
    multi_board_search: bool
    highlight: bool
    nuke_csrf_input: str = None
    board_2_nums: dict[str, set[int]] = dict()

    @property
    def is_gallery_mode(self) -> bool:
        return self.form.gallery_mode.data

    @property
    def is_search_request(self) -> bool:
        return bool(self.form.boards.data)

    @property
    def form_data(self) -> dict:
        form_data = self.form.data
        if self.board_2_nums:
            form_data['board_2_nums'] = self.board_2_nums
        return form_data

    async def get_posts_and_total_hits(self):
        raise NotImplementedError

    def get_posts_t(self, posts: list[dict]):
        posts_t = []
        if not self.is_gallery_mode:
            for post in posts:

                post['comment'] = html_comment(post['comment'], post['thread_num'], post['board_shortname'])

                if self.highlight:
                    hl_search_term_comment = self.form.comment.data if self.form.comment.data else None
                    hl_search_term_title = self.form.title.data if self.form.title.data else None
                    if self.form.title_comment.data:
                        hl_search_term_comment = self.form.title_comment.data
                        hl_search_term_title = self.form.title_comment.data
                    post['comment'] = html_highlight(post['comment'], hl_search_term_comment)
                    post['title'] = html_highlight(post['title'], hl_search_term_title)

                if self.nuke_csrf_input:
                    post['t_nuke'] = get_nuke_btn_t(post['board_shortname'], post['num'], self.nuke_csrf_input)

                posts_t.append(wrap_post_t(post))

            posts_t = ''.join(render_wrapped_post_t(p) for p in posts_t)

        else:
            # doesn't require restored comments because it's just a gallery
            posts_t = ''
            for post in posts:
                # nuke mode works in gallery mode too, same as regular results
                nuke_btn = get_nuke_btn_t(post['board_shortname'], post['num'], self.nuke_csrf_input) if self.nuke_csrf_input else None
                posts_t += get_media_img_t(post, is_search=True, nuke_btn=nuke_btn)
        return posts_t

    async def filter_posts_and_total_hits(self, posts: list[dict], total_hits: int, logged_in: bool=False):
        post_count_i = len(posts)
        posts = await fc.filter_reported_posts(posts, is_authority=logged_in)
        post_count_f = len(posts)
        total_hits = total_hits - (post_count_i - post_count_f)
        return posts, total_hits


class SearchHandlerSQL(SearchHandler):
    form = SearchFormSQL
    form_title = f'{site_conf.name} SQL Search'
    enabled: bool = vanilla_search_conf.enabled
    multi_board_search: bool = vanilla_search_conf.multi_board_search
    highlight: bool = vanilla_search_conf.highlight
    html_search_memo = """
    <div class="mtb-1">Slower search, but allows for more flexible queries.</div>
    <ul class="m-0 liststyle">
        <li>Words separated by spaces will find posts containing both words in any order (e.g. dial tone)</li>
        <li>Searches will match partial words (e.g. "ina" will find posts with "finally" or "original")</li>
        <li>For exact phrases we recommend using full text search</li>
    </ul>
    """
    html_message_error: str = 'There seems to be a problem with the submitted query.'

    async def get_posts_and_total_hits(self):
        return await get_posts_and_total_hits_sql(self.form_data)


class SearchHandlerFTS(SearchHandler):
    form = SearchFormFTS
    form_title = f'{site_conf.name} FTS Search'
    enabled: bool = index_search_conf.enabled
    multi_board_search: bool = index_search_conf.multi_board_search
    highlight: bool = index_search_conf.highlight
    html_search_memo = """
    <div class="mtb-1">Full text search is much faster than SQL search, but it may not have recent data. FTS also ignores some characters (e.g. *:,~.) while matching others (e.g. 我é°🎃)</div>
    These search operations are supported,
    <ul class="m-0 liststyle">
        <li>Plain words use prefix matching without typo correction (e.g. <span class="codetext">skate</span> matches <span class="codetext">skateboard</span>, <span class="codetext">skates</span>, and <span class="codetext">skater</span>). Typos such as <span class="codetext">skote</span> do not match <span class="codetext">skate</span>.</li>
        <li><span class="codetext">"exact term" "exact term two"</span></li>
        <li><span class="codetext">+devices +usb-c -adapter</span> yields posts with "devices" and "usb-c" but not "adapter"</li>
        <li><span class="codetext">x AND y OR z</span></li>
    </ul>
    """
    html_message_error: str = "There is an issue with the query's text field semantics. Try removing non-alphabetical chars."

    async def get_posts_and_total_hits(self):
        return await get_posts_and_total_hits_fts(self.form_data)


def bind_plugin_fields_to_form(form: QuartForm, search_plugins: dict[str, SearchPlugin], plugin_templates: list[Template]):
    """Call before form instantiation."""
    for plugin_name, plugin in search_plugins.items():
        plugin_templates.append(plugin.template)
        for field in plugin.fields:
            setattr(form, field.name, field)


async def search_handler(handler: SearchHandler, request_args: dict, endpoint_path: str, logged_in=False, is_admin=False, can_post_delete=False) -> str:
    p = Perf(f'{handler.form_title} search')

    if can_post_delete:
        handler.nuke_csrf_input = get_csrf_input()

    plugin_templates: list[Template] = []
    plugins_enabled = search_plugins_conf.enabled
    use_search_plugins = plugins_enabled and search_plugins
    if use_search_plugins:
        bind_plugin_fields_to_form(handler.form, search_plugins, plugin_templates)

    # turn off csrf so search result links can be shared
    handler.form = await handler.form.create_form(meta={'csrf': False}, data=request_args)

    hits_per_page_i = handler.form.hits_per_page.data

    did_any_search = False
    posts_t = []
    posts = []
    total_hits = 0
    cur_page = 1
    page_links = ''
    quotelinks = []

    if handler.is_search_request and (await handler.form.validate()):
        do_native_search = True
        did_plugin_search = False

        time_search_start = perf_counter()

        if use_search_plugins:
            result = await intersect_search_plugin_results(search_plugins, handler.form)

            if result.performed_search:
                did_plugin_search = True
                did_any_search = True

                if result.flash_msg:
                    await flash(result.flash_msg)

                if result.board_2_nums:
                    handler.board_2_nums = result.board_2_nums
                else:
                    # no results found from plugin search -> no native search results
                    do_native_search = False
                    time_search_end = perf_counter()

        if do_native_search:
            did_any_search = True
            if app_conf.testing:
                # show the real errors
                posts, total_hits = await handler.get_posts_and_total_hits()
            else:
                try:
                    posts, total_hits = await handler.get_posts_and_total_hits()
                except Exception:
                    msg = handler.html_message_error
                    await flash(msg)

            time_search_end = perf_counter()
            p.check('search done')

            posts, total_hits = await handler.filter_posts_and_total_hits(posts, total_hits, logged_in=logged_in)
            p.check('filter_reported')

            posts_t = handler.get_posts_t(posts)
            p.check('templated posts')

            if did_plugin_search:
                # Plugin search gets no paging due to the nature of "post-filtering". See AQ plugin docs.
                total_hits = min(total_hits, handler.form.hits_per_page.data)
                # if total_hits == handler.form.hits_per_page.data:
                #     await flash('- Max page size reached. Note that AQ does not perform pagination with search plugins. To find other results, specify other query arguments.')
            else:
                page_count = get_total_pages(total_hits, handler.form.hits_per_page.data)
                page_links = template_pagination_links(endpoint_path, handler.form.data, page_count, section='resulttop')
                p.check('templated links')

        cur_page = handler.form.page.data or cur_page

    yield_message = ''
    if did_any_search:
        yield_message = f'Searched archive in {time_search_end-time_search_start:,.3f}s. Post search hits: {total_hits:,}'

    # this search field is a bit unusual
    # - its value is configured
    # - it's dependent on being for fts or sql
    # - unlike the field 'page', where 1 is always the right default, 'hits_per_page' doesn't have a correct default
    # - it's required, but it's also optional
    # - we don't want it in the GET params if it differs from the default values (None, configured, or fallback defaults)
    if not hits_per_page_i:
        # removes param from URL
        handler.form.hits_per_page.data = hits_per_page_i

    search_plugin_html = ''
    for plugin_template in plugin_templates:
        search_plugin_html += plugin_template.render(form=handler.form)

    rendered_page = template_search.render(
        html_search_memo=handler.html_search_memo,
        date_rel_presets=[SelectChoice('', 'All')] + [SelectChoice(p, p) for p in REL_DATE_PRESETS],
        yield_message=yield_message,
        gallery_mode=handler.is_gallery_mode,
        form=handler.form,
        search_plugin_html=search_plugin_html,
        posts_t=posts_t,
        page_links=page_links,
        page_post_count=len(posts),
        searched=did_any_search,
        quotelinks=quotelinks,
        title=handler.form_title,
        tab_title=handler.form_title,
        cur_page=cur_page,
        total_hits=f'{total_hits:,}' if total_hits else 0,
        logged_in=logged_in,
        is_admin=is_admin,
        can_nuke=can_post_delete,
        report_form_t=generate_report_form(),
    )

    p.check('rendered page')
    p.emit()

    return rendered_page
