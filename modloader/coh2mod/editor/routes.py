"""One route table (improvement plan 2026-11-11, Task 5): each editor route is declared on the Editor method it calls,
and server.py builds GET / POST / RECORDED / NOT_RECORDED from those declarations.

    @routes.get("unit", "key")                         GET /api/unit?key=..  ->  ed.unit(q["key"])
    @routes.post("save_upgrade", "key", "changes", "etag", record="Saved upgrade {key}")

How each argument is read from the query (GET) or the JSON body (POST), in order:
    "key"              x["key"]            (missing -> KeyError, as before)
    ("q", "")          x.get("q", "")
    callable           callable(x)         (int(), split("|"), bool(), ...)
Keyword arguments: kw=value; a callable is called with x, anything else is passed as it is; a callable that returns
OMIT leaves the keyword out (the method's own default applies).
record (POST only, required so every POST is a decision): a label format string ("{key}" = x["key"]) or a callable
label(x) for the undo step, or False for a route that makes no undo step."""

OMIT = object()
_ATTR = "_coh2_routes"


def _spec(s):
    if isinstance(s, str):
        return lambda x: x[s]
    if isinstance(s, tuple):
        name, default = s
        return lambda x: x.get(name, default)
    if callable(s):
        return s
    raise TypeError(f"route argument {s!r}: use \"name\", (\"name\", default) or a callable")


def _kw(v):
    return v if callable(v) else (lambda x: v)


def _declare(method, name, args, kw, record):
    def deco(fn):
        routes = list(getattr(fn, _ATTR, ()))
        routes.append((method, name, tuple(_spec(a) for a in args), {k: _kw(v) for k, v in kw.items()}, record))
        setattr(fn, _ATTR, routes)
        return fn
    return deco


def get(name, *args, **kw):
    return _declare("GET", name, args, kw, None)


def post(name, *args, record, **kw):
    if record is not False and not isinstance(record, str) and not callable(record):
        raise TypeError(f"route {name}: record must be a label, a callable or False")
    return _declare("POST", name, args, kw, record)


def _caller(attr, args, kw):
    def call(ed, x):
        pos = [a(x) for a in args]
        kws = {}
        for k, f in kw.items():
            v = f(x)
            if v is not OMIT:
                kws[k] = v
        return getattr(ed, attr)(*pos, **kws)
    call.__name__ = attr
    return call


def _label(record):
    if isinstance(record, str):
        return lambda x: record.format_map(x)
    return record


def tables(cls, extra_post=None):
    """-> (GET, POST, RECORDED, NOT_RECORDED) from the routes declared on cls (and its mix-ins).
    extra_post: {name: (fn(ed, body), record)} for routes that are not Editor methods.
    A route name declared twice (same method kind) is an error."""
    get_t, post_t, recorded, not_recorded = {}, {}, {}, set()

    def add(method, name, fn, record):
        table = get_t if method == "GET" else post_t
        if name in table:
            raise ValueError(f"editor route {method} {name!r} is declared twice")
        table[name] = fn
        if method == "POST":
            if record is False:
                not_recorded.add(name)
            else:
                recorded[name] = _label(record)

    for attr in sorted(dir(cls)):
        for method, name, args, kw, record in getattr(getattr(cls, attr, None), _ATTR, ()):
            add(method, name, _caller(attr, args, kw), record)
    for name, (fn, record) in (extra_post or {}).items():
        add("POST", name, fn, record)
    return get_t, post_t, recorded, not_recorded
