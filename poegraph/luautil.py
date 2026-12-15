"""Convert the data-only Lua tables from the pinned PoB checkout."""
from lupa.lua51 import LuaRuntime, lua_type


def runtime():
    return LuaRuntime(unpack_returned_tuples=True, register_eval=False,
                      register_builtins=False)


def plain(value):
    if lua_type(value) != "table":
        return value
    raw = {key: plain(val) for key, val in value.items()}
    if raw and all(type(k) is int and 1 <= k <= len(raw) for k in raw):
        return [raw[k] for k in range(1, len(raw) + 1)]
    return {str(k): v for k, v in raw.items()}
