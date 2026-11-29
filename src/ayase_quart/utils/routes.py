from quart import Blueprint


def gated_route(bp: Blueprint, rule: str, enabled: bool, **kwargs):
    """**kwargs for bp.add_url_rule()"""

    def decorator(func):
        if enabled:
            if '//' in rule or 'None/' in rule:
                raise ValueError(f'bad endpoint rule: {rule}')
            bp.add_url_rule(rule, view_func=func, **kwargs)
        return func

    return decorator
